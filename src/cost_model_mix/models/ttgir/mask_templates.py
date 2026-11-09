"""Separate address translation from coordinate and runtime-data predicates."""
from .ttgir_ir import known
from .runtime_estimates import runtime_dependent


def mask_signature(hw,value,facts,memo=None,active=None):
    from .runtime_facts import interval,address_form
    if value is None:return ('true',)
    memo={} if memo is None else memo;active=set() if active is None else active
    if value.uid in memo:return memo[value.uid]
    if value.uid in active:return None
    active.add(value.uid);out=None
    try:
        span=interval(hw.eval,value)
        if span in ((0,0),(1,1)):out=('constant',span[0])
        else:
            op=value.producer
            if op and op.opcode in ('arith.andi','arith.ori','arith.xori'):
                children=[mask_signature(hw,v,facts,memo,active) for v in op.operands]
                if all(v is not None for v in children):out=(op.opcode,tuple(children))
            elif op and op.opcode in ('tt.splat','tt.broadcast','tt.expand_dims','tt.reshape','tt.trans','ttg.convert_layout'):
                child=mask_signature(hw,op.operands[0],facts,memo,active)
                if child is not None:out=(op.opcode,value.typ.shape,repr(op.attrs),child)
            elif op and op.opcode=='arith.cmpi' and len(op.operands)==2:
                forms=[address_form(hw.eval,v,facts) for v in op.operands]
                if all(v is not None for v in forms):
                    out=('comparison',op.attrs.get('predicate'),forms[0][0],forms[1][0],forms[0][1]-forms[1][1])
            if out is None and hw.eval.analysis_policy.get('runtime_data_estimates') and runtime_dependent(value):
                # A prior is reused, not an observed payload. The SSA mask
                # structure fixes broadcast correlation; new loads keep their
                # own epoch when any subsequent value is actually evaluated.
                out=('runtime-predicate-prior',value.uid,value.typ.shape,
                     'feasible-outcomes',hw.eval.pid)
        memo[value.uid]=out
        return out
    finally:active.remove(value.uid)


def support(hw,value,coordinate,memo=None):
    from .predicate_estimates import estimates
    result=estimates(hw).estimate(value,coordinate)
    return result[0] if result is not None else None


def bounded_geometry(hw,mask,coordinates,offsets,active,width,geometry):
    """A feasible-activation bound; unavailable predicates have no probability."""
    if mask is None or not hw.eval.analysis_policy.get('runtime_data_estimates') or not runtime_dependent(mask):return geometry
    from .predicate_estimates import estimates
    from ..predicate_support import exact
    predicates=estimates(hw)
    unresolved=any(on and not exact(predicates.estimate(mask,coordinate))
                   for coordinate,on in zip(coordinates,active))
    if not unresolved:return geometry
    result=dict(geometry)
    result['runtime_mask_bound']={'kind':'runtime-data predicate feasibility bound',
        'lower_activation':0,'upper_activation':'all non-excluded owners',
        'SSA_equality_and_complements_retained':True,
        'probability_assumed':False,'tensor_contents_observed':False}
    return result
