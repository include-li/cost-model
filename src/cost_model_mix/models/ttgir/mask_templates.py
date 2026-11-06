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
                     hw.eval.analysis_policy.get('unknown_predicate_probability',0.5),hw.eval.pid)
        memo[value.uid]=out
        return out
    finally:active.remove(value.uid)


def probability(hw,value,coordinate,memo=None):
    from .predicate_estimates import estimates
    result=estimates(hw).estimate(value,coordinate)
    return result[0] if result is not None else None


def expected_geometry(hw,mask,coordinates,offsets,active,width,geometry):
    """Expected lanes/lines, retaining equality of broadcast runtime masks."""
    if mask is None or not hw.eval.analysis_policy.get('runtime_data_estimates') or not runtime_dependent(mask):return geometry
    from .geometry import expression
    from .predicate_estimates import estimates
    predicates=estimates(hw)
    probabilities=[];groups=[]
    for coordinate,on in zip(coordinates,active):
        event=predicates.estimate(mask,coordinate) if on else (0.,('constant',False))
        if event is None:return geometry
        p,identity=event
        probabilities.append(p)
        # Equal predicate expressions are one event (e.g. k[:,None] broadcast),
        # not independent per-column Bernoulli trials.
        groups.append(identity)
    if all(p in (0.,1.) for p in probabilities):return geometry
    result=dict(geometry);result['waves']=[]
    def line_probability(lines):
        total=0.
        for predicates in lines.values():
            inactive=1.
            for p in predicates.values():inactive*=1.-p
            total+=1.-inactive
        return total
    def expected_lines(start,end):
        lines={};phases=[{} for _ in range(start,end,32)]
        for index in range(start,end):
            p=probabilities[index]
            if not p:continue
            off=offsets[index]
            phase=phases[(index-start)//32];identity=groups[index]
            if off is None:
                entry={identity:p};lines[('unknown',index)]=entry;phase[('unknown',index)]=entry;continue
            value=expression(off)
            first=value.const//64;last=(value.const+width-1)//64
            for line in (first,) if first==last else (first,last):
                key=value.terms,line
                lines.setdefault(key,{})[identity]=p;phase.setdefault(key,{})[identity]=p
        return line_probability(lines),sum(line_probability(phase) for phase in phases)
    for wave,row in enumerate(geometry['waves']):
        start=wave*64;end=min(start+64,len(probabilities));bound=dict(row)
        bound['active_lanes']=sum(probabilities[start:end])
        bound['lines'],bound['phase32_lines']=expected_lines(start,end)
        result['waves'].append(bound)
    result['runtime_mask_estimate']={'kind':'runtime-data predicate prior','probability':hw.eval.analysis_policy.get('unknown_predicate_probability',0.5),
        'broadcast_correlation_retained':True,'distinct_predicates_assumed_independent':True,'tensor_contents_observed':False}
    return result
