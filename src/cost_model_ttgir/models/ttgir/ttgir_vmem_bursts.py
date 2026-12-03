"""Finite VMEM request cohorts, reusing already-built ownership/geometry."""
from collections import defaultdict
from .ttgir_memory_contracts import vmem_independent_burst


def _add_wave_drain(packet, drains):
    """Add a wave's burst drain to its report, and keep the isolated RAW."""
    if not any(drains):
        return
    part = packet['plan']
    transfer = packet.get('transfer_latency', part.latency)
    raw = packet.get('calibrated_raw', transfer)
    earlier = packet.get('wave_phase_completion_deltas', (0.,) * len(drains))
    tails = tuple(phase + drain for phase, drain in zip(earlier, drains, strict=True))
    tail = max(tails)
    packet.update(calibrated_raw=raw, phase_completion_delta=tail, wave_phase_completion_deltas=tails)
    if 'transfer_latency' in packet:
        packet['transfer_latency'] = raw + tail
    part.latency = (part.latency - transfer) + (raw + tail)


def apply_burst_contract(hw,plan,width):
    packets=plan.issue_packets
    if len(packets)<2:return
    rows=[]
    for packet in packets:
        part=packet['plan']
        prices=[r for r in part.lookups if r.get('price',{}).get('resource')=='VMEM']
        if len(prices)!=1:return
        rows.append(prices[0])
    if len({row['primitive'] for row in rows})!=1:return
    geometry=[g for g in plan.geometry if 'register_group' in g]
    if len(geometry)!=len(packets):return
    if any(g.get('mask_evidence',{}).get('bound_context_counts',{}).get('unresolved',0) for g in geometry):return
    counts=defaultdict(int);last={}
    for index,g in enumerate(geometry):
        for wave,row in enumerate(g['waves']):
            if row['active_lanes']>0:counts[wave]+=1;last[wave]=index
    contracts={wave:vmem_independent_burst(hw.cal,rows[0]['primitive'],width,count) for wave,count in counts.items()}
    if not any(contracts.values()):return
    baseline=rows[0]['price']['interval'];tail=rows[0]['price']['latency']
    for index,(packet,g) in enumerate(zip(packets,geometry)):
        part=packet['plan'];old_issue=part.issue_demand.get('VMEM',0.);old_work=part.demand.get('VMEM',0.)
        before={k:v for k,v in part.wave_demand.items() if k[0]=='VMEM'}
        drains = [0.] * len(g['waves'])
        for wave,info in enumerate(g['waves']):
            if info['active_lanes']<=0:continue
            contract=contracts.get(wave)
            if contract is None:continue
            per_request=(baseline+contract['issue_span_after_first'])/counts[wave]
            part.wave_demand['VMEM',wave]=per_request
            if last[wave]==index:
                drains[wave] = max(0., contract['completion_span_after_first'] - contract['issue_span_after_first'])
        _add_wave_drain(packet, drains)
        issue=sum(v for (resource,_),v in part.wave_demand.items() if resource=='VMEM')
        factor=old_work/old_issue if old_issue else 1.
        part.issue_demand['VMEM']=issue;part.demand['VMEM']=issue*factor
        plan.issue_demand['VMEM']=plan.issue_demand.get('VMEM',0.)+issue-old_issue
        plan.demand['VMEM']=plan.demand.get('VMEM',0.)+part.demand['VMEM']-old_work
        for key,value in part.wave_demand.items():
            if key[0]=='VMEM':plan.wave_demand[key]=plan.wave_demand.get(key,0.)+value-before.get(key,0.)
    plan.latency=max([plan.latency]+[tail+c['completion_span_after_first'] for c in contracts.values() if c is not None])
    plan.geometry.append({'vmem_independent_burst':{'per_wave':contracts,'tensor_contents_observed':False,
                         'geometry_rebuilt':False,'resource_scope':'per logical wave issue/drain; topology service retains its existing factor'}})
