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
        if op.opcode=='scf.for' and op.regions:
            terminal=next((term for term in reversed(op.regions[0].operations) if term.opcode=='scf.yield'),None)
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


def bounds(evaluator,value,memo=None,active=None):
    """A conservative scale envelope, explicitly an estimate for loaded data."""
    memo={} if memo is None else memo;active=set() if active is None else active
    if value.uid in memo:return memo[value.uid]
    if value.uid in active:return None
    active.add(value.uid);out=None
    try:
        from .abstract_addresses import evaluate as structural_value
        actual=known(structural_value(evaluator,value)) if not value.typ.shape else None
        if type(actual) in (int,float) and math.isfinite(actual):out=(actual,actual)
        elif value.producer is None:
            if value.initial is not None:out=bounds(evaluator,value.initial,memo,active)
        else:
            op=value.producer;code=op.opcode;args=op.operands
            if code in LOADS:
                extent=domain_extent(evaluator)
                if extent:out=(0,extent)
            elif code=='tt.make_range':out=(op.attrs.get('start',0),op.attrs.get('end',1)-1)
            elif code=='scf.if':
                condition=known(structural_value(evaluator,args[0])) if args else None
                children=op.regions if condition is None else op.regions[0:1] if condition else op.regions[1:2]
                options=[bounds(evaluator,v,memo,active) for child in children for term in child.operations
                         if term.opcode=='scf.yield' for v in term.operands[value.result_index:value.result_index+1]]
                if options and all(x is not None for x in options):out=(min(x[0] for x in options),max(x[1] for x in options))
            elif code in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout',
                          'arith.extsi','arith.extui','arith.trunci','arith.index_cast') and args:
                out=bounds(evaluator,args[0],memo,active)
            elif len(args)>=2:
                a=bounds(evaluator,args[0],memo,active);b=bounds(evaluator,args[1],memo,active)
                if a is not None and b is not None:
                    if code=='arith.addi':out=(a[0]+b[0],a[1]+b[1])
                    elif code=='arith.subi':
                        if args[0].uid==args[1].uid:out=(0,0)
                        else:
                            out=(a[0]-b[1],a[1]-b[0])
                            # x-floor(x/d)*d is a remainder, not two independent
                            # intervals. This bounds tail tiles by d, not x.
                            mul=args[1].producer
                            if mul and mul.opcode=='arith.muli':
                                for numerator,divisor in (mul.operands,mul.operands[::-1]):
                                    div=numerator.producer;d=known(structural_value(evaluator,divisor))
                                    if div and div.opcode in ('arith.divsi','arith.divui') and len(div.operands)==2 and div.operands[0].uid==args[0].uid and known(structural_value(evaluator,div.operands[1]))==d and type(d) is int and d>0:
                                        # Signed truncation also bounds the
                                        # residual when an empty row minus
                                        # alignment padding can be negative.
                                        # Clipping a for-loop trip to >=0 is
                                        # done by estimate_loop, not here.
                                        out=(-(d-1) if div.opcode=='arith.divsi' and a[0]<0 else 0,d-1);break
                    elif code=='arith.muli':
                        products=[x*y for x in a for y in b];out=(min(products),max(products))
                    elif code in ('arith.divsi','arith.divui','arith.ceildivsi','arith.ceildivui') and b[0]==b[1] and b[0]>0:
                        f=math.ceil if 'ceil' in code else math.trunc
                        out=(f(a[0]/b[0]),f(a[1]/b[0]))
                    elif code in ('arith.remsi','arith.remui') and b[0]==b[1] and b[0]>0:out=(0,b[0]-1)
                    elif code in ('arith.minsi','arith.minui'):out=(min(a[0],b[0]),min(a[1],b[1]))
                    elif code in ('arith.maxsi','arith.maxui'):out=(max(a[0],b[0]),max(a[1],b[1]))
                    elif code.startswith('arith.cmp'):out=(0,1)
            if out is None and code=='arith.select' and len(args)==3:
                a=bounds(evaluator,args[1],memo,active);b=bounds(evaluator,args[2],memo,active)
                if a and b:out=(min(a[0],b[0]),max(a[1],b[1]))
        memo[value.uid]=out
        return out
    finally:active.remove(value.uid)


def estimate_loop(evaluator,loop):
    policy=getattr(evaluator,'analysis_policy',{})
    permission=getattr(evaluator.program,'iteration_permissions',{}).get(loop.uid,{})
    if (not policy.get('allow_unknown_iteration_fallback') or not permission.get('both_layers_unknown')
            or permission.get('ttgir_iteration_count_known') is not False
            or permission.get('isa_iteration_count_known') is not False
            or loop.opcode!='scf.for' or len(loop.bounds)!=3):return None
    if not any(runtime_dependent(v) for v in loop.bounds):return None
    values=[bounds(evaluator,v) for v in loop.bounds]
    if any(v is None for v in values):return None
    start,end,step=values
    if start[0]!=start[1] or step[0]!=step[1] or step[0]<=0:return None
    lo=max(start[0],end[0]);hi=max(lo,end[1])
    # Uniform nonnegative scale prior. The range comes from caller dimensions,
    # scalar arithmetic and explicit min/max caps; it is not a fitted latency.
    upper=int(round((lo+hi)/2.))
    count=max(0,math.ceil((upper-start[0])/step[0]))
    return count,{'bounds':[start[0],upper,step[0]],'source':'runtime-data scale estimate from TTGIR and verified caller dimensions',
                  'runtime_estimate':True,'bound_interval':[lo,hi],'prior':'midpoint of nonnegative shape-bounded interval',
                  'dual_layer_iteration_permission':permission,
                  'not_observed_tensor_data':True}
