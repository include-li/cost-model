"""Independent store completion contracts for pre-backend inference.

A batch's total/N is amortized completion throughput, NOT a dependent latency
or drain tail. Single-wave N=1 drain retains its measured synchronization
context and is charged once at the stream endpoint. Native comparator prices
remain unchanged. No operator payload or label enters this module.
"""
from .calibration import Price


def store_completion_price(calibration,price,opcode,width):
    rows=calibration.rows('buffer_global/issue_batches.csv',path='buffer' if opcode.startswith(('buffer','scratch')) else 'global',op='store',width_bytes=width,n=1) if hasattr(calibration,'rows') else []
    if not rows:return price,None
    # Exact opcode/path/width contracts are preferred, without pooling other
    # widths or choosing a result-conditioned measurement.
    exact=[row for row in rows if row.get('instruction')==opcode]
    if exact:rows=exact
    if len(rows)!=1:raise ValueError('Ambiguous single-request store drain contract')
    row=rows[0];drain=float(row['drain_median'])
    if drain<0:raise ValueError('Negative measured store completion drain')
    tail=max(drain,price.interval)
    proof={'table':'buffer_global/issue_batches.csv','instruction':row['instruction'],'path':row['path'],
           'width_bytes':int(row['width_bytes']),'batch_requests':1,'drain_median':drain,
           'issue_batch_median':float(row['issue_batch_median']),'total_batch_median':float(row['total_batch_median']),
           'contract':'N=1 wait_vmem completion drain, once per stream endpoint; never total(N=32)/32 latency.',
           'limitation':'Retains original wait/timer context; not an isolated hardware store latency or a cache-state-specific latency.'}
    return Price(tail,price.interval,price.resource,'buffer_global/issue_batches.csv:'+row['instruction']+':N=1 drain','measured_completion_context',proof['contract']),proof


def lds_independent_burst_price(calibration,price,opcode,width,count):
    """Select issue work by the independently measured request-burst contract.

    Small/drained requests cannot pay N=4/8/16 queue-backpressure slopes on
    every instruction. Use the table's low-load marginal issue interval for
    the first request and measured issue-batch increments for subsequent ones.
    Piecewise interpolation is between measured batch lengths, not a searched
    operator coefficient. Beyond the largest batch, keep the measured steady
    slope and explicitly disclose extrapolation.
    """
    import json,math,re
    if price.issue_batch_cycles:
        from dataclasses import replace
        points=sorted(price.issue_batch_cycles)
        if not points or points[0][0]!=1 or any(b[1]<a[1] for a,b in zip(points,points[1:])):return price,None
        n=float(count);point=points[0][1];extrapolated=False
        if n>1:
            bracket=next(((a,b) for a,b in zip(points,points[1:]) if a[0]<=n<=b[0]),None)
            if bracket is None:
                if len(points)<2:return price,None
                bracket=points[-2:];extrapolated=True
            a,b=bracket;point=a[1]+(n-a[0])*(b[1]-a[1])/(b[0]-a[0])
        span=max(0.,point-points[0][1]);work=price.interval+span
        proof={'table':'validated independent native LDS primitive probes','instruction':opcode,'requests_per_wave':n,
               'issue_span_after_first':span,'issue_work_including_first':work,
               'completion_service_interval':price.service_interval,
               'beyond_measured_burst_extrapolation':extrapolated,
               'contract':'Native issue, dependent RAW completion and completion service retain separate measured domains.'}
        return replace(price,interval=work/max(n,1.)),proof
    if not hasattr(calibration,'rows') or count<=0:return price,None
    conflict=re.search(r'conflict=([0-9]+)',price.source)
    if conflict is None:return price,None
    degree=int(conflict.group(1));matches=[]
    for table in ('global_cache_lds/current/lds_core_performance.csv','global_cache_lds/current/lds_extended_performance.csv'):
        for row in calibration.rows(table,instruction=opcode,bank_conflict=degree):matches.append((table,row))
    if not matches:return price,None
    table,row=matches[0]
    try:
        samples=sorted((int(n),float(value)) for n,value in json.loads(row['issue_batch_medians']).items())
        initial=float(row['issue_initial_interval_cycles']);steady=float(row['issue_steady_slope_cycles'])
    except (KeyError,TypeError,ValueError):return price,None
    if not samples or samples[0][0]!=1 or initial<0 or not math.isfinite(initial):return price,None
    # N-dependent code generation and timer/queue interactions can make an
    # observed batch shorter when N grows. Such a curve is not a cumulative
    # issue-work contract. In particular T(2)-T(1) must not become an enormous
    # single-request price when T(4)<T(2). Keep the pre-existing steady-rate
    # primitive estimate instead of interpolating a physically invalid queue.
    if any(not math.isfinite(v) or v<0 for _,v in samples) or any(bv<av for (_,av),(_,bv) in zip(samples,samples[1:])):
        return Price(price.latency,price.interval,price.resource,price.source,
                     'measured_steady_rate_fallback',
                     price.notes+' Nonmonotone finite issue batches rejected; retain the existing steady-rate primitive estimate, not a finite-burst proof.'),None
    n=float(count);point=None;extrapolated=False
    if n<=1:point=samples[0][1]
    else:
        for (a,va),(b,vb) in zip(samples,samples[1:]):
            if a<=n<=b:point=va+(vb-va)*(n-a)/(b-a);break
    if point is None:
        if n>samples[-1][0] and math.isfinite(steady) and steady>=0:
            point=samples[-1][1]+(n-samples[-1][0])*steady;extrapolated=True
        else:return price,None
    span=max(0.,point-samples[0][1]);work=initial+span
    proof={'table':table,'instruction':opcode,'width_bytes':width,'bank_conflict':degree,'requests_per_wave':n,
           'initial_marginal_issue_interval':initial,'measured_issue_samples':dict(samples),'issue_span_after_first':span,
           'issue_work_including_first':work,'beyond_measured_burst_extrapolation':extrapolated,
           'contract':'Independent LDS burst: low-load marginal first issue + measured T_issue(N)-T_issue(1). Never charge high-load slope for every isolated request.'}
    updated=Price(price.latency,work/n,price.resource,table+':'+opcode+':conflict='+str(degree)+':burst='+str(n),
                  'measured_burst_scene' if not extrapolated else 'measured_burst_extrapolation',proof['contract'])
    return updated,proof


def vmem_independent_burst(calibration,opcode,width,count):
    """Measured issue/drain increments of a homogeneous native VMEM burst."""
    if not hasattr(calibration,'rows') or count<=1:return None
    import math
    rows=calibration.rows('buffer_global/issue_batches.csv',path='buffer' if opcode.startswith('buffer') else 'global',
                          op='store' if 'store' in opcode else 'load',width_bytes=width)
    rows=[row for row in rows if row.get('instruction')==opcode]
    points=sorted((int(row['n']),float(row['issue_batch_median']),float(row['total_batch_median'])) for row in rows)
    if not points or points[0][0]!=1 or any(not math.isfinite(v) or v<0 for row in points for v in row):return None
    if any(b[1]<a[1] or b[2]<a[2] for a,b in zip(points,points[1:])):return None
    n=float(count);bracket=next(((a,b) for a,b in zip(points,points[1:]) if a[0]<=n<=b[0]),None)
    extrapolated=False
    if bracket is None:
        if n<points[0][0] or len(points)<2:return None
        bracket=points[-2:];extrapolated=True
    a,b=bracket;fraction=(n-a[0])/(b[0]-a[0])
    issue=a[1]+fraction*(b[1]-a[1]);total=a[2]+fraction*(b[2]-a[2])
    return {'table':'buffer_global/issue_batches.csv','instruction':opcode,'requests_per_wave':n,
            'issue_span_after_first':max(0.,issue-points[0][1]),
            'completion_span_after_first':max(0.,total-points[0][2]),
            'beyond_measured_burst_extrapolation':extrapolated,
            'contract':'Same native path/width finite independent request burst; matched issue and completion increments, without treating total/N as dependent latency.'}
