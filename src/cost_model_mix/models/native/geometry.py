"""Symbolic lane address analysis from LLVM IR.
Loaded indices remain symbolic. Equal loads and affine offsets preserve groups,
so gather coalescing need not assume that every runtime address is unknowable.
"""
import math
from dataclasses import dataclass,field
from collections import defaultdict
from fractions import Fraction
from functools import lru_cache
from collections.abc import Sequence
from itertools import repeat
from operator import index as integer_index
import re,math,hashlib

@dataclass(frozen=True)
class Expr:
    const:int=0
    terms:tuple=()
    @staticmethod
    def symbol(name):
        return _symbol_expr(name)
    def plus(self,other):
        other=expression(other);d=defaultdict(int,self.terms)
        for k,v in other.terms:d[k]+=v
        const=self.const+other.const;terms=tuple(sorted((k,v) for k,v in d.items() if v))
        return _constant_expr(const) if type(const) is int and not terms else Expr(const,terms)
    def times(self,n):
        const=self.const*n;terms=tuple((k,v*n) for k,v in self.terms if v*n)
        return _constant_expr(const) if type(const) is int and not terms else Expr(const,terms)
    def known(self):return self.const if not self.terms else None
    def __hash__(self):
        # Exact immutable DAG operands are hashed repeatedly by interning.
        value=self.__dict__.get('_exact_hash')
        if value is None:
            value=hash((self.const,self.terms));object.__setattr__(self,'_exact_hash',value)
        return value
    def key(self):
        # Cache the EXACT old representation, not a new symbolic naming
        # scheme: bank/group identities and proof strings stay unchanged.
        key=self.__dict__.get('_exact_key')
        if key is None:
            key=repr((self.const,self.terms));object.__setattr__(self,'_exact_key',key)
        return key

@lru_cache(maxsize=65536)
def _symbol_expr(name):
    if len(name)>160:
        prefix=name.split(':',1)[0]
        name=prefix+':sha256:'+hashlib.sha256(name.encode()).hexdigest()
    return Expr(0,((name,1),))

@lru_cache(maxsize=8192,typed=True)
def _constant_expr(value):return Expr(value)

def expression(value):return value if isinstance(value,Expr) else _constant_expr(int(value))


def outside_buffer(offset,width,bound):
    """Whole OOB span only; partial accesses and uint32 wrap stay feasible."""
    value=expression(offset).known()
    if value is None or bound is None:return False
    value &= 0xffffffff
    return value>=bound and value+width<=1<<32

def _opaque_expression(opcode, operands):
    # Expr equality intentionally treats 1 == 1.0. Opaque source identities
    # do not: preserve the EXACT old operand representations, including signed
    # zero and rational constants, before interning. Expr.key() is memoized.
    return _intern_opaque(opcode,tuple(v.key() if isinstance(v,Expr) else v for v in operands))


@lru_cache(maxsize=65536)
def _intern_opaque(opcode, keys):
    return Expr.symbol('opaque:'+opcode+':'+repr(keys))


def low_bit_update(op, affine, constant):
    """OR/XOR a constant into low bits fixed by affine coefficients."""
    if constant is None or constant < 0:
        return None
    period = 1 << constant.bit_length()
    if any(coefficient % period for _, coefficient in affine.terms):
        return None
    base = affine.const
    return affine.plus(((base | constant) if op == 'or' else (base ^ constant)) - base)


def size_of(typ):
    typ=typ.strip()
    compact=re.fullmatch(r'v(\d+)(i\d+|f\d+|bf16)',typ)
    if compact:
        return int(compact.group(1))*size_of(compact.group(2))
    if typ.startswith('ptr'):return 8
    v=re.match(r'<(\d+) x (.+)>',typ)
    if v:return int(v.group(1))*size_of(v.group(2))
    a=re.match(r'\[(\d+) x (.+)\]',typ)
    if a:return int(a.group(1))*size_of(a.group(2))
    if typ in ('half','bfloat','bf16'):return 2
    if typ=='float':return 4
    if typ=='double':return 8
    m=re.fullmatch(r'[if](\d+)',typ)
    return max(1,(int(m.group(1))+7)//8) if m else 1

@dataclass
class Access:
    kind:str
    width:int
    base:str
    offsets:list
    active:list
    block:str
    value:str
    provenance:str
    issued:list=field(default_factory=list)
    atomic_operation:str=''
    returns_value:bool=False
    unknown_control:bool=False
    known_active:list=field(default_factory=list)
    source_location:tuple=()
    raw_byte_window:tuple=()
    buffer_resource:bool=False

    def geometry(self,wave_size=64,line_size=64):
        from ..memory_geometry import wave_geometry,address_ranges
        waves=wave_geometry(self.offsets,self.active,self.width,wave_size,line_size,expression)
        result={'waves':waves,'base':self.base,'width':self.width,'kind':self.kind,'source':'LLVM SSA symbolic lane addresses','unknown_control':self.unknown_control or any(x is None for x in self.active),'llvm_debug_location':list(self.source_location),
                'static_access_id':(self.block,self.value,self.provenance)}
        result['address_ranges'],result['address_ranges_complete']=address_ranges(self.offsets,self.active,self.width,expression)
        if any(wave.get('symbolic_phase_bound') for wave in waves):
            result['analysis_approximation']={'kind':'runtime-data structural address/value abstraction',
                'contract':'Affine unknown common translations retain their feasible byte phases; no numeric residue is assumed.'}
        if self.issued:
            result['issued_waves']=sum(any(self.issued[i:i+wave_size]) for i in range(0,len(self.issued),wave_size))
            result['out_of_bounds_lanes']=sum(bool(i) and not bool(a) for i,a in zip(self.issued,self.active))
        if self.known_active:
            # Runtime-data-dependent lanes stay feasible in `waves`; the
            # compile-proven lane set is the knowable service point.
            result['known_waves']=wave_geometry(self.offsets,self.known_active,self.width,wave_size,line_size,expression)
        if self.buffer_resource:
            result['requires_buffer_resource'] = True
        if self.raw_byte_window:
            lo, hi = self.raw_byte_window
            # The descriptor base has an unknown line phase. The inclusive
            # union of every possible byte can straddle one extra line.
            span = hi - lo + self.width
            limit = 1 + (span + line_size - 2) // line_size
            for row in waves + result.get('known_waves', []):
                row['lines'] = min(row['lines'], limit)
                row['phase32_lines'] = min(row['phase32_lines'], math.ceil(wave_size / 32) * limit)
            result['raw_byte_offset_window'] = self.raw_byte_window
        if self.atomic_operation:
            result['atomic_operation']=self.atomic_operation;result['returns_value']=self.returns_value
            # Distinct symbolic values do not prove distinct runtime addresses.
            # Only fully known relative offsets can select a contention curve.
            known_unique=[]
            for start in range(0,len(self.offsets),wave_size):
                active_offsets=[off for off,en in zip(self.offsets[start:start+wave_size],self.active[start:start+wave_size]) if en]
                values=[expression(off).known() if off is not None else None for off in active_offsets]
                known_unique.append(len(set(values)) if values and all(v is not None for v in values) else None)
            result['known_atomic_unique_addresses_per_wave']=known_unique
        if self.kind.startswith('lds'):
            result['lds_lane_offsets']=[{'constant':expression(x).const,'symbol_group':hashlib.sha256(repr(expression(x).terms).encode()).hexdigest()[:20],'symbolic':bool(expression(x).terms),'bank_terms':[(hashlib.sha256(k.encode()).hexdigest()[:20],v%128) for k,v in expression(x).terms if v%128], 'active':bool(en)} if x is not None else {'unknown':True,'active':bool(en)} for x,en in zip(self.offsets,self.active)]
        return result

SSA=r'%[-\w.$]+'
def predicate(value):
    """LLVM i1 value as known bool or unknown, never sampled runtime data."""
    if isinstance(value,bool):return value
    if isinstance(value,Expr) and value.known() in (0,1):return bool(value.known())
    return None

def buffer_arguments(text):
    """Pure parser shared by demand discovery and the actual interpreter."""
    m=re.search(r'@llvm\.amdgcn\.(raw|struct)\.(?:ptr\.)?buffer\.(load|store)\.([\w]+)\(',text)
    if not m:return None
    form,operation,typ=m.groups();depth=0;current='';args=[]
    for ch in text[m.end():]:
        if ch in '<[(':depth+=1
        elif ch in '>])':
            if ch==')' and depth==0:args.append(current.strip());break
            depth-=1
        if ch==',' and depth==0:args.append(current.strip());current=''
        else:current+=ch
    desc_i=0 if operation=='load' else 1
    offset_i=desc_i+(2 if form=='struct' else 1)
    if len(args)<=offset_i:return None
    return form,operation,typ,args,desc_i,offset_i


@lru_cache(maxsize=16)
def memory_value_slice(text,with_control=False,memory_kinds=None,static_inputs=False):
    """Demand-driven data/control SSA closure, including implicit LDS edges.

    Load control values are deliberately opaque in the original interpreter,
    even if a prior LDS store made their DATA value known. Stop that control
    dependency at the load, not at an invented input value. Address-selects
    consume their predicate's control value, not its data expression. Shared
    payloads are required only if an LDS DATA result reaches an address.
    """
    if len(re.findall(r'^define\b',text,re.M))>1:
        # The original reader is textual, not a callgraph expander. Reused SSA
        # spellings across functions must not share a demand graph.
        all_values=set(re.findall(SSA,text))
        return (all_values,all_values,all_values,True) if with_control else all_values
    definitions={};data_definitions={};data_roots=set();control_roots=set()
    shared_loads=set();shared_payloads=set();opaque_control_loads=set();integer_global_loads=set()
    selectors={};control_defined=set()
    for raw in text.splitlines():
        line=raw.strip();match=re.match(r'('+SSA+r')\s*=\s*(.+)',line)
        rhs=match[2] if match else line
        refs=re.findall(SSA,rhs)
        load=re.match(r'load\s+(.+?),\s+ptr(?:\s+addrspace\((\d+)\))?\s+(.+?)(?=,\s*(?:align|!|syncscope)|$)',rhs)
        selector=re.match(r'select\s+i1\s+('+SSA+r'),\s+.+?\s+('+SSA+r'|-?\d+),\s+.+?\s+('+SSA+r'|-?\d+)',rhs)
        buffer=buffer_arguments(rhs)
        if match:
            dst=match[1];definitions[dst]=refs;data_definitions[dst]=refs
            if selector:
                selectors[dst]=selector[1];data_definitions[dst]=refs[1:]
            explicit=(load is not None or buffer is not None and buffer[1]=='load' or selector is not None
                or re.match(r'(and|or|xor)\s+i1\s+',rhs)
                or re.match(r'(add|sub|mul|and|or|xor|shl|lshr|ashr|udiv|sdiv|urem|srem)(?:\s+\w+)*\s+i\d+\s+.+?,',rhs)
                or re.match(r'icmp\s+\w+\s+i\d+\s+.+?,',rhs)
                or re.match(r'(?:zext|sext|trunc|ptrtoint|inttoptr|addrspacecast|bitcast)\s+.+?\s+('+SSA+r')\s+to\s+',rhs)
                or re.match(r'phi\s+i\d+\s+\[',rhs))
            if explicit or any(v in control_defined for v in refs):control_defined.add(dst)
            if buffer is not None and buffer[1]=='load':opaque_control_loads.add(dst)
            if buffer is not None and buffer[1]=='load' and re.fullmatch(r'i(?:8|16|32|64)',buffer[2]):integer_global_loads.add(dst)
            if load:
                opaque_control_loads.add(dst)
                if load[2]=='3':shared_loads.add(dst)
                elif re.fullmatch(r'i(?:8|16|32|64)',load[1]):integer_global_loads.add(dst)
        if rhs.startswith(('br ','switch ','indirectbr ')):
            control_roots.update(refs)
        elif rhs.startswith(('atomicrmw ','cmpxchg ')):
            data_roots.update(refs)
        elif re.match(r'load\s',rhs):
            kind='lds_load' if load is not None and load[2]=='3' else 'vmem_load'
            if memory_kinds is None or kind in memory_kinds:data_roots.update(refs)
        elif rhs.startswith('store '):
            store=re.match(r'store\s+(.+?)\s+('+SSA+r'|-?\d+),\s+ptr(?:\s+addrspace\((\d+)\))?\s+(.+?)(?=,\s*(?:align|!|syncscope)|$)',rhs)
            kind='lds_store' if store is not None and store[3]=='3' else 'vmem_store'
            if memory_kinds is None or kind in memory_kinds:data_roots.update(re.findall(SSA,rhs if store is None else store[4]))
            if store is not None and store[3]=='3':shared_payloads.update(re.findall(SSA,store[2]))
        elif '@llvm.amdgcn.' in rhs and 'buffer.' in rhs:
            store=re.search(r'@llvm\.amdgcn\.(?:raw|struct)\.(?:ptr\.)?buffer\.store\.[\w]+\(',rhs)
            operands=rhs
            if store:
                depth=0
                for i,char in enumerate(rhs[store.end():],store.end()):
                    if char in '<[(':depth+=1
                    elif char in '>])':depth-=1
                    elif char==',' and depth==0:operands=rhs[i+1:];break
            kind='vmem_store' if store else 'vmem_load'
            if memory_kinds is None or kind in memory_kinds:data_roots.update(re.findall(SSA,operands))
        elif not match and ('call ' in rhs or rhs.startswith('ret ')):
            data_roots.update(refs)
    data=set();control=set();pending_data=list(data_roots);pending_control=list(control_roots)
    from .parsed_ir import shared_reaching_payloads
    reaching_payloads = shared_reaching_payloads(text)
    shared_required=False
    while pending_data or pending_control:
        while pending_data:
            value=pending_data.pop()
            if value in data:continue
            data.add(value);pending_data.extend(data_definitions.get(value,()))
            if value in selectors:pending_control.append(selectors[value])
            if value in shared_loads:
                payloads = shared_payloads if reaching_payloads is None else reaching_payloads.get(value, shared_payloads)
                # A literal LDS store has no SSA payload dependency, but its
                # value can still feed this live address-producing load.
                # Reaching-def payload emptiness is not absence of a store.
                shared_required = True
                pending_data.extend(payloads)
        while pending_control:
            value=pending_control.pop()
            if value in control:continue
            control.add(value)
            if value not in control_defined:pending_data.append(value)
            if static_inputs and value in integer_global_loads:pending_data.extend(definitions.get(value,()))
            if value not in opaque_control_loads:pending_control.extend(definitions.get(value,()))
    reachable=data|control
    return (reachable,control,data,shared_required) if with_control else reachable

class _UniformValues(Sequence):
    """A proven lane-uniform SSA value; never a sampled lane approximation."""
    __slots__=('scalar','count')
    def __init__(self,scalar,count):self.scalar=scalar;self.count=count
    def __len__(self):return self.count
    def __iter__(self):return repeat(self.scalar,self.count)
    def __getitem__(self,index):
        if isinstance(index,slice):return _UniformValues(self.scalar,len(range(*index.indices(self.count))))
        index=integer_index(index)
        if not -self.count<=index<self.count:raise IndexError('lane index out of range')
        return self.scalar
    def __eq__(self,other):
        if not isinstance(other,Sequence):return NotImplemented
        if len(other)!=self.count:return False
        if isinstance(other,_UniformValues):return not self.count or self.scalar==other.scalar
        return all(value==self.scalar for value in other)
    __hash__=None


class LaneAnalyzer:
    def __init__(self,text,num_waves=1,sizes=None,program_ids=None,collect_execution=False,slice_values=False,retain_values=True,memory_kinds=None,static_memory=None,grid_shape=()):
        self.text=text;self.n=num_waves*64;self.sizes=sizes or {};self.pid=program_ids or (0,0,0)
        self.memory_kinds=frozenset(memory_kinds) if memory_kinds is not None else None
        self.static_memory=static_memory
        self.symbol_bounds={f'program_id:{axis}':(0,extent-1) for axis,extent in enumerate(grid_shape)}
        self.relevant_values,self.control_needed,self.data_needed,self.track_shared_data = memory_value_slice(text,with_control=True,memory_kinds=self.memory_kinds,static_inputs=static_memory is not None) if slice_values else (None,None,None,True)
        self.values={};self.definitions={};self.roots={};self.accesses=[];self.memory={};self.buffer_descriptors={};self.buffer_selects={};self.warnings=[]
        self.current_block='entry';self.current_mask=[True]*self.n;self.incoming={}
        self.collect_execution=collect_execution;self.execution_scopes={};self.last_scope_mask=None;self.last_scope_bits=None
        self.predecessors=defaultdict(set);self.edge_masks={};self.visited_blocks=set();self.control_values={}
        from .parsed_ir import structure
        self.lines, predecessors, self.entry_block, self.debug_metadata = structure(text)
        self.predecessors = predecessors
        self.arg_names=[];self._parse_signature();self.debug_cache={}
        from .parsed_ir import value_lifetimes
        self.dead_values={} if retain_values else value_lifetimes(text)

    def execution_lines(self):
        for index,line in enumerate(self.lines):
            yield line
            # Run after all dispatch paths, including their early continues.
            for value in self.dead_values.get(index,()):
                self.values.pop(value,None);self.control_values.pop(value,None)
                self.buffer_selects.pop(value,None)

    def broadcast(self,v):return _UniformValues(v,self.n)
    def map_values(self,values,function):
        if isinstance(values,_UniformValues) and values:return self.broadcast(function(values.scalar))
        return [function(v) for v in values]
    def compact_values(self,values):
        if isinstance(values,_UniformValues):return values
        if values and all(v==values[0] for v in values):return self.broadcast(values[0])
        return values

    @staticmethod
    def repeated_pairs(a,b,operation):
        count=min(len(a),len(b))
        if count<128:return None
        indices=range(0,count,max(1,count//32))
        # This sample chooses a CPU implementation, never a lane value or a
        # geometry approximation. Every actual pair is still evaluated.
        keys={(id(a[i]),id(b[i])) for i in indices}
        if len(keys)>len(indices)//2:return None
        memo={};out=[]
        for x,y in zip(a,b):
            key=id(x),id(y)
            if key not in memo:memo[key]=operation(x,y)
            out.append(memo[key])
        return out
    def _parse_signature(self):
        m=re.search(r'define\b.*?@[-\w.$]+\((.*?)\)\s*(?:local_unnamed_addr|#\d+|\{)',self.text,re.S)
        if not m:return
        for segment in m.group(1).split(','):
            syms=re.findall(SSA,segment)
            if not syms:continue
            name=syms[-1];self.arg_names.append(name)
            if 'ptr' in segment:
                self.values[name]=self.broadcast(Expr.symbol('ptr:'+name));self.roots[name]={name}
            elif name.lstrip('%') in self.sizes:self.values[name]=self.broadcast(Expr(int(self.sizes[name.lstrip('%')])) )
            else:self.values[name]=self.broadcast(Expr.symbol('arg:'+name))

    def value(self,token):
        token=token.strip()
        syms=re.findall(SSA,token)
        if syms:
            if syms[-1] in self.values:return self.values[syms[-1]]
            return self.broadcast(Expr.symbol('ssa:'+syms[-1]))
        if token in ('true','false'):return self.broadcast(token=='true')
        m=re.search(r'(?:^|\s)(-?\d+)\s*$',token)
        if m:return self.broadcast(Expr(int(m.group(1))))
        return self.broadcast(Expr.symbol('literal:'+token))

    def control_value(self,token):
        symbols=re.findall(SSA,token)
        if symbols and symbols[-1] in self.control_values:return self.control_values[symbols[-1]]
        return self.value(token)

    def needs_control(self,dst):return self.control_needed is None or dst in self.control_needed
    def needs_data(self,dst):return self.data_needed is None or dst in self.data_needed

    def unknown_control_load(self,dst):
        if dst is not None and self.needs_control(dst):self.control_values[dst]=[Expr.symbol('runtime-memory-control:'+dst+':lane='+str(i)) for i in range(self.n)]

    def initialized_load(self,access,dst,conditional=()):
        if self.static_memory is None or access.kind!='vmem_load' or dst is None:return
        known=access.known_active or access.active
        folded=[self.static_memory.read_bytes(access.base,offset,access.width,self.symbol_bounds)
                if enabled and known[lane] and not (conditional and conditional[lane]) else None
                for lane,(offset,enabled) in enumerate(zip(access.offsets,access.active))]
        if not any(value is not None for value in folded):return
        for name,needed in (('values',self.needs_data(dst)),('control_values',self.needs_control(dst))):
            if needed:
                mapping=getattr(self,name);old=mapping.get(dst,self.broadcast(Expr.symbol('uninitialized:'+dst)))
                mapping[dst]=self.compact_values([expression(value) if value is not None else previous for value,previous in zip(folded,old)])

    def phi_value(self,dst,rhs,control=False):
        if not control:
            from .parsed_ir import uniform_entry_inductions
            recurrence = uniform_entry_inductions(self.text).get(dst)
            if recurrence:
                initial, step = recurrence
                return self.broadcast(Expr(initial, (('loop-iteration:'+dst, step),)))
        incoming=re.findall(r'\[\s*([^,]+),\s*%([-\w.$]+)\s*\]',rhs)
        values=[]
        for token,parent in incoming:
            data=self.control_value(token) if control else self.value(token)
            mask=self.edge_masks.get((parent,self.current_block),[None]*self.n)
            values.append((data,mask))
        result=[]
        for lane in range(self.n):
            possible=[data[lane] for data,mask in values if mask[lane] is not False]
            if possible and all(x==possible[0] for x in possible):result.append(possible[0])
            else:
                keys=tuple(expression(x).key() if x is not None else 'unknown' for x in possible)
                result.append(Expr.symbol('phi:'+dst+':'+repr(keys)))
        return self.compact_values(result)

    def binary(self,op,a,b):
        if isinstance(a,_UniformValues) and isinstance(b,_UniformValues) and a and b:
            return self.broadcast(self.binary(op,[a.scalar],[b.scalar])[0])
        reused=self.repeated_pairs(a,b,lambda x,y:self.binary(op,[x],[y])[0])
        if reused is not None:return self.compact_values(reused)
        out=[]
        for x,y in zip(a,b):
            x=expression(x) if x is not None else Expr.symbol('unknown-x');y=expression(y) if y is not None else Expr.symbol('unknown-y')
            xv=x.known();yv=y.known()
            if op=='add':z=x.plus(y)
            elif op=='sub':z=x.plus(y.times(-1))
            elif op=='mul' and xv is not None:z=y.times(xv)
            elif op=='mul' and yv is not None:z=x.times(yv)
            elif op=='shl' and yv is not None:z=x.times(1<<yv)
            elif op in ('udiv','sdiv','lshr','ashr') and yv is not None and yv>=0:
                d=(1<<yv) if op in ('lshr','ashr') else yv
                if d and all(v%d==0 for _,v in x.terms):z=Expr(x.const//d,tuple((k,v//d) for k,v in x.terms))
                else:z=Expr.symbol(op+':'+x.key()+':'+y.key())
            elif op in ('and','or','xor','urem','srem') and xv is not None and yv is not None:
                try:z=Expr({'and':lambda:xv&yv,'or':lambda:xv|yv,'xor':lambda:xv^yv,'urem':lambda:xv%yv,'srem':lambda:xv%yv}[op]())
                except ZeroDivisionError:z=Expr.symbol('invalid-remainder')
            elif op in ('or', 'xor') and (xv is not None or yv is not None):
                z = low_bit_update(op, x, yv) if yv is not None else low_bit_update(op, y, xv)
                if z is None:
                    z = Expr.symbol(op + ':' + x.key() + ':' + y.key())
            elif op=='and' and yv is not None and yv>=0 and yv&(yv+1)==0 and all(v%(yv+1)==0 for _,v in x.terms):z=Expr(x.const&yv)
            elif op in ('urem','srem') and yv and all(v%yv==0 for _,v in x.terms):z=Expr(x.const%yv)
            else:z=Expr.symbol(op+':'+x.key()+':'+y.key())
            out.append(z)
        return out

    def compare(self,pred,a,b,bits=None):
        if isinstance(a,_UniformValues) and isinstance(b,_UniformValues) and a and b:
            return self.broadcast(self.compare(pred,[a.scalar],[b.scalar],bits)[0])
        reused=self.repeated_pairs(a,b,lambda x,y:self.compare(pred,[x],[y],bits)[0])
        if reused is not None:return self.compact_values(reused)
        out=[]
        for x,y in zip(a,b):
            if isinstance(x,Expr) and isinstance(y,Expr):
                if bits is not None and x.known() is not None and y.known() is not None:
                    from ..ttgir.scalar_literals import comparison_literal
                    result=comparison_literal(pred,x.known(),y.known(),bits)
                    if result is not None:out.append(bool(result));continue
                d=x.plus(y.times(-1));v=d.known()
                if v is not None:
                    out.append({'eq':v==0,'ne':v!=0,'slt':v<0,'ult':v<0,'sle':v<=0,'ule':v<=0,'sgt':v>0,'ugt':v>0,'sge':v>=0,'uge':v>=0}.get(pred));continue
            # Keep unknown predicates as symbolic SSA values. Collapsing
            # them to None made ordinary phi/and/opaque arithmetic crash the
            # whole memory analysis and discarded every access silently.
            xkey=expression(x).key() if x is not None else 'unknown-x'
            ykey=expression(y).key() if y is not None else 'unknown-y'
            out.append(Expr.symbol('cmp:'+pred+':'+xkey+':'+ykey))
        return out

    def boolean(self,op,left,right,dst):
        values=[]
        for lane,(a,b) in enumerate(zip(left,right)):
            a,b=predicate(a),predicate(b)
            if op=='and':known=False if a is False or b is False else True if a is True and b is True else None
            elif op=='or':known=True if a is True or b is True else False if a is False and b is False else None
            else:known=(a!=b) if a is not None and b is not None else None
            values.append(known if known is not None else Expr.symbol('i1:'+op+':'+dst+':lane='+str(lane)))
        return values

    def record_execution_scope(self,line):
        if not self.collect_execution:return
        location=self.debug_location(line)
        if not location:return
        if self.current_mask is not self.last_scope_mask:
            possible=sum(1<<lane for lane,value in enumerate(self.current_mask) if value is not False)
            certain=sum(1<<lane for lane,value in enumerate(self.current_mask) if value is True)
            self.last_scope_mask=self.current_mask;self.last_scope_bits=possible,certain
        possible,certain=self.last_scope_bits
        old=self.execution_scopes.get(location,(0,0))
        self.execution_scopes[location]=old[0]|possible,old[1]|certain

    def execution_geometry(self):
        rows=[];wave_mask=(1<<64)-1
        for location,(possible,certain) in self.execution_scopes.items():
            waves=[]
            for start in range(0,self.n,64):
                p=(possible>>start)&wave_mask;c=(certain>>start)&wave_mask
                waves.append({'active_lanes':p.bit_count(),'unknown_control_lanes':(p&~c).bit_count(),'known_active_lanes':c.bit_count()})
            rows.append({'kind':'execution_scope','width':0,'llvm_debug_location':list(location),'waves':waves,
                         'issued_waves':sum(w['active_lanes']>0 for w in waves),'unknown_control':bool(possible&~certain),
                         'source':'Actual LLVM CFG predicates at compiler debug location, conservative union of source operations; no tensor data or operator-label prior.',
                         'may_include_different_source_operations':True})
        return rows

    def root(self,token):
        syms=re.findall(SSA,token);seen=set();roots=set()
        def walk(s):
            if s in seen:return
            seen.add(s)
            if s in self.roots:roots.update(self.roots[s]);return
            for x in self.definitions.get(s,[]):walk(x)
        for s in syms:walk(s)
        return sorted(roots)[0] if roots else 'unknown:'+str(syms[:1])

    def debug_location(self,text):
        match=re.search(r'!dbg\s+!(\d+)',text)
        if not match:return ()
        identifier=match[1]
        if identifier in self.debug_cache:return self.debug_cache[identifier]
        raw=self.debug_metadata.get(identifier,'')
        line=re.search(r'\bline:\s*(\d+)',raw);column=re.search(r'\bcolumn:\s*(\d+)',raw);scope=re.search(r'\bscope:\s*!(\d+)',raw)
        if not ('!DILocation' in raw and line and int(line[1])>0 and scope):return ()
        def scope_file(key,seen):
            if key in seen:return None
            seen.add(key);value=self.debug_metadata.get(key,'')
            if '!DIFile' in value:
                filename=re.search(r'\bfilename:\s*"([^"]+)"',value);directory=re.search(r'\bdirectory:\s*"([^"]*)"',value)
                if filename:
                    import posixpath
                    return posixpath.normpath(posixpath.join(directory[1] if directory else '',filename[1]))
            file=re.search(r'\bfile:\s*!(\d+)',value)
            if file:
                found=scope_file(file[1],seen)
                if found:return found
            parent=re.search(r'\bscope:\s*!(\d+)',value)
            return scope_file(parent[1],seen) if parent else None
        filename=scope_file(scope[1],set());result=(filename,int(line[1]),int(column[1]) if column else 0) if filename else ()
        self.debug_cache[identifier]=result;return result

    def active(self):return [False if x is False else True for x in self.current_mask]
    def record_access(self,kind,width,base,offsets,value,source):
        # Remove pointer base symbol; retain runtime index symbols/group equality.
        cleaned=[]
        for x in offsets:
            if x is None:cleaned.append(None);continue
            e=expression(x);cleaned.append(Expr(e.const,tuple((k,v) for k,v in e.terms if not k.startswith('ptr:'))))
        a=Access(kind,width,base,cleaned,self.active(),self.current_block,value,source,
                 unknown_control=any(x is None for x in self.current_mask),
                 known_active=[x is True for x in self.current_mask] if any(x is None for x in self.current_mask) else [],
                 source_location=self.debug_location(source));self.accesses.append(a);return a

    def pointer_operand(self,text):
        text=text.strip()
        if re.fullmatch(SSA,text):return self.root(text),self.value(text)
        global_match=re.fullmatch(r'@([-\w.$]+)',text)
        if global_match:return '@'+global_match[1],self.broadcast(Expr.symbol('ptr:global:'+global_match[1]))
        gep=re.match(r'getelementptr(?:\s+inbounds)?\s*\(\s*([^,]+),\s*ptr(?:\s+addrspace\(\d+\))?\s+('+SSA+r'|@[-\w.$]+)(.*)\)$',text)
        if gep:
            typ,base,tail=gep.groups();indices=re.findall(r'i\d+\s+('+SSA+r'|-?\d+)',tail)
            if len(indices)!=1:return 'unknown-constant-gep',self.broadcast(Expr.symbol('unsupported-constant-gep:'+text))
            root,values=self.pointer_operand(base)
            offsets=[expression(v).times(size_of(typ)) for v in self.value(indices[0])]
            return root,self.binary('add',values,offsets)
        return self.root(text),self.value(text)

    def atomic_call(self,text,dst):
        head=re.match(r'atomicrmw(?:\s+volatile)?\s+(\w+)\s+ptr(?:\s+addrspace\((\d+)\))?\s+(.+)$',text)
        if not head:return False
        operation,space,tail=head.groups();parts=[];current='';depth=0
        for char in tail:
            if char in '(<[':depth+=1
            elif char in ')>]':depth-=1
            if char==',' and depth==0:parts.append(current.strip());current=''
            else:current+=char
        parts.append(current.strip())
        if len(parts)<2:return False
        ptr=parts[0];value=re.match(r'(i\d+|float|double)\s+('+SSA+r'|-?\d+)\b',parts[1])
        if value is None:return False
        typ,operand=value.groups()
        kind='lds_atomic' if space=='3' else 'atomic'
        base,offsets=self.pointer_operand(ptr)
        access=self.record_access(kind,size_of(typ),base,offsets,dst,text)
        access.issued=list(access.active);access.atomic_operation=operation
        access.returns_value=bool(dst and len(re.findall(re.escape(dst)+r'(?![-\w.$])',self.text))>1)
        # RMW returns the old value. Same-address lanes can observe different
        # values under serialization, so do not hash-cons their returns as a
        # pure lane-wise operation or reuse a cached pre-RMW constant.
        if dst:self.values[dst]=[Expr.symbol('atomic-old:'+dst+':lane='+str(i)) for i in range(self.n)]
        self.unknown_control_load(dst)
        if space=='3':
            active=[expression(off) for off,en in zip(access.offsets,access.active) if en and off is not None]
            if any(e.terms for e in active):
                self.memory={key:value for key,value in self.memory.items() if key[0]!=access.base}
            for e in active:self.memory[(access.base,e.key())]=Expr.symbol('atomic-content:'+str(dst)+':'+access.base+':'+e.key())
        return True

    def buffer_call(self,text,dst):
        parsed=buffer_arguments(text)
        if parsed is None:return False
        form,operation,typ,args,desc_i,offset_i=parsed
        if self.memory_kinds is not None and 'vmem_'+operation not in self.memory_kinds and (operation=='store' or not self.needs_data(dst) and not (self.static_memory and self.needs_control(dst))):
            if operation=='load':self.unknown_control_load(dst)
            return True
        desc=args[desc_i];offsets=self.value(args[offset_i]);width=size_of(typ)
        desc_symbols=re.findall(SSA,desc)
        bound=self.buffer_descriptors.get(desc_symbols[-1],{}).get('bound') if desc_symbols else None
        scalar=self.value(args[offset_i+1]) if len(args)>offset_i+1 else self.broadcast(Expr(0))
        conditional=[False]*self.n
        symbols=re.findall(SSA,args[offset_i]);selected=self.buffer_selects.get(symbols[-1]) if symbols else None
        # BufferOpsEmitter lowers a mask to select(valid_offset, OOB). When
        # the predicate is unknown, only the valid arm can issue a request:
        # retain its affine lane map, not an independent address per lane.
        # Do not apply this proof to ordinary selects, unbounded descriptors,
        # structured buffers or an additional nonzero/unknown scalar offset.
        if selected and form=='raw' and bound is not None and all(expression(x).known()==0 for x in scalar):
            left,right,predicates=selected;offsets=list(offsets)
            for lane,(x,y,pred) in enumerate(zip(left,right,predicates)):
                if pred is not None:continue
                xoob=outside_buffer(x,width,bound)
                yoob=outside_buffer(y,width,bound)
                if xoob or yoob:
                    offsets[lane]=y if xoob and not yoob else x
                    conditional[lane]=not (xoob and yoob)
        offsets=self.binary('add',offsets,scalar)
        a=self.record_access('vmem_'+operation,width,self.root(desc),offsets,dst,text)
        a.buffer_resource = True
        descriptor = self.buffer_descriptors.get(desc_symbols[-1], {}) if desc_symbols else {}
        if form == 'raw' and descriptor.get('linear_raw') and all(expression(x).known() == 0 for x in scalar):
            from .buffer_ranges import definitions, raw_window
            a.raw_byte_window = raw_window(args[offset_i], bound, width, definitions(self.text)) or ()
        a.issued=list(a.active)
        if bound is not None:
            # AMD raw-buffer offsets are unsigned32. The lowered masked load
            # selects 0x80000000 against a descriptor range of 0x7ffffffe.
            # That lane produces no memory transaction, although the opcode
            # still issues if EXEC is nonempty.
            a.active=[en and not outside_buffer(off,a.width,bound) for off,en in zip(a.offsets,a.active)]
        if any(conditional):
            a.known_active=[enabled and not unknown for enabled,unknown in zip(a.known_active or a.active,conditional)]
            a.unknown_control=True
        if operation=='load':
            if self.needs_data(dst):self.values[dst]=self.compact_values([
                Expr.symbol('conditional-buffer-load:'+str(dst)+':lane='+str(lane)) if conditional[lane] else
                Expr.symbol('load:'+a.base+':'+expression(x).key()) if en else Expr(0)
                for lane,(x,en) in enumerate(zip(a.offsets,a.active))])
            self.unknown_control_load(dst)
            self.initialized_load(a,dst,conditional)
        return True

    def run(self):
        for line in self.execution_lines():
            label=re.match(r'^([-\w.$]+):',line)
            if label:
                self.current_block=label.group(1)
                if self.current_block==self.entry_block:self.current_mask=[True]*self.n
                else:
                    known=self.incoming.get(self.current_block,[None]*self.n)
                    later=self.predecessors.get(self.current_block,set())-self.visited_blocks
                    # Text order is not CFG order. A later predecessor can
                    # make this block live; unresolved cycles also stay live.
                    self.current_mask=[True if value is True else None for value in known] if later else list(known)
                self.visited_blocks.add(self.current_block)
                continue
            self.record_execution_scope(line)
            if line.startswith('br i1'):
                m=re.match(r'br i1 ('+SSA+r'|true|false), label %([-\w.$]+), label %([-\w.$]+)',line)
                if m:
                    cond,t,f=m.groups();vals=[predicate(v) for v in self.control_value(cond)]
                    for dest,taken in ((t,True),(f,False)):
                        mask=[False if enabled is False or isinstance(v,bool) and v!=taken else enabled if isinstance(v,bool) else None for enabled,v in zip(self.current_mask,vals)]
                        self.edge_masks[self.current_block,dest]=mask
                        prev=self.incoming.get(dest,[False]*self.n)
                        self.incoming[dest]=[True if a is True or b is True else None if a is None or b is None else False for a,b in zip(prev,mask)]
                continue
            if line.startswith('br label'):
                m=re.match(r'br label %([-\w.$]+)',line)
                if m:
                    dest=m.group(1);self.edge_masks[self.current_block,dest]=list(self.current_mask)
                    old=self.incoming.get(dest,[False]*self.n)
                    self.incoming[dest]=[True if a is True or b is True else None if a is None or b is None else False for a,b in zip(old,self.current_mask)]
                continue
            m=re.match(r'('+SSA+r')\s*=\s*(.+)',line)
            if not m:
                if self.atomic_call(line,None):continue
                if self.buffer_call(line,None):continue
                st=re.match(r'store\s+(.+?)\s+('+SSA+r'|-?\d+),\s+ptr(?:\s+addrspace\((\d+)\))?\s+(.+?)(?=,\s*(?:align|!|syncscope)|$)',line)
                if st:
                    if self.memory_kinds is not None and st[3]!='3' and 'vmem_store' not in self.memory_kinds:continue
                    typ,val,space,ptr=st.groups();base,offs=self.pointer_operand(ptr);a=self.record_access('lds_store' if space=='3' else 'vmem_store',size_of(typ),base,offs,val,line)
                    if space=='3' and self.track_shared_data:
                        for addr,v,en in zip(a.offsets,self.value(val),a.active):
                            if en:
                                key=(base,expression(addr).key())
                                self.memory[key]=Expr.symbol('conditional-store:'+self.current_block+':'+str(val)+':'+key[1]) if a.unknown_control else v
                continue
            dst,rhs=m.groups();self.definitions[dst]=re.findall(SSA,rhs)
            memory_effect = (rhs.startswith(('load ', 'atomicrmw ', 'cmpxchg '))
                             or '@llvm.amdgcn.' in rhs and 'buffer.' in rhs)
            if self.relevant_values is not None and dst not in self.relevant_values and not memory_effect:
                continue
            if self.needs_control(dst) and any(dep in self.control_values for dep in self.definitions[dst]):self.control_values[dst]=[Expr.symbol('dynamic-control:'+dst+':lane='+str(i)) for i in range(self.n)]
            if self.atomic_call(rhs,dst):continue
            if '@llvm.amdgcn.workitem.id.x' in rhs:self.values[dst]=[Expr(i) for i in range(self.n)];continue
            gid=re.search(r'@llvm.amdgcn.workgroup.id.([xyz])',rhs)
            if gid:
                axis='xyz'.index(gid.group(1));point=self.pid[axis]
                value=Expr(point) if type(point) is int else Expr.symbol('program_id:'+str(axis))
                self.values[dst]=self.broadcast(value);continue
            if '@llvm.amdgcn.wavefrontsize' in rhs:self.values[dst]=self.broadcast(Expr(64));continue
            if '@llvm.amdgcn.make.buffer.rsrc' in rhs:
                match=re.search(r'@llvm\.amdgcn\.make\.buffer\.rsrc[^\(]*\((.*)\)',rhs)
                if match:
                    args=match.group(1).split(',')
                    bound_values=self.value(args[2]) if len(args)>2 else []
                    known=bound_values[0].known() if bound_values and isinstance(bound_values[0],Expr) else None
                    linear_raw = (len(args) == 4 and args[1].strip() == 'i16 0'
                                  and args[3].strip() == 'i32 159744')
                    self.buffer_descriptors[dst]={'bound':known,'pointer':self.root(args[0]),'linear_raw':linear_raw}
                    self.values[dst]=self.value(args[0]);self.roots[dst]={self.root(args[0])}
                    continue
            boolean=re.match(r'(and|or|xor)\s+i1\s+(.+?),\s*(.+?)(?:,\s*!.*)?$',rhs)
            if boolean:
                if self.needs_data(dst):self.values[dst]=self.boolean(boolean[1],self.value(boolean[2]),self.value(boolean[3]),dst)
                if self.needs_control(dst):self.control_values[dst]=self.boolean(boolean[1],self.control_value(boolean[2]),self.control_value(boolean[3]),dst)
                continue
            ar=re.match(r'(add|sub|mul|and|or|xor|shl|lshr|ashr|udiv|sdiv|urem|srem)(?:\s+\w+)*\s+i\d+\s+(.+?),\s*(.+?)(?:,\s*!.*)?$',rhs)
            if ar:
                if self.needs_data(dst):self.values[dst]=self.binary(ar.group(1),self.value(ar.group(2)),self.value(ar.group(3)))
                if self.needs_control(dst):self.control_values[dst]=self.binary(ar.group(1),self.control_value(ar.group(2)),self.control_value(ar.group(3)))
                continue
            cm=re.match(r'icmp\s+(\w+)\s+i(\d+)\s+(.+?),\s*(.+?)(?:,\s*!.*)?$',rhs)
            if cm:
                if self.needs_data(dst):self.values[dst]=self.compare(cm[1],self.value(cm[3]),self.value(cm[4]),int(cm[2]))
                if self.needs_control(dst):self.control_values[dst]=self.compare(cm[1],self.control_value(cm[3]),self.control_value(cm[4]),int(cm[2]))
                continue
            frozen=re.match(r'freeze\s+i\d+\s+('+SSA+r'|-?\d+|true|false)(?=,|\s|$)',rhs)
            if frozen:
                data=self.value(frozen[1]);control=self.control_value(frozen[1])
                def defined(values):
                    return all(value is not None and expression(value).known() is not None for value in values)
                # LLVM freeze is identity on a defined value. In particular,
                # freezing a bound size must not turn a constant divisor into
                # an opaque per-lane address operation. Undef/poison and
                # unavailable values retain the existing conservative path.
                data_known=self.needs_data(dst) and defined(data)
                control_known=self.needs_control(dst) and defined(control)
                if data_known or control_known:
                    if self.needs_data(dst):
                        if data_known:self.values[dst]=data
                        else:
                            def opaque(index):
                                value=data[index]
                                operand=expression(value) if value is not None else 'unknown:'+frozen[1]+':lane='+str(index)
                                return _opaque_expression('freeze',(operand,))
                            self.values[dst]=self.broadcast(opaque(0)) if isinstance(data,_UniformValues) and data.scalar is not None else [opaque(index) for index in range(self.n)]
                    if control_known:self.control_values[dst]=control
                    # An unknown payload-control value was already installed
                    # above; do not weaken it merely because data-only address
                    # propagation can prove a value (e.g. an LDS initializer).
                    continue
            cv=re.match(r'(?:zext|sext|trunc|ptrtoint|inttoptr|addrspacecast|bitcast)\s+.+?\s+('+SSA+r')\s+to\s+',rhs)
            if cv:
                if self.needs_data(dst):self.values[dst]=self.value(cv.group(1))
                self.roots[dst]={self.root(cv.group(1))}
                if self.needs_control(dst):self.control_values[dst]=self.control_value(cv.group(1))
                continue
            phi=re.match(r'phi\s+i\d+\s+\[',rhs)
            if phi:
                if self.needs_data(dst):self.values[dst]=self.phi_value(dst,rhs)
                if self.needs_control(dst):self.control_values[dst]=self.phi_value(dst,rhs,control=True)
                continue
            sel=re.match(r'select\s+i1\s+('+SSA+r'),\s+.+?\s+('+SSA+r'|-?\d+),\s+.+?\s+('+SSA+r'|-?\d+)',rhs)
            if sel:
                c,a,b=sel.groups()
                predicates=[predicate(v) for v in self.control_value(c)]
                left,right=self.value(a),self.value(b)
                if self.needs_data(dst):
                    self.values[dst]=[x if v is True or x==y else y if v is False else Expr.symbol('select:'+dst+':'+str(i)) for i,(v,x,y) in enumerate(zip(predicates,left,right))]
                    if re.match(r'select\s+i1\s+'+SSA+r',\s+i32\s+',rhs) and (re.fullmatch(r'-?\d+',a) or re.fullmatch(r'-?\d+',b)):
                        self.buffer_selects[dst]=(left,right,predicates)
                if self.needs_control(dst):self.control_values[dst]=[x if v is True or x==y else y if v is False else Expr.symbol('control-select:'+dst+':'+str(i)) for i,(v,x,y) in enumerate(zip(predicates,self.control_value(a),self.control_value(b)))]
                continue
            gep=re.match(r'getelementptr(?:\s+inbounds)?\s+([^,]+),\s+ptr(?:\s+addrspace\(\d+\))?\s+('+SSA+r')(.*)',rhs)
            if gep:
                typ,ptr,tail=gep.groups();indices=re.findall(r'i\d+\s+('+SSA+r'|-?\d+)',tail);v=self.value(ptr)
                if indices:v=self.binary('add',v,self.map_values(self.value(indices[-1]),lambda x:expression(x).times(size_of(typ))))
                self.values[dst]=v;self.roots[dst]={self.root(ptr)};continue
            ld=re.match(r'load\s+(.+?),\s+ptr(?:\s+addrspace\((\d+)\))?\s+(.+?)(?=,\s*(?:align|!|syncscope)|$)',rhs)
            if ld:
                typ,space,ptr=ld.groups();kind='lds_load' if space=='3' else 'vmem_load'
                if self.memory_kinds is not None and kind not in self.memory_kinds and not self.needs_data(dst) and not (self.static_memory and self.needs_control(dst)):
                    self.unknown_control_load(dst);continue
                base,offsets=self.pointer_operand(ptr);a=self.record_access(kind,size_of(typ),base,offsets,dst,line)
                if self.needs_data(dst):
                    self.values[dst]=[self.memory.get((a.base,expression(x).key()),Expr.symbol('load:'+a.base+':'+expression(x).key())) if space=='3' else Expr.symbol('load:'+a.base+':'+expression(x).key()) for x in a.offsets]
                    self.values[dst]=self.compact_values(self.values[dst])
                self.unknown_control_load(dst);self.initialized_load(a,dst);continue
            if self.buffer_call(rhs,dst):continue
            # Intrinsics without a modeled integer result preserve symbolic data,
            # rather than inventing sampled input values.
            if not self.needs_data(dst):continue
            dependencies=[self.value(s) for s in self.definitions[dst]]
            # Equal operand tuples imply equal outputs for ordinary pure
            # lane-wise operations, but nonuniform inputs stay nonuniform.
            def opaque(i):
                return (_opaque_expression(rhs.split(' ',1)[0], tuple(expression(v[i]) if v[i] is not None else 'unknown:'+self.definitions[dst][j]+':lane='+str(i) for j,v in enumerate(dependencies)))
                        if dependencies else Expr.symbol('opaque:'+dst+':lane='+str(i)))
            uniform=bool(dependencies) and all(isinstance(v,_UniformValues) and v and v.scalar is not None for v in dependencies)
            self.values[dst]=self.broadcast(opaque(0)) if uniform else [opaque(i) for i in range(self.n)]
        return self.accesses


def analyze_memory(llir,num_waves,sizes=None,program_ids=None,include_execution=False,use_value_slice=True,retain_values=False,memory_kinds=None,static_memory=None,grid_shape=()):
    a=LaneAnalyzer(llir,num_waves,sizes,program_ids,collect_execution=include_execution,slice_values=use_value_slice,retain_values=retain_values,memory_kinds=memory_kinds,static_memory=static_memory,grid_shape=grid_shape);rows=a.run()
    return [x.geometry() for x in rows if memory_kinds is None or x.kind in memory_kinds]+(a.execution_geometry() if include_execution else [])
