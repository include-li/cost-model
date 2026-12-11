"""Shape-bounded estimates ONLY for SSA work depending on runtime payloads.

An unsupported operation or an absent caller scalar is not runtime data. Such
gaps retain their strict behavior. No operator names, measured latencies, tensor
contents or winning layouts participate in these estimates.
"""
import math
from collections import defaultdict,deque
from .ttgir_ir import known


LOADS={'tt.load','hcug.buffer_load','ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw'}


def prepare_dependencies(program):
    """Compute the payload-dependence fixed point once, not once per lane."""
    if getattr(program,'runtime_dependencies_prepared',False):return
    reverse=defaultdict(set);loaded=set();values=list(program.values.values())
    for value in values:
        op=value.producer;dependencies=[]
        if value.initial is not None:dependencies.append(value.initial)
        if op:
            dependencies.extend(op.operands)
            dependencies.extend(v for child in op.regions for term in child.operations
                                if term.opcode in ('scf.yield','scf.condition') for v in term.operands)
            if op.opcode in LOADS:loaded.add(value.uid)
        for dependency in dependencies:reverse[dependency.uid].add(value.uid)
    for op in program.operations:
        if op.opcode in ('scf.for','scf.while') and op.regions:
            terminal=next((term for term in reversed(op.regions[-1].operations) if term.opcode=='scf.yield'),None)
            if terminal:
                carried=getattr(program,'runtime_carried_sources',None)
                if carried is None:carried={};program.runtime_carried_sources=carried
                for argument,yielded in zip(op.loop_arguments,terminal.operands):
                    reverse[yielded.uid].add(argument.uid);carried[argument.uid]=yielded
    queue=deque(loaded)
    while queue:
        uid=queue.popleft()
        for consumer in reverse[uid]:
            if consumer not in loaded:loaded.add(consumer);queue.append(consumer)
    for value in values:value.runtime_data_dependent=value.uid in loaded
    program.runtime_dependencies_prepared=True


def coordinate_axes(value,program,active=None):
    """Conservative logical-coordinate dependence, independent of payloads."""
    if hasattr(program,'operations') and not getattr(program,'runtime_dependencies_prepared',False):prepare_dependencies(program)
    cached=getattr(value,'runtime_coordinate_axes',None)
    if cached is not None:return cached
    active=set() if active is None else active
    rank=len(value.typ.shape)
    if value.uid in active:return frozenset(range(rank))
    active.add(value.uid)
    try:
        op=value.producer;answer=set(range(rank))
        if not rank:answer=set()
        elif op is None:
            sources=[v for v in (value.initial,getattr(program,'runtime_carried_sources',{}).get(value.uid)) if v is not None]
            # An initial tensor alone does not describe later loop/region
            # values. Missing backedge information cannot prove a broadcast.
            if sources and (value.initial is None or value.uid in getattr(program,'runtime_carried_sources',{})):
                answer=set().union(*(coordinate_axes(v,program,active) for v in sources))
        elif op.opcode=='arith.constant':answer=set(range(rank)) if '[' in op.attrs.get('literal','') else set()
        elif op.opcode=='tt.make_range':answer={0}
        elif op.opcode in ('tt.splat','tt.broadcast'):
            source=op.operands[0]
            answer={axis for axis in coordinate_axes(source,program,active) if axis<len(source.typ.shape) and source.typ.shape[axis]>1}
        elif op.opcode=='tt.expand_dims':
            axis=op.attrs.get('axis',0);answer={i+(i>=axis) for i in coordinate_axes(op.operands[0],program,active)}
        elif op.opcode=='tt.trans':
            order=op.attrs.get('order',list(reversed(range(rank))));axes=coordinate_axes(op.operands[0],program,active)
            answer={index for index,source in enumerate(order) if source in axes}
        elif op.opcode=='tt.reshape':
            answer=set(range(rank)) if coordinate_axes(op.operands[0],program,active) else set()
        elif op.opcode=='tt.join':
            answer=set().union(*(coordinate_axes(v,program,active) for v in op.operands));answer.add(rank-1)
        elif op.opcode=='tt.split':answer={i for i in coordinate_axes(op.operands[0],program,active) if i<rank}
        elif op.opcode.startswith(('arith.','math.')) or op.opcode in (
                'ttg.convert_layout','tt.bitcast','tt.fp_to_fp','tt.clampf','tt.addptr','tle.local_pointers','tt.load','hcug.buffer_load'):
            if op.operands:answer=set().union(*(coordinate_axes(v,program,active) for v in op.operands))
        result=frozenset(i for i in answer if i<rank);value.runtime_coordinate_axes=result
        return result
    finally:active.remove(value.uid)


def runtime_dependent(value, active=None, memo=None):
    if value is None:return False
    cached=getattr(value,'runtime_data_dependent',None)
    if cached is not None:return cached
    memo={} if memo is None else memo
    if value.uid in memo:return memo[value.uid]
    active=set() if active is None else active
    if value.uid in active:return False
    active.add(value.uid)
    op=value.producer
    result=bool(op and (op.opcode in LOADS or
        any(runtime_dependent(v,active,memo) for v in op.operands) or
        any(runtime_dependent(v,active,memo) for child in op.regions for term in child.operations
            if term.opcode in ('scf.yield','scf.condition') for v in term.operands)))
    if value.initial is not None:result |= runtime_dependent(value.initial,active,memo)
    active.remove(value.uid);memo[value.uid]=result
    return result


def domain_extent(evaluator):
    extents=[int(v) for v in evaluator.sizes.values()
             if type(v) is int and 0<v<1<<40]
    shapes=getattr(evaluator,'tensor_shapes',{})
    for value in shapes.values():
        shape=value.get('shape',[]) if isinstance(value,dict) else value
        extents.extend(int(n) for n in shape if type(n) is int and n>0)
    return max(extents,default=0)
