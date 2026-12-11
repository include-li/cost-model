"""A typed, scoped TTGIR reader and lazy symbolic tensor-address evaluator.

No LLVM/native parser, compiled metadata, timing, or binary is opened.  Values
are indexed by logical tensor coordinates; LinearLayout separately maps those
coordinates to hardware owners.  This keeps broadcasts, loaded-index equality,
mask alignment and nested-region SSA visible instead of reducing IR to counts.
"""
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
import math
import re

from .geometry import Expr, expression
from .linear_layout import LayoutRegistry, balanced, split_top
from .memory_access import MEMORY_OPS, cache_qualifiers
from .scalar_literals import (
    INTEGER_CASTS, binary_literal, cast_literal, cast_preserves_range, comparison_literal,
    for_trip_count, integer_bits, integer_value,
)
from .safety import InputError, UnsupportedTarget, allowed_path
from ...storage import artifact_bytes

SSA = r'%[-\w.$]+(?:#\d+)?'


@dataclass(frozen=True)
class IRType:
    shape: tuple = ()
    element: str = 'i32'
    layout: str = ''
    storage: str = 'register'
    alloc_shape: tuple = ()  # Explicit backing shape of a shared descriptor.

    @property
    def pointer(self): return self.element.startswith('!tt.ptr<')
    @property
    def address_space(self):
        if not self.pointer:
            return None
        fields = split_top(self.element[len('!tt.ptr<'):-1])
        return 1 if len(fields) == 1 else int(fields[-1]) if fields[-1].isdigit() else None
    @property
    def pointee(self):
        return split_top(self.element[len('!tt.ptr<'):-1])[0] if self.pointer else self.element
    @property
    def bits(self):
        if self.pointer: return 64
        if self.element == 'bf16': return 16
        if self.element.startswith(('f8','fp8')): return 8
        m = re.search(r'(\d+)',self.element)
        return int(m.group(1)) if m else 32
    @property
    def bytes(self): return max(1,(self.bits+7)//8)
    @property
    def size(self): return math.prod(self.shape)
    @property
    def allocation_shape(self): return self.alloc_shape or self.shape
    def loaded(self): return IRType(self.shape,self.pointee,self.layout)
    def as_dict(self): return {'shape':list(self.shape),'element':self.element,'layout':self.layout,'storage':self.storage}


def parse_type(text):
    text = text.strip()
    if len(text) <= 512:
        return _cached_type(text)
    return _parse_type(text)


def _parse_type(text):
    for prefix, storage in (('tensor<','register'),('!ttg.memdesc<','shared')):
        if text.startswith(prefix):
            raw,_ = balanced(text,len(prefix)-1)
            fields = split_top(raw[1:-1]); m = re.match(r'((?:\d+x)+)(.+)',fields[0])
            if not m: raise InputError('Unsupported dynamic or unranked TTGIR type: '+text[:160])
            shape = tuple(int(v) for v in m.group(1).split('x') if v)
            alloc_shape = ()
            if storage == 'shared' and len(fields) > 3:
                backing = fields[-1].strip()
                if re.fullmatch(r'\d+(?:x\d+)*', backing):
                    alloc_shape = tuple(int(n) for n in backing.split('x'))
            return IRType(shape,m.group(2).strip(),fields[1].strip() if len(fields)>1 else '',storage,alloc_shape)
    if text.startswith('!tt.ptr<'):
        raw,_ = balanced(text,len('!tt.ptr')); return IRType((), '!tt.ptr'+raw)
    m = re.match(r'(bf16|f\d+(?:[A-Za-z0-9_]+)?|i\d+|index)',text)
    return IRType((),m.group(1) if m else 'i32')


# IRType keeps the layout spelling. Each Program resolves it in its own registry.
_cached_type = lru_cache(maxsize=2048)(_parse_type)


def find_types(text):
    out = []
    pattern = re.compile(r'tensor<|!ttg\.memdesc<|!tt\.ptr<')
    pos = 0
    while True:
        m = pattern.search(text,pos)
        if not m: break
        _,end = balanced(text,m.end()-1); out.append(parse_type(text[m.start():end])); pos = end
    return out


def _trailer_types(text):
    if '->' in text:
        tail = text.rsplit('->',1)[-1].strip()
        if tail.startswith('('):
            group,_ = balanced(tail,0,'(',')')
            return [parse_type(t) for t in split_top(group[1:-1]) if t]
        return [parse_type(tail)]
    if ' to ' in text:
        return [parse_type(text.rsplit(' to ',1)[-1].strip())]
    ts = find_types(text)
    if ts: return ts[-1:]
    match = re.search(r':\s*(bf16|[if]\d+|index)\b',text)
    return [parse_type(match.group(1))] if match else []


@dataclass
class Value:
    uid: int
    name: str
    typ: IRType
    producer: object = None
    initial: object = None
    argument: bool = False
    result_index: int = 0
    alignment: int = 1


@dataclass
class Region:
    uid: int
    operations: list = field(default_factory=list)
    arguments: list = field(default_factory=list)
    blocks: dict = field(default_factory=dict)
    terminators: list = field(default_factory=list)
    block_arguments: dict = field(default_factory=dict)


@dataclass
class Operation:
    uid: int
    opcode: str
    text: str
    operands: list
    results: list
    regions: list = field(default_factory=list)
    block: str = 'entry'
    attrs: dict = field(default_factory=dict)
    induction: object = None
    loop_arguments: list = field(default_factory=list)
    bounds: list = field(default_factory=list)
    source_line: int = 0
    location_ref: str = ''


@dataclass
class Program:
    text: str
    layouts: LayoutRegistry
    arguments: list
    root: Region
    values: dict
    operations: list
    symbol: str
    warps: int
    wave_size: int
    target: str
    paths: list = field(default_factory=list)
    hashes: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    num_ctas: int | None = None
    selected_path: str | None = None
    resource_estimate: object | None = None
    target_defaulted: bool = False

    def semantic_key(self):
        def region_key(region, names):
            local = dict(names); out = []
            for arg in region.arguments:
                if arg.uid not in local: local[arg.uid] = 'arg'+str(len(local))
            for op in region.operations:
                operands = [local.get(v.uid,'outer:'+str(v.uid)) for v in op.operands]
                result_types = []
                for value in op.results:
                    local[value.uid] = 'value'+str(len(local))
                    ty = value.typ
                    layout = self.layouts.linear(ty.shape,ty.layout).bases if ty.shape and ty.storage == 'register' else self.layouts.raw(ty.layout)
                    result_types.append((ty.shape,ty.element,ty.storage,layout))
                attrs = {k:v for k,v in op.attrs.items() if k not in ('source','loc')}
                out.append((op.opcode,operands,result_types,attrs,[region_key(c,local) for c in op.regions]))
            return out
        names = {v.uid:'formal'+str(i) for i,v in enumerate(self.arguments)}
        return hashlib.sha256(repr((self.warps,self.wave_size,self.target,self.num_ctas,[(v.typ.as_dict(),v.alignment) for v in self.arguments],region_key(self.root,names))).encode()).hexdigest()


    def loop_semantic_key(self,loop):
        """Identity of an unresolved loop and its external SSA dependencies.

        Equal ``[0, None, 1]`` lists do not prove equal runtime bounds. Include
        the formal/load/address definitions, typed ownership, carried inputs
        and loop body; ignore spelling and source locations, not semantics.
        This is a sufficient cancellation proof, not a trip-count estimator.
        """
        cache=getattr(self,'compile_loop_keys',None)
        if cache is None:cache={};self.compile_loop_keys=cache
        if loop.uid in cache:return cache[loop.uid]
        formals={v.uid:i for i,v in enumerate(self.arguments)}
        memo={};visits=0;reachable_cache={}
        def node_digest(value):return hashlib.sha256(repr(value).encode()).hexdigest()
        def upstream_ops(op):
            if op.uid in reachable_cache:return reachable_cache[op.uid]
            seen_ops=set();seen_values=set();pending_ops=[op];pending_values=[]
            while pending_ops or pending_values:
                if pending_ops:
                    current=pending_ops.pop()
                    if current.uid in seen_ops:continue
                    seen_ops.add(current.uid);pending_values.extend(current.operands+current.bounds)
                    for region in current.regions:
                        pending_ops.extend(region.operations);pending_values.extend(region.arguments)
                else:
                    value=pending_values.pop()
                    if value.uid in seen_values:continue
                    seen_values.add(value.uid)
                    if value.producer is not None:pending_ops.append(value.producer)
                    if value.initial is not None:pending_values.append(value.initial)
            reachable_cache[op.uid]=frozenset(seen_ops);return reachable_cache[op.uid]
        def typ_key(ty):
            layout=self.layouts.linear(ty.shape,ty.layout).bases if ty.shape and ty.storage=='register' else self.layouts.raw(ty.layout)
            return ty.shape,ty.element,ty.storage,layout
        def value_key(value,names,active):
            if value.uid in names:return ('bound',names[value.uid],typ_key(value.typ))
            if value.uid in formals:return ('formal',formals[value.uid],typ_key(value.typ),value.alignment)
            if value.producer is not None:
                op=value.producer
                index=next(i for i,v in enumerate(op.results) if v.uid==value.uid)
                return ('result',index,op_key(op,names,active))
            if value.initial is not None:return ('initial',typ_key(value.typ),value_key(value.initial,names,active))
            # An unbound block argument has no semantic alignment proof. Keep
            # its identity so independent unknown arguments cannot cancel.
            return ('unbound',value.uid,typ_key(value.typ))
        def region_key(region,names,active):
            local=dict(names)
            for index,arg in enumerate(region.arguments):local[arg.uid]=('region_argument',index)
            result=[]
            for index,op in enumerate(region.operations):
                result.append(op_key(op,local,active))
                for output,value in enumerate(op.results):local[value.uid]=('local_result',index,output)
            return result
        def op_key(op,names,active):
            nonlocal visits
            if op.uid in active:
                # Only loop SSA can close a dependency cycle. Its initial
                # values and bounds are still represented by the outer key.
                return node_digest(('cycle',op.opcode,[typ_key(v.typ) for v in op.results]))
            # Preserve scoped SSA correspondence, but never duplicate the
            # complete upstream DAG at every repeated operand/region output.
            context=(op.uid,tuple(sorted(names.items())),tuple(sorted(active&upstream_ops(op))))
            if context in memo:return memo[context]
            visits+=1
            active=active|{op.uid}
            attrs={k:v for k,v in op.attrs.items() if k not in ('source','loc')}
            content=(op.opcode,[value_key(v,names,active) for v in op.operands],
                     [typ_key(v.typ) for v in op.results],attrs,
                     [value_key(v,names,active) for v in op.bounds],
                     [region_key(child,names,active) for child in op.regions])
            digest=node_digest(content);memo[context]=digest;return digest
        key=hashlib.sha256(repr((self.warps,self.wave_size,self.target,op_key(loop,{},set()))).encode()).hexdigest()
        cache[loop.uid]=key
        stats=getattr(self,"compile_loop_key_stats",None)
        if stats is None:stats={};self.compile_loop_key_stats=stats
        stats[loop.uid]={"scoped_DAG_nodes_hashed":visits,"memoized_nodes":len(memo),"key_is_identity_not_price":True}
        return key


class UnsupportedSyntax(InputError):
    def __init__(self, line, detail):
        self.line = line
        self.stage_index = None
        self.artifact = None
        super().__init__(f'TTGIR line {line}: {detail}')


REGION_OPS = {'scf.if', 'scf.for', 'scf.while', 'tt.reduce', 'tt.scan'}
# An additional bare dialect operation (or a generic quoted operation) cannot
# be consumed by this line-oriented reader. Skip literals and attribute names.
EXTRA_OP = re.compile(r'"(?:\\.|[^"\\])*"(\s*\()?|(?<![%!#@\w.$-])([a-zA-Z_]\w*(?:\.\w+)+)(?![\w.]|\s*=)')


def check_one_operation(tail, line):
    for token in EXTRA_OP.finditer(tail):
        if token.group(1) or token.group(2):
            raise UnsupportedSyntax(line, 'expected one operation per line')


def scf_trailer(closing, line, opcode):
    """Read an SCF attribute dictionary followed by an optional location."""
    tail = closing[1:].strip()
    if tail.startswith('attributes '):
        tail = tail.removeprefix('attributes ').lstrip()
        if not tail.startswith('{'):
            raise UnsupportedSyntax(line, f'missing attribute dictionary after {opcode}')
    attrs = {}
    try:
        if tail.startswith('{'):
            dictionary, end = balanced(tail, 0, '{', '}')
            if dictionary[1:-1].strip():
                for field in split_top(dictionary[1:-1]):
                    item = re.fullmatch(r'([\w.$-]+|"(?:\\.|[^"\\])*")(?:\s*=\s*(.+))?', field)
                    if item is None:
                        raise UnsupportedSyntax(line, f'invalid attribute on {opcode}')
                    name, value = item.groups()
                    name = name.removeprefix('"').removesuffix('"')
                    if name in attrs:
                        raise UnsupportedSyntax(line, f'duplicate attribute {name} on {opcode}')
                    integer = re.fullmatch(r'(-?\d+)\s*:\s*i\d+', value or '')
                    attrs[name] = int(integer[1]) if integer else True if value in (None, 'unit') else value
                    if name == 'unsignedCmp' and attrs[name] is not True:
                        raise UnsupportedSyntax(line, 'unsignedCmp must be a unit attribute')
            tail = tail[end:].strip()
        if tail.startswith('loc('):
            _, end = balanced(tail, 3, '(', ')')
            tail = tail[end:].strip()
    except UnsupportedSyntax:
        raise
    except InputError as error:
        raise UnsupportedSyntax(line, f'invalid {opcode} trailer: {error}') from error
    if tail:
        raise UnsupportedSyntax(line, f'unread end of {opcode}')
    return attrs


class Reader:
    def __init__(self,text):
        self.text = text; self.lines = text.splitlines(); self.counter = 0
        self.values = {}; self.operations = []; self.warnings = []

    def uid(self): self.counter += 1; return self.counter

    def value(self,name,typ=None,**kwargs):
        v = Value(self.uid(),name,typ or IRType(),**kwargs); self.values[v.uid] = v; return v

    def read(self):
        fm = re.search(r'tt\.func\s+(?:public\s+)?@([\w.$]+)\(',self.text)
        if not fm: raise InputError('No tt.func in TTGIR')
        raw,end = balanced(self.text,fm.end()-1,'(',')')
        scope = {}; arguments = []
        for field in split_top(raw[1:-1]):
            m = re.match(r'('+SSA+r')\s*:\s*(.*)',field)
            if not field: continue
            if not m: raise UnsupportedSyntax(self.text[:end].count('\n') + 1, 'unread function argument')
            name,ty = m.groups(); alignment = re.search(r'tt.divisibility\s*=\s*(\d+)',ty); v = self.value(name,parse_type(ty),argument=True,alignment=int(alignment.group(1)) if alignment else 1); arguments.append(v); scope[name] = v
        header = re.match(r'\s*(?:attributes\s*\{[^{}]*\}\s*)?\{', self.text[end:])
        if not header:
            raise UnsupportedSyntax(self.text[:end].count('\n') + 1, 'unread function body')
        body = end + header.end()
        start = self.text.count('\n', 0, body)
        self.lines[start] = self.text[body:].partition('\n')[0]
        root,index,closing = self.region(start,scope)
        for number, line in enumerate(self.lines[index:], index+1):
            line = line.partition('//')[0].strip()
            if line and not line.startswith('#') and not re.fullmatch(r'\}+(?:\s+loc\(.*\))?', line):
                raise UnsupportedSyntax(number, 'unexpected text after function body')
        attributes = self.text[:fm.start()]
        def attr(name,default):
            m = re.search(r'"?'+re.escape(name)+r'"?\s*=\s*(\d+)',attributes); return int(m.group(1)) if m else default
        target = re.search(r'"?ttg\.target"?\s*=\s*"([^"\n]*)"', attributes)
        arch = target.group(1) if target else 'hip:gfx936'
        return Program(self.text,LayoutRegistry(self.text),arguments,root,self.values,self.operations,fm.group(1),attr('ttg.num-warps',1),attr('ttg.threads-per-warp',64),'hip:gfx936' if arch == 'gfx936' else arch, warnings=self.warnings,
                       num_ctas=attr('ttg.num-ctas',None), target_defaulted=target is None)

    def region(self,start,outer,loop_bindings=None):
        region = Region(self.uid()); scope = dict(outer); scope.update(loop_bindings or {})
        block = 'entry'; index = start
        while index < len(self.lines):
            raw = self.lines[index]; text = raw.strip(); line_number = index+1
            if '//' in text:
                text = re.sub(r'"(?:\\.|[^"\\])*"|//.*', lambda m: '' if m[0].startswith('//') else m[0], text).rstrip()
            if text.startswith('}'):
                return region,index,text
            if not text or text.startswith('//'): index += 1; continue
            if text.startswith('^'):
                m = re.match(r'(\^[\w.$]+)(?:\((.*?)\))?:',text)
                if not m or text[m.end():].strip():
                    raise UnsupportedSyntax(line_number, 'unread block header or inline body')
                block = m.group(1)
                for arg in split_top(m.group(2) or ''):
                    a = re.match(r'('+SSA+r')\s*:\s*(.*)',arg)
                    if arg and not a: raise UnsupportedSyntax(line_number, 'unread block argument')
                    if a:
                        v = self.value(a.group(1),parse_type(a.group(2)),argument=True)
                        scope[v.name] = v; region.arguments.append(v)
                        region.block_arguments.setdefault(block,[]).append(v)
                region.blocks.setdefault(block,[])
                index += 1; continue
            assignment = re.match(r'(.*?)\s*=\s*(.*)',text) if text.startswith('%') else None
            names,body = (assignment.group(1),assignment.group(2)) if assignment else ('',text)
            m = re.match(r'"?([\w]+(?:\.[\w]+)+)"?',body)
            if not m: raise UnsupportedSyntax(line_number, 'unread operation')
            opcode = m.group(1)
            if opcode == 'tt.func': raise InputError('Multiple GPU functions require explicit call expansion')
            syntax = body
            location = re.search(r'\s+loc\(', body)
            if location:
                _, end = balanced(body, location.end()-1, '(', ')')
                if body[end:].strip(): raise UnsupportedSyntax(line_number, 'unexpected text after location')
                syntax = body[:location.start()]
            check_one_operation(syntax[m.end():], line_number)
            if (opcode in REGION_OPS) != syntax.endswith('{') or opcode == 'scf.execute_region':
                raise UnsupportedSyntax(line_number, f'unsupported region syntax for {opcode}')
            # Region result and loop induction declarations are not operands.
            loop_bindings = {}; bounds = []; induction = None; carried = []
            if opcode == 'scf.for':
                lm = re.search(r'scf.for\s+(unsigned\s+)?('+SSA+r')\s*=\s*('+SSA+r')\s+to\s+('+SSA+r')\s+step\s+('+SSA+r')',syntax)
                if lm:
                    _, iv, *names_of_bounds = lm.groups()
                    bounds = [scope.get(name) for name in names_of_bounds]
                    induction = self.value(iv, bounds[0].typ if bounds[0] else IRType(),
                                           initial=bounds[0], argument=True)
                    loop_bindings[iv] = induction
            if opcode in ('scf.for','scf.while'):
                matches = re.findall(r'('+SSA+r')\s*=\s*('+SSA+r')',syntax)
                for name,initial in matches:
                    if induction is not None and name == induction.name: continue
                    src = scope.get(initial)
                    v = self.value(name,src.typ if src else IRType(),initial=src,argument=True); loop_bindings[name] = v; carried.append(v)
            operands = []
            for name in re.findall(SSA,syntax):
                if name in loop_bindings: continue
                if name not in scope: raise UnsupportedSyntax(line_number, f'unresolved SSA operand {name}')
                operands.append(scope[name])
            # De-duplication must not alter ordered arithmetic operands.
            results = []
            types = _trailer_types(syntax)
            for group in split_top(names):
                rm = re.match(r'('+SSA+r')(?:\s*:\s*(\d+))?$',group)
                if not group: continue
                if not rm: raise UnsupportedSyntax(line_number, 'unread result declaration')
                name,multi = rm.groups(); count = int(multi or 1)
                for i in range(count):
                    key = name+'#'+str(i) if count > 1 else name
                    typ = types[len(results)] if len(results) < len(types) else types[-1] if types else (operands[0].typ if operands else IRType())
                    if opcode in ('arith.cmpi','arith.cmpf'): typ = IRType(typ.shape,'i1',typ.layout)
                    if opcode == 'tt.load': typ = typ.loaded()
                    # The custom tt.addptr syntax prints pointer and offset
                    # operand types, with no separate result type.
                    if opcode == 'tt.addptr' and operands:
                        typ = operands[0].typ
                    v = self.value(key,typ,result_index=len(results)); results.append(v)
                    if count > 1 and i == 0: scope[name] = v
                    scope[key] = v
            attrs = {}
            if opcode == 'scf.for' and lm and lm.group(1):
                attrs['unsignedCmp'] = True
            if opcode in MEMORY_OPS:
                modifiers = cache_qualifiers(syntax)
                if modifiers:
                    attrs['memory_qualifiers'] = modifiers
            for key,value in re.findall(r'([\w.]+)\s*=\s*(-?\d+|true|false)',syntax):
                attrs[key] = int(value) if re.fullmatch(r'-?\d+',value) else value == 'true'
            # Discardable AxisInfo hints can be rank-shaped dense integer
            # attributes. A scalar match above cannot recover that payload.
            for key, payload, rank in re.findall(
                r'\b(tt\.(?:contiguity|divisibility|constancy))\s*=\s*dense<([^>]+)>\s*:\s*tensor<(\d+)xi\d+>', syntax):
                text = payload.strip()
                dimensions = int(rank)
                if dimensions > 0 and re.fullmatch(r'\d+', text):
                    attrs[key] = (int(text),) * dimensions
                elif re.fullmatch(r'\[\s*\d+(?:\s*,\s*\d+)*\s*\]', text):
                    items = tuple(map(int, re.findall(r'\d+', text)))
                    if len(items) == dimensions:
                        attrs[key] = items
            # Preserve constant values, predicates and permutation arrays.
            rounding = re.search(r'\brounding\s*=\s*(rtne|rtz)',syntax)
            if rounding: attrs['rounding'] = rounding.group(1)
            fastmath = re.search(r'fastmath<([^>]*)>',syntax)
            if fastmath: attrs['fastmath'] = tuple(v.strip() for v in fastmath.group(1).split(','))
            if opcode == 'tt.extern_elementwise':
                for field in ('symbol', 'libname', 'libpath'):
                    literal = re.search(r'\b' + field + r'\s*=\s*"((?:\\.|[^"\\])*)"', syntax)
                    if literal:
                        attrs[field] = literal[1]
            if opcode == 'arith.constant': attrs['literal'] = syntax[len('arith.constant'):].split(' : ',1)[0].strip()
            if opcode in ('arith.cmpi', 'arith.cmpf', 'tt.atomic_rmw', 'hcug.buffer_atomic_rmw'):
                tail = syntax[len(opcode):].strip(); attrs['predicate'] = tail.split(',',1)[0]
            if opcode in ('tt.atomic_rmw', 'hcug.buffer_atomic_rmw'):
                semantics = re.match(r'\S+\s+\w+\s*,\s*(\w+)\s*,\s*(\w+)\s*,', syntax)
                if semantics:
                    attrs['atomic_order'], attrs['atomic_scope'] = semantics.groups()
            order = re.search(r'order\s*=\s*array<i32:\s*([^>]+)>',syntax)
            if order: attrs['order'] = [int(v.strip()) for v in order.group(1).split(',')]
            dim = re.search(r'\b(x|y|z)\s*:',syntax)
            if opcode in ('tt.get_program_id','tt.get_num_programs'): attrs['dimension'] = 'xyz'.index(dim.group(1)) if dim else 0
            op = Operation(self.uid(),opcode,text,operands,results,block=block,attrs=attrs,induction=induction,loop_arguments=carried,bounds=bounds,source_line=line_number)
            refs=re.findall(r'loc\((#loc[\w]*)\)',text)
            if refs:op.location_ref=refs[-1]
            self.operations.append(op); region.operations.append(op); region.blocks.setdefault(block,[]).append(op)
            for v in results: v.producer = op
            if opcode in REGION_OPS:
                child,close,closing = self.region(index+1,scope,loop_bindings); op.regions.append(child)
                # Region-combiner types and outputs are printed on the closing line.
                if opcode in ('tt.reduce','tt.scan'):
                    if not closing.startswith('})'):
                        raise UnsupportedSyntax(close+1, 'unread combiner terminator')
                    check_one_operation(closing.split(' loc(', 1)[0], close+1)
                    for inner in child.operations:
                        if not inner.opcode.startswith('arith.') and inner.opcode != opcode+'.return':
                            raise UnsupportedSyntax(inner.source_line, f'unsupported {opcode} combiner operation {inner.opcode}')
                    output_types = _trailer_types(closing)
                    for i,v in enumerate(results):
                        if output_types: v.typ = output_types[min(i,len(output_types)-1)]
                if closing == {'scf.if': '} else {', 'scf.while': '} do {'}.get(opcode):
                    other,close,closing = self.region(close+1,scope); op.regions.append(other)
                if opcode.startswith('scf.'):
                    op.attrs.update(scf_trailer(closing, close + 1, opcode))
                refs=re.findall(r'loc\((#loc[\w]*)\)',closing)
                if refs:op.location_ref=refs[-1]
                if opcode == 'scf.for':
                    child.arguments = list(loop_bindings.values())+child.arguments
                elif opcode == 'scf.while':
                    child.arguments = carried + child.arguments
                    if len(op.regions) == 2 and child.terminators:
                        condition = child.terminators[-1]
                        if condition.opcode == 'scf.condition':
                            for arg, source in zip(op.regions[1].arguments, condition.operands[1:]):
                                arg.initial = source
                index = close+1
                continue
            if opcode in ('scf.yield','scf.condition','tt.reduce.return','tt.scan.return','tt.return','cf.br','cf.cond_br'):
                region.terminators.append(op)
            index += 1
        raise UnsupportedSyntax(start+1, 'unterminated region')


def singleton_reduction_axis(op):
    """Reduction across one element forwards the corresponding operand."""
    axis = op.attrs.get('axis')
    if (type(axis) is int and len(op.operands) == len(op.results) and
            all(0 <= axis < len(src.typ.shape) and src.typ.shape[axis] == 1 and
                src.typ.shape[:axis] + src.typ.shape[axis+1:] == dst.typ.shape
                for src, dst in zip(op.operands, op.results))):
        return axis
    return None


def program_artifacts(record):
    """Ordered TTGIR snapshots, including a separately supplied final artifact."""
    paths = [allowed_path(stage['path'] if isinstance(stage, dict) else stage)
             for stage in record.get('ttgir_stages') or ()]
    if record.get('ttgir'):
        primary = allowed_path(record['ttgir'])
        if primary not in paths:
            paths.append(primary)
    if not paths: raise InputError('A TTGIR artifact or process bundle is required')
    artifacts = {}
    # Last occurrence wins, as does the last stage containing a GPU function.
    for path in reversed(dict.fromkeys(reversed(paths))):
        if path.suffix not in ('.ttgir', '.mlir'):
            raise InputError('Only TTGIR/MLIR stage files may be opened by the IR model')
        artifacts[str(path)] = artifact_bytes(path)
    return artifacts


def read_program(record):
    return parse_program(program_artifacts(record))


def parse_program(artifacts):
    for path in reversed(artifacts):
        text = artifacts[path][1].decode()
        if re.search(r'tt\.func\s+(?:public\s+)?@', text):
            break
    else:
        raise InputError('TTGIR process bundle contains no GPU function')
    # Match text-mode newline handling while reporting the digest of the file bytes.
    try:
        program = Reader(text.replace('\r\n', '\n').replace('\r', '\n')).read()
    except UnsupportedSyntax as error:
        error.artifact = path
        raise
    program.selected_path = path
    program.paths = list(artifacts)
    program.hashes = {path: entry[0] for path, entry in artifacts.items()}
    if program.wave_size != 64 or program.target != 'hip:gfx936':
        raise UnsupportedTarget('Only the calibrated BW1000/gfx936 Wave64 target is supported')
    return program


@dataclass(frozen=True)
class MemDesc:
    base: str
    shape: tuple
    layout: str
    element_bytes: int
    offset: Expr = Expr()


def memdesc_index_stride(program, source, result):
    """Byte stride of a whole, unpadded HCU stage view, or no proof.

    ViewOpToLLVM indexes by the trailing *allocation* dimensions on TLE.
    It also forwards surviving offsets for a subslice and applies padding
    for other encodings; do not infer a plain address for those cases.
    """
    if (source.storage != 'shared' or result.storage != 'shared'
            or source.element != result.element or source.shape[1:] != result.shape
            or source.allocation_shape != source.shape or source.layout != result.layout
            or 'swizzled_shared' not in program.layouts.raw(result.layout)):
        return None
    trailing = result.allocation_shape[-len(result.shape):]
    if trailing != source.allocation_shape[1:]:
        return None
    return math.prod(trailing) * result.bytes


@dataclass(frozen=True)
class Pointer:
    base: str
    offset: Expr = Expr()
    element_bytes: int = 4
    address_space: int = 1


def known(value):
    if isinstance(value,Expr): return value.known()
    return value if isinstance(value,(int,float,bool)) else None


def selected_value(value, evaluator):
    """Resolve the SSA arm of a scalar select/if in a proved source frame."""
    op=value.producer
    if (op is None or op.opcode not in ('arith.select','scf.if') or not op.operands
            or op.operands[0].typ.shape):
        return None
    truth=known(evaluator.evaluate(op.operands[0]))
    if truth is None:return None
    arm=0 if truth else 1
    if op.opcode=='arith.select':return op.operands[arm+1] if len(op.operands)==3 else None
    if arm<len(op.regions):
        terminal=next((o for o in reversed(op.regions[arm].operations) if o.opcode=='scf.yield'),None)
        if terminal is not None and value.result_index<len(terminal.operands):
            return terminal.operands[value.result_index]
    return None


def _number(literal):
    literal = literal.strip()
    if literal in ('true','false'): return int(literal == 'true')
    try: return int(literal,0)
    except ValueError:
        try: return float(literal)
        except ValueError: return None


from .runtime_facts import Bindings, SSAValueBinding


class Evaluator:
    def __init__(self,program,sizes=None,pid=(0,0,0),grid=(1,1,1),bindings=None,symbolic_runtime=False,evaluation_epoch=(),static_memory=None):
        self.program = program; self.sizes = Bindings(sizes or {}); self.pid = tuple(pid); self.grid = tuple(grid)+(1,)*(3-len(grid))
        self.static_memory=static_memory
        self.bindings = Bindings(bindings or {}); self.evaluation_epoch=tuple(evaluation_epoch); self.cache = {}; self.visiting = set(); self.symbolic_runtime = symbolic_runtime
        self._cache_frame=(self.bindings.version,self.sizes.version,self.evaluation_epoch,self.pid,self.grid,getattr(static_memory,'identity',None))
        self.entry_argument_ids={value.uid for value in program.arguments}
        from .ttgir_facts import CompilerIntegerFacts
        from .analysis_context import program_facts
        facts=program_facts(program)
        if facts.integer is None:facts.integer=CompilerIntegerFacts(program)
        self.compile_facts=facts.integer
        self.expression_facts = getattr(program, 'expression_facts', None)
        self.family_cache = None
        self.analysis_policy=getattr(program,'analysis_policy',{})
        self.tensor_shapes={}
        self.runtime_value_approximations=set()
        if self.expression_facts is not None and not self.bindings and not self.evaluation_epoch and self.static_memory is None:
            self.compile_facts.cache = self.expression_facts.integer
            self.family_cache = self.expression_facts.context(
                self.symbolic_runtime, self.sizes, self.pid, self.grid)
        logical=getattr(program,'logical_facts',None)
        if logical is not None:self.compile_facts.cache=logical.integer

    def opaque(self,kind,fields):
        # Compact content-addressed symbolic DAG nodes. Raw recursively nested
        # repr strings grow exponentially in finite carried-value recurrences.
        # This is value identity only, never a price or payload observation.
        key=hashlib.sha256(repr(fields).encode()).hexdigest()
        return Expr.symbol(kind+':'+key)

    def fork(self,bindings=None,evaluation_epoch=None):
        merged=dict(self.bindings)
        if bindings:merged.update(bindings)
        child = Evaluator(self.program,self.sizes,self.pid,self.grid,merged,self.symbolic_runtime,
                          self.evaluation_epoch if evaluation_epoch is None else evaluation_epoch,self.static_memory)
        child.runtime_facts = getattr(self, 'runtime_facts', None)
        child.tensor_shapes=self.tensor_shapes
        child.runtime_value_approximations=self.runtime_value_approximations
        return child

    def snapshot_binding(self,value):
        """Freeze only the reachable SSA environment, never the whole cache.

        Capturing a live evaluator retained every earlier address/geometry
        entry and unrelated nested-loop output. Scalar symbolic values are
        immutable already. Tensor outputs keep a lazy reachable binding slice,
        with only reachable already-evaluated scalar facts; no tensor contents are observed or enumerated.
        """
        if not value.typ.shape:
            from .abstract_addresses import evaluate as structural_value
            return structural_value(self,value)
        if value.uid in self.bindings:
            return self.bindings[value.uid]
        from .runtime_facts import affine_snapshot
        affine = affine_snapshot(self, value)
        if affine is not None: return affine
        required={};seen=set();pending=[value]
        while pending:
            current=pending.pop()
            if current is None or current.uid in seen:continue
            seen.add(current.uid)
            if current.uid in self.bindings:
                required[current.uid]=self.bindings[current.uid];continue
            if current.initial is not None:pending.append(current.initial)
            op=current.producer
            if op is not None:
                pending.extend(op.operands)
                # SCF and aggregate result evaluation follows terminator
                # operands. Other body intermediates are not environment roots.
                for region in op.regions:
                    for terminator in region.operations:
                        if terminator.opcode in ('scf.yield','scf.condition','tt.reduce.return','tt.scan.return'):
                            pending.extend(terminator.operands)
        snapshot=Evaluator(self.program,self.sizes,self.pid,self.grid,required,self.symbolic_runtime,self.evaluation_epoch,self.static_memory)
        snapshot.runtime_facts = getattr(self, 'runtime_facts', None)
        snapshot.runtime_value_approximations=self.runtime_value_approximations
        if self.evaluation_epoch and len(self.cache) <= 65536:
            # Preserve already evaluated values from THIS frozen SSA frame,
            # rather than replaying the complete carried pointer chain at each
            # coordinate in every later iteration. Keep only reachable UIDs;
            # never retain a live evaluator or its unrelated memory DAGs.
            # The entries are immutable scalar/Pointer/Expr values, with the
            # same bindings, pid, grid and execution epoch as this snapshot.
            snapshot.cache = {key:item for key,item in self.cache.items() if key[0] in seen}
        return SSAValueBinding(snapshot,value)

    def evaluate(self,value,coordinate=()):
        frame=(self.bindings.version,self.sizes.version,self.evaluation_epoch,self.pid,self.grid,getattr(self.static_memory,'identity',None))
        if getattr(self,'_cache_frame',None)!=frame:
            # Bindings are versioned even when a caller changes a known
            # scalar in place. A new abstract-address context must not read
            # an old exact numeric leaf from this evaluator's local cache.
            self.cache.clear();self._cache_frame=frame
            if self.expression_facts is not None and not self.bindings and not self.evaluation_epoch and self.static_memory is None:
                self.family_cache=self.expression_facts.context(self.symbolic_runtime,self.sizes,self.pid,self.grid)
        if value is None: return Expr.symbol('unbound')
        coordinate = tuple(coordinate)
        if value.typ.shape and len(coordinate) != len(value.typ.shape):
            coordinate = (0,)*len(value.typ.shape)
        key = value.uid,coordinate
        if key in self.cache: return self.cache[key]
        # Loop binding updates clear the local cache; they MUST also bypass
        # the unbound family context, even when made after construction.
        shared = self.family_cache if not self.bindings and not self.evaluation_epoch and self.static_memory is None else None
        if shared is not None and key in shared:
            self.expression_facts.hits += 1
            return shared[key]
        facts = getattr(self, 'runtime_facts', None)
        fact_key = (facts.frame(self), key) if facts is not None and facts.share_values and facts.certified(self, value) else None
        if fact_key is not None and fact_key in facts.values:
            facts.hits += 1
            return facts.values[fact_key]
        if key in self.visiting: return Expr.symbol('recurrence:'+str(value.uid))
        self.visiting.add(key)
        try: out = self._value(value,coordinate)
        finally: self.visiting.remove(key)
        self.cache[key] = out
        if fact_key is not None and len(facts.values) < facts.MAX_VALUES:
            facts.values[fact_key] = out
        if shared is not None and len(shared) < self.expression_facts.MAX_VALUES:
            shared[key] = out
            self.expression_facts.misses += 1
        return out

    def integer_cast(self, value, coordinate, operand):
        op = value.producer
        source = op.operands[0]
        source_bits, result_bits = integer_bits(source.typ), integer_bits(value.typ)
        exact = cast_literal(op.opcode, known(operand), source_bits, result_bits)
        if exact is not None:
            return exact
        fact = self.compile_facts.get(source, coordinate)
        if cast_preserves_range(op.opcode, (fact.lower, fact.upper), source_bits, result_bits):
            return operand
        if not self.symbolic_runtime:
            from .runtime_facts import interval
            if cast_preserves_range(op.opcode, interval(self, source), source_bits, result_bits):
                return operand
        # A wrap/sign boundary is a multiple of the sign-bit weight.
        # Inside an aligned residue group, all lanes share the converted
        # origin and keep their exact within-group displacement, even when
        # the numeric origin can overflow.
        if (source_bits is not None and result_bits is not None and isinstance(operand, Expr)
                and type(operand.const) is int and all(type(coefficient) is int for _, coefficient in operand.terms)):
            period = math.gcd(1 << (min(source_bits, result_bits) - 1),
                              *(coefficient for _, coefficient in operand.terms))
            if period > 1:
                residue = operand.const % period
                origin = Expr(operand.const - residue, operand.terms)
                symbol = self.opaque(op.opcode, (source.typ.element, value.typ.element, origin, period))
                return symbol.times(period).plus(residue)

        fact = self.compile_facts.get(value, coordinate)
        symbol = self.opaque(op.opcode, (source.typ.element, value.typ.element, operand))
        return symbol if fact.modulus == 1 else symbol.times(fact.modulus).plus(fact.residue)

    def _value(self,v,c):
        if v.uid in self.bindings:
            value=self.bindings[v.uid]
            value = value.resolve(c) if isinstance(value, SSAValueBinding) else value
            bits = integer_bits(v.typ)
            if bits is not None and type(value) in (int, bool):
                return integer_value(value, bits)
            return value
        if v.producer is None:
            if self.symbolic_runtime and not v.typ.pointer and v.typ.element.startswith('i'):
                proven=self.compile_facts.get(v,c).exact
                if proven is not None:return proven
            if v.initial is not None and not self.symbolic_runtime: return self.evaluate(v.initial,c)
            name = v.name.lstrip('%')
            entry=v.uid in self.entry_argument_ids
            symbol_name=name if entry else name+':block-ssa:'+str(v.uid)
            if v.typ.pointer:
                pointee = IRType((),v.typ.pointee)
                space = re.search(r',\s*(\d+)\s*>',v.typ.element)
                return Pointer(symbol_name,Expr(),pointee.bytes,int(space.group(1)) if space else 1)
            if entry and not self.symbolic_runtime:
                bound = self.sizes.get(name)
                if bound is None:
                    bound = next((val for key, val in self.sizes.items() if key.lower() == name.lower()), None)
                bits = integer_bits(v.typ)
                number = integer_value(bound, bits) if bits is not None else bound
                if isinstance(number, (int, float)):
                    return number
            return Expr.symbol('formal:'+symbol_name+(':'+str(c) if v.typ.shape else ''))
        if self.symbolic_runtime and not v.typ.pointer and v.typ.element.startswith('i'):
            proven=self.compile_facts.get(v,c).exact
            if proven is not None:return proven
        op = v.producer; code = op.opcode; a = op.operands
        if code in ('arith.andi','arith.ori','arith.xori') and len(a)==2 and a[0].uid==a[1].uid:
            return 0 if code=='arith.xori' else self.evaluate(a[0],c)
        nonlinear={'arith.andi','arith.ori','arith.xori','arith.shli','arith.shrui','arith.shrsi',
                   'arith.divsi','arith.divui','arith.remsi','arith.remui'}
        if (self.static_memory is None and not self.symbolic_runtime and v.typ.element!='i1' and code in nonlinear and
                self.analysis_policy.get('runtime_data_estimates') and self.analysis_policy.get('nonlinear_runtime_value_atoms')):
            from .runtime_estimates import runtime_dependent,coordinate_axes
            if runtime_dependent(v):
                exact=self.compile_facts.get(v,c).exact
                if exact is not None:return exact
                from .predicate_estimates import estimates
                from types import SimpleNamespace
                literal=estimates(SimpleNamespace(eval=self))
                available=[literal.literal(value,c) for value in a]
                preserve_congruence=False
                if code in ('arith.divsi','arith.divui','arith.shrsi','arith.shrui') and len(a)>1 and type(available[1]) is int:
                    divisor=(1<<available[1]) if 'shr' in code and 0<=available[1]<a[0].typ.bits else available[1] if 'shr' not in code else 0
                    preserve_congruence=divisor>0 and divisor&(divisor-1)==0 and self.compile_facts.get(a[0],c).modulus>=divisor
                if any(value is None for value in available) and not preserve_congruence:
                    axes=coordinate_axes(v,self.program)
                    self.runtime_value_approximations.add(op.uid)
                    return self.opaque('runtime-data-value',(op.uid,code,v.typ.element,v.typ.shape,v.result_index,
                        tuple(c[axis] for axis in sorted(axes)),self.pid,self.grid,self.evaluation_epoch,
                        tuple(sorted(self.sizes.items())),tuple(available)))
        def ev(index,coord=None): return self.evaluate(a[index],c if coord is None else coord) if index < len(a) else Expr.symbol('missing:'+str(op.uid)+':'+str(index))
        if code == 'arith.constant':
            s = op.attrs.get('literal',''); dense = re.match(r'dense<(.*)>',s)
            if dense:
                literal = dense.group(1)
                if literal.startswith('['): return Expr.symbol('dense-array:'+str(op.uid)+':'+str(c))
                number = _number(literal)
            else: number = _number(s)
            bits = integer_bits(v.typ)
            if bits is not None:
                number = integer_value(number, bits)
            return number if number is not None else Expr.symbol('constant:'+s)
        if code == 'tt.get_program_id': return Expr.symbol('program_id:'+str(op.attrs.get('dimension',0))) if self.symbolic_runtime else self.pid[op.attrs.get('dimension',0)]
        if code == 'tt.get_num_programs': return Expr.symbol('num_programs:'+str(op.attrs.get('dimension',0))) if self.symbolic_runtime else self.grid[op.attrs.get('dimension',0)]
        if code == 'tt.make_range': return op.attrs.get('start',0)+(c[0] if c else 0)
        if code == 'tt.reduce':
            axis = singleton_reduction_axis(op)
            if axis is not None:
                return ev(v.result_index, c[:axis] + (0,) + c[axis:])
        if code in ('tt.splat','tt.broadcast'):
            shape = a[0].typ.shape if a else ()
            return ev(0,tuple(0 if n == 1 else x for x,n in zip(c,shape)) if shape else ())
        if code == 'tt.expand_dims':
            axis = op.attrs.get('axis',0); return ev(0,c[:axis]+c[axis+1:])
        if code == 'tt.reshape':
            flat = 0
            for index,n in zip(c,v.typ.shape): flat = flat*n+index
            coord = []
            for n in reversed(a[0].typ.shape): coord.append(flat%n); flat //= n
            return ev(0,tuple(reversed(coord)))
        if code == 'tt.trans':
            order = op.attrs.get('order',list(reversed(range(len(c))))); coord = [0]*len(c)
            for i,d in enumerate(order): coord[d] = c[i]
            return ev(0,tuple(coord))
        if code == 'tt.join': return ev(c[-1],c[:-1])
        if code == 'tt.split': return ev(0,c+(v.result_index,))
        if code == 'ttg.local_alloc':
            return MemDesc('shared:'+str(v.uid),v.typ.shape,v.typ.layout,v.typ.bytes)
        if code == 'ttg.memdesc_index':
            desc = ev(0,())
            stride = memdesc_index_stride(self.program, a[0].typ, v.typ)
            if stride is not None and isinstance(desc,MemDesc):
                index = ev(1,()); offset = expression(index).times(stride)
                return MemDesc(desc.base,v.typ.shape,v.typ.layout,desc.element_bytes,desc.offset.plus(offset))
        if code == 'tle.local_pointers':
            desc = ev(0,())
            if isinstance(desc,MemDesc): return Pointer(desc.base,Expr(desc.offset.const//desc.element_bytes,tuple((k,coef//desc.element_bytes) for k,coef in desc.offset.terms)).plus(ev(1)),desc.element_bytes,3)
        if code in INTEGER_CASTS:
            return self.integer_cast(v, c, ev(0))
        if code in ('ttg.convert_layout','tt.bitcast','arith.extf','arith.truncf'):
            return ev(0)
        if code == 'tt.addptr':
            p, offset = ev(0), ev(1)
            if isinstance(p,Pointer): return Pointer(p.base,p.offset.plus(offset),p.element_bytes,p.address_space)
        if code == 'tt.load' or code == 'hcug.buffer_load':
            if self.static_memory is not None:
                from ..static_memory import read_load
                initialized=read_load(self,v,c,self.evaluate)
                if initialized is not None:return initialized
            mask_index = 2 if code == 'hcug.buffer_load' else 1
            if len(a) > mask_index and a[mask_index].typ.element == 'i1':
                enabled = known(ev(mask_index))
                if enabled == 0:
                    # Masked loads carry an explicit other value (or the
                    # dialect's zero default). Do not manufacture loaded-index
                    # symbols on statically inactive components.
                    return ev(mask_index+1) if len(a) > mask_index+1 else 0
            pointer = ev(0)
            if code == 'hcug.buffer_load' and isinstance(pointer,Pointer):
                offset = ev(1); pointer = Pointer(pointer.base,pointer.offset.plus(offset),v.typ.bytes,pointer.address_space)
            if isinstance(pointer,Pointer):
                # Equal addresses within one load may share a value, but two
                # loads separated by effects are not a TTGIR pure expression.
                # A differing dynamic mask/other value also defeats equality.
                masking=tuple(ev(i) for i in range(mask_index,len(a))) if len(a)>mask_index else ()
                return self.opaque('load',(op.uid,self.evaluation_epoch,v.typ.element,pointer.base,pointer.offset,masking))
            return Expr.symbol('load:'+str(op.uid)+':'+repr(self.evaluation_epoch)+':'+str(c))
        if code == 'scf.while':
            from .ttgir_while import analyze_while
            plan, _ = analyze_while(self, op)
            if plan is not None:
                final = plan.before_bindings(op, self, plan.count)
                before = self.fork(final, self.evaluation_epoch + ((op.uid, 'while-exit', plan.count),))
                return before.evaluate(plan.forwarded[v.result_index], c)
        if code == 'scf.if':
            condition = known(ev(0))
            branches = op.regions if condition is None else op.regions[0:1] if condition else op.regions[1:2]
            alternatives = []
            for branch in branches:
                terminator = next((o for o in reversed(branch.operations) if o.opcode == 'scf.yield'),None)
                if terminator and v.result_index < len(terminator.operands):
                    alternatives.append(self.evaluate(terminator.operands[v.result_index],c))
            if alternatives and all(item == alternatives[0] for item in alternatives): return alternatives[0]
            return self.opaque('region-select',(op.uid,self.evaluation_epoch,v.result_index,c,tuple(alternatives)))
        if code == 'arith.select':
            condition = known(ev(0))
            if condition is not None: return ev(1 if condition else 2)
            x,y = ev(1),ev(2)
            if x == y: return x
            return self.opaque('select',(ev(0),x,y))
        if code.startswith('arith.cmp'):
            x,y = known(ev(0)),known(ev(1))
            if x is None or y is None: return self.opaque('predicate',(code,op.attrs.get('predicate','eq'),a[0].typ.element,ev(0),ev(1)))
            result=comparison_literal(op.attrs.get('predicate','eq'),x,y,integer_bits(a[0].typ) if code=='arith.cmpi' else None)
            if result is not None:return result
        if code.startswith('arith.') and len(a) >= 2:
            x,y = ev(0),ev(1); kx,ky = known(x),known(y); op_name = code[6:]
            if v.typ.element=='i1':
                if op_name=='andi':
                    if kx==0 or ky==0:return 0
                    if kx==1:return y
                    if ky==1:return x
                elif op_name=='ori':
                    if kx==1 or ky==1:return 1
                    if kx==0:return y
                    if ky==0:return x
            if kx is not None and ky is not None:
                result = binary_literal(op_name, kx, ky, integer_bits(v.typ))
                if result is not None:
                    return result
                return self.opaque(op_name, (a[0].typ.element, v.typ.element, x, y))
            if op_name in ('addi','subi'):
                if isinstance(x,(Expr,int)) and isinstance(y,(Expr,int)):
                    return expression(x).plus(expression(y).times(-1 if op_name == 'subi' else 1))
            if op_name == 'muli':
                if isinstance(kx,int) and isinstance(y,(Expr,int)): return expression(y).times(kx)
                if isinstance(ky,int) and isinstance(x,(Expr,int)): return expression(x).times(ky)
            # Compiler-visible congruence can prove quotient equivalence
            # without knowing a runtime/induction value. For example, for an
            # IV divisible by 32, (IV+0)/32 == (IV+16)/32. This is not folding
            # the loop to its first iteration or using the instance extent.
            if op_name in ('divsi','divui','shrsi','shrui') and isinstance(ky,int) and isinstance(x,Expr):
                divisor=(1<<ky) if op_name.startswith('shr') and 0<=ky<a[0].typ.bits else ky if not op_name.startswith('shr') else 0
                fact=self.compile_facts.get(a[0],c)
                nonnegative=op_name.endswith('ui') or fact.lower is not None and fact.lower>=0
                if divisor>0 and divisor&(divisor-1)==0 and fact.modulus>=divisor and nonnegative:
                    aligned=x.plus(-(fact.residue%divisor))
                    return self.opaque(op_name+':congruent',(a[0].typ.bits,divisor,aligned))
            return self.opaque(op_name,(a[0].typ.element,v.typ.element,x,y))
        if code.startswith(('arith.','math.')) or code in ('tt.fp_to_fp','tt.clampf'):
            return self.opaque(code,(v.typ.element,v.result_index,tuple(ev(i) for i in range(len(a))),op.attrs))
        return self.opaque(code,(op.uid,self.evaluation_epoch,v.result_index,c))

    def loop_count(self,op):
        from .abstract_addresses import evaluate as structural_value
        if op.opcode == 'scf.for' and len(op.bounds) == 3:
            vals = [known(structural_value(self,v)) for v in op.bounds]
            count, vals = for_trip_count(vals, integer_bits(op.induction.typ),
                                         unsigned=op.attrs.get('unsignedCmp', False))
            if count is not None:
                return count, {'bounds': vals, 'source': 'TTGIR scalar expressions + explicitly bound instance/caller dimensions'}
            if all(type(value) in (int, bool) for value in vals):
                return None, {'bounds': vals, 'source': 'invalid TTGIR step or induction overflow'}
            from ..static_memory import uniform_trip_count
            count,proof=uniform_trip_count(self,op)
            if count is not None:return count,proof
            return None, {'bounds':vals,'source':'unresolved TTGIR loop bounds'}
        if op.opcode == 'scf.while':
            from .ttgir_while import analyze_while
            plan, proof = analyze_while(self, op)
            return plan.count if plan is not None else None, proof
        return None, {'source':'non-affine/dynamic loop retained as a mechanism gap'}
