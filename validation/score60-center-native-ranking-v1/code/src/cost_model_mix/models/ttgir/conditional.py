"""Symbolic fixed-context stream ΔCost; never guessed whole-kernel time."""
def stream_conditions(changed_tail,changed_interval,valid_from=1.):
    """Exact sign partitions of t+(L-1)*s for a disclosed fixed HW context.

    L is derived workgroups/CU stream length, not a supplied runtime address or
    hit probability. The caller must retain cache/lane/loop validity conditions.
    No operator timing enters this algebra or its crossover.
    """
    t=float(changed_tail);s=float(changed_interval);lo=max(float(valid_from),1.);branches=[]
    expression={'variable':'L','definition':'max(actual logical workgroups / compute units, 1)','changed_latency_tail':t,'changed_service_interval':s,'equation':'delta(L)=changed_latency_tail+(L-1)*changed_service_interval','domain_lower_bound':lo}
    def result(value):return 'candidate_better' if value<0 else 'baseline_better' if value>0 else 'indistinguishable'
    if s==0:
        branches.append({'condition':f'L >= {lo:g}','result':result(t)})
    else:
        root=1-t/s
        if root<lo:branches.append({'condition':f'L >= {lo:g}','result':result(s)})
        else:
            if root>lo:branches.append({'condition':f'{lo:g} <= L < {root:g}','result':result(-s)})
            branches.append({'condition':f'L == {root:g}','result':'indistinguishable'})
            branches.append({'condition':f'L > {root:g}','result':result(s)})
        expression['crossover_stream_length']=root if root>=lo else None
    return {'symbolic_delta':expression,'branches':branches,'hardware_context_must_remain_fixed':True}
