"""Read-only integer initializer facts, never sampled tensor contents.

The caller must bind a source-attested initializer to the actual ABI. Loads
remain memory operations; this module only recovers their known values for
address/control analysis. Mutable or unmatched storage must not be bound.
"""
from dataclasses import dataclass
import hashlib
import json
import math
import re


def integer_dtype(dtype):
    text=str(dtype).removeprefix('torch.')
    text=text.replace('uint','u').replace('int','i')
    return text if re.fullmatch(r'[iu](?:8|16|32|64)',text) else None


def interval(value,bounds):
    literal=value.known() if hasattr(value,'known') else value
    if type(literal) is int:return literal,literal
    if not hasattr(value,'terms'):return None
    lo=hi=value.const
    for name,coefficient in value.terms:
        if name not in bounds:return None
        a,b=(coefficient*end for end in bounds[name]);lo+=min(a,b);hi+=max(a,b)
    return lo,hi


@dataclass(frozen=True)
class Initializer:
    shape: tuple
    dtype: str
    start: object
    step: object
    values: tuple = ()

    @classmethod
    def parse(cls,record):
        proof=record.get('source_proof',{})
        if (proof.get('kind')!='source_initializer.v1' or proof.get('tensor_payload_read') is not False
                or not re.fullmatch(r'[0-9a-f]{64}',str(proof.get('source_sha256','')))
                or not isinstance(proof.get('source_node'),str) or not proof['source_node']):
            raise ValueError('A constant buffer needs an explicit source-only initializer proof')
        shape=tuple(record.get('shape',()))
        if any(type(n) is not int or n<0 for n in shape):raise ValueError('Invalid initializer shape')
        dtype=integer_dtype(record.get('dtype'))
        if dtype is None:raise ValueError('Only integer source initializers are supported')
        init=record.get('initializer',{});count=math.prod(shape);values=()
        if init.get('kind')=='fill':start,step=init.get('value'),0
        elif init.get('kind')=='affine':start,step=init.get('start'),init.get('step')
        elif init.get('kind')=='literal':
            values=tuple(init.get('values',()))
            if len(values)!=count or len(values)>4096 or any(type(v) is not int for v in values):
                raise ValueError('Literal initializer is incomplete or exceeds the finite fact budget')
            start=values[0] if values else 0;step=values[1]-start if len(values)>1 else 0
            if any(value!=start+index*step for index,value in enumerate(values)):start=step=None
        else:raise ValueError('Unsupported source initializer expression')
        if init.get('kind')!='literal' and (type(start) is not int or type(step) is not int):
            raise ValueError('Initializer coefficients must be exact integers')
        bits=int(dtype[1:]);lo=-(1<<(bits-1)) if dtype[0]=='i' else 0;hi=(1<<(bits-(dtype[0]=='i')))-1
        endpoints=values if start is None else (start,start+step*max(0,count-1))
        if any(not lo<=v<=hi for v in endpoints):raise ValueError('Initializer integer overflow is not a value proof')
        return cls(shape,dtype,start,step,values)

    def read(self,index,bounds):
        extent=interval(index,bounds)
        if extent is None or any(type(n) is not int for n in extent) or not 0<=extent[0]<=extent[1]<math.prod(self.shape):return None
        if self.start is not None:
            if not self.step or extent[0] == extent[1]:return self.start + extent[0]*self.step
            return index.times(self.step).plus(self.start) if hasattr(index,'terms') else self.start+index*self.step
        lo,hi=extent
        if lo==hi:return self.values[lo]
        possible=self.values[lo:hi+1]
        return possible[0] if possible and all(v==possible[0] for v in possible) else None


class StaticMemory:
    def __init__(self,records):
        self.records={name.lstrip('%'):Initializer.parse(record) for name,record in records.items()}
        if len(self.records)!=len(records):raise ValueError('Ambiguous constant buffer names')
        self.identity=hashlib.sha256(json.dumps(records,sort_keys=True,separators=(',',':')).encode()).hexdigest()

    def read(self,base,index,element_bytes,bounds):
        fact=self.records.get(base.lstrip('%'))
        if fact is None or int(fact.dtype[1:])//8!=element_bytes:return None
        return fact.read(index,bounds)

    def read_bytes(self,base,offset,width,bounds):
        fact=self.records.get(base.lstrip('%'))
        if fact is None or int(fact.dtype[1:])//8!=width:return None
        if hasattr(offset,'terms'):
            if offset.const%width or any(coefficient%width for _,coefficient in offset.terms):return None
            index=type(offset)(offset.const//width,tuple((name,coefficient//width) for name,coefficient in offset.terms))
        elif type(offset) is int and offset%width==0:index=offset//width
        else:return None
        return fact.read(index,bounds)


def bind(instance):
    records=instance.get('constant_arguments',{})
    return StaticMemory(records) if records else None


def pointer_roots(program,value):
    """May-origin ABI pointers, including carried pointer backedges."""
    cache=getattr(program,'static_pointer_roots',None)
    if cache is None:
        cache={};program.static_pointer_roots=cache
    carried=getattr(program,'static_pointer_carries',None)
    if carried is None:
        carried={};program.static_pointer_carries=carried
        for loop in program.operations:
            if loop.opcode not in ('scf.for','scf.while') or not loop.regions:continue
            terminal=next((op for op in reversed(loop.regions[-1].operations) if op.opcode=='scf.yield'),None)
            for index,argument in enumerate(loop.loop_arguments):
                sources=[argument.initial]
                if terminal and index<len(terminal.operands):sources.append(terminal.operands[index])
                carried[argument.uid]=sources
                if loop.opcode=='scf.while':
                    for region in loop.regions:
                        for alias in region.arguments:
                            if alias.initial is not None and argument.initial is not None and alias.initial.uid==argument.initial.uid:
                                carried.setdefault(alias.uid,[]).extend(sources)
    entries={argument.uid:argument.name.lstrip('%') for argument in program.arguments}
    active=set()
    def visit(v):
        if v is None:return frozenset(('*',))
        if v.uid in cache:return cache[v.uid]
        if v.uid in active:return frozenset()
        if v.uid in entries:return frozenset((entries[v.uid],))
        active.add(v.uid)
        op=v.producer
        if v.uid in carried:sources=carried[v.uid]
        elif op is None:sources=[v.initial] if v.initial is not None else [None]
        elif op.opcode in ('ttg.local_alloc','tle.local_pointers'):sources=[]
        elif op.opcode in ('tt.load','hcug.buffer_load','tt.int_to_ptr','arith.inttoptr'):sources=[None]
        elif op.opcode in ('scf.for','scf.while'):
            sources=carried.get(op.loop_arguments[v.result_index].uid,[None]) if v.result_index<len(op.loop_arguments) else [None]
        elif op.opcode=='scf.if':
            sources=[term.operands[v.result_index] for region in op.regions for term in region.operations
                     if term.opcode=='scf.yield' and v.result_index<len(term.operands)]
        else:
            sources=[arg for arg in op.operands if arg.typ.pointer]
            if not sources:sources=[None]
        roots=frozenset().union(*(visit(source) for source in sources))
        active.remove(v.uid)
        # A recursive partial visit must not cache an empty under-approximation.
        if roots and not active:cache[v.uid]=roots
        return roots
    return visit(value) or frozenset(('*',))


def written_bases(program):
    result=set()
    pure_pointer_ops={'tt.load','hcug.buffer_load','tt.descriptor_load','tt.addptr','tt.splat','tt.broadcast',
        'tt.expand_dims','tt.reshape','tt.trans','tt.join','tt.split','tt.bitcast','tt.ptr_to_int','ttg.convert_layout',
        'scf.for','scf.while','scf.if','scf.yield','scf.condition','cf.br','cf.cond_br','tt.return',
        'builtin.unrealized_conversion_cast','arith.select'}
    for operation in program.operations:
        code=operation.opcode
        if code in ('tt.store','tt.atomic_rmw','tt.atomic_cas'):pointer=operation.operands[0]
        elif code=='hcug.buffer_store':pointer=operation.operands[1]
        elif code.startswith('hcug.buffer_atomic'):pointer=operation.operands[0]
        elif code in ('tt.call','func.call','tt.elementwise_inline_asm','llvm.inline_asm'):
            result.add('*');continue
        else:
            if code not in pure_pointer_ops and any(value.typ.pointer for value in operation.operands):result.add('*')
            continue
        if re.search(r',\s*3\s*>',pointer.typ.element):continue
        result.update(pointer_roots(program,pointer))
    return result


def launch_bounds(evaluator):
    bounds={f'program_id:{axis}':(0,n-1) for axis,n in enumerate(evaluator.grid)}
    bounds.update(getattr(evaluator,'symbol_bounds',{}))
    return bounds


def read_load(evaluator,value,coordinate,evaluate):
    memory=getattr(evaluator,'static_memory',None);op=value.producer
    if memory is None or op is None or op.opcode not in ('tt.load','hcug.buffer_load') or not value.typ.element.startswith('i'):return None
    if not set(memory.records).intersection(pointer_roots(evaluator.program,op.operands[0])):return None
    from .ttgir.ttgir_ir import Pointer,known
    pointer=evaluate(op.operands[0],coordinate)
    if not isinstance(pointer,Pointer) or pointer.address_space!=1:return None
    mask_index=2 if op.opcode=='hcug.buffer_load' else 1
    index=pointer.offset
    if op.opcode=='hcug.buffer_load':index=index.plus(evaluate(op.operands[1],coordinate))
    result=memory.read(pointer.base,index,value.typ.bytes,launch_bounds(evaluator))
    if result is None:return None
    if len(op.operands)>mask_index and op.operands[mask_index].typ.element=='i1':
        enabled=known(evaluate(op.operands[mask_index],coordinate))
        other=evaluate(op.operands[mask_index+1],coordinate) if len(op.operands)>mask_index+1 else 0
        if enabled==0:return other
        equal=other==result or known(other) is not None and known(other)==known(result)
        if enabled is None and not equal:return None
    return result


def uniform_trip_count(evaluator,operation):
    """Prove the same trip count for the entire declared launch domain."""
    if operation.opcode != 'scf.for' or len(operation.bounds) != 3 or operation.attrs.get('unsignedCmp'):
        return None, {}
    from .ttgir.scalar_literals import ceil_div, integer_bounds
    from .ttgir.abstract_addresses import evaluate
    from .ttgir.geometry import expression
    from .ttgir.ttgir_ir import known
    start,end,step=(evaluate(evaluator,value) for value in operation.bounds)
    stride=known(step)
    if type(stride) is not int or stride<=0:return None,{}
    delta=expression(end).plus(expression(start).times(-1))
    extent=interval(delta,launch_bounds(evaluator))
    if extent is None:return None,{}
    counts = [max(0, ceil_div(bound, stride)) for bound in extent]
    if counts[0]!=counts[1]:return None,{}
    # Bound predicates must be meaningful without integer wraparound.
    for value,number in zip(operation.bounds[:2],(start,end)):
        limits=interval(number,launch_bounds(evaluator))
        low, high = integer_bounds(value.typ.bits)
        if limits is None or limits[0] < low or limits[1] > high:
            return None, {}
        if value is operation.bounds[0] and limits[1] + counts[0] * stride > high:
            return None, {}
    return counts[0],{'bounds':[start,end,stride],'source':'affine difference and whole-launch interval; no sampled iteration count'}
