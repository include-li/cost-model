"""Finite resident-CTA composition of source-defined execution phases."""
from dataclasses import dataclass,field
import heapq
import math


@dataclass(frozen=True)
class Phase:
    tail: float
    services: dict = field(default_factory=dict)
    source: object = None


def resident_stream(phases,blocks,resident):
    """List-schedule a phase chain on shared measured resource calendars.

    A CTA releases its residency only on completion. Phase successors wait
    for their own predecessor, while other resident CTAs may use ready ports.
    This explicitly accounts for fill/drain and finite latency hiding, without
    an occupancy penalty, utilization percentage or fitted overlap factor.
    """
    blocks=max(1,int(blocks))
    resident=min(blocks,max(1,int(resident))) if math.isfinite(resident) else blocks
    ports={};queue=[];next_cta=resident;completed=0;end=0.
    for cta in range(resident):heapq.heappush(queue,(0.,cta,0))
    while queue:
        ready,cta,index=heapq.heappop(queue)
        phase=phases[index]
        start=max([ready]+[ports.get(key,0.) for key,value in phase.services.items() if value])
        if queue and start>queue[0][0]:
            heapq.heappush(queue,(start,cta,index));continue
        for key,value in phase.services.items():
            if value:ports[key]=start+value
        finish=start+max(phase.tail,max(phase.services.values(),default=0.))
        if index+1<len(phases):heapq.heappush(queue,(finish,cta,index+1))
        else:
            completed+=1;end=max(end,finish)
            if next_cta<blocks:
                heapq.heappush(queue,(finish,next_cta,0));next_cta+=1
    if completed!=blocks:raise ValueError('Incomplete resident phase stream')
    return end


def phase_services(model,phase,context):
    return {key:value/model._service_capacity(key,context)
            for key,value in phase['resource_demand'].items()}


def from_schedules(schedules):
    """Exact class-weighted work and a tail bound for every semantic phase."""
    classes=[];sources=set()
    for schedule,weight,_ in schedules:
        cuts=list(schedule.phase_cuts)+[dict(source=('end',-1),finish=schedule.critical,demand=schedule.demand)]
        previous_time=0.;previous_work={};phases={}
        for cut in cuts:
            key=tuple(cut['source']);sources.add(key)
            work={family:max(0.,quantity-previous_work.get(family,0.)) for family,quantity in cut['demand'].items()}
            phases[key]=dict(tail=max(0.,cut['finish']-previous_time),resource_demand=work)
            previous_time=cut['finish'];previous_work=cut['demand']
        classes.append((weight,phases))
    records=[]
    for key in sorted(sources,key=lambda k:math.inf if k[0]=='end' else k[1]):
        tail=0.;work={}
        for weight,phases in classes:
            phase=phases.get(key)
            if phase is None:continue
            tail=max(tail,phase['tail'])
            for family,quantity in phase['resource_demand'].items():work[family]=work.get(family,0.)+quantity*weight
        if tail or any(work.values()):records.append(dict(source=key,tail=tail,resource_demand=work))
    return records


def cost(model,region,context):
    services=model._region_service(region,context) if hasattr(model,'_region_service') else {
        key:value/model._service_capacity(key,context) for key,value in region.resource_demand.items()}
    resident=max(float(getattr(context,'resident_blocks',math.inf)),1.)
    residency=region.critical_latency/resident
    service=max([residency]+list(services.values()))
    tail=max(region.critical_latency,service)+region.barrier_cycles
    length=max(context.incoming_blocks,1.)
    evidence=dict(tail=tail,service=service,stream_length_per_cu=length,
                  resource_service=services,residency_service_lower_bound=residency)
    if not getattr(context,'grid_shape',()):
        return tail+(length-1.)*service,dict(evidence,formula='tail+(L-1)*service; no instantiated finite launch')
    records=getattr(region,'phase_contracts',None)
    phases=[Phase(record['tail'],phase_services(model,record,context),record.get('source')) for record in records] if records else [Phase(tail,services,'complete supplied region')]
    blocks=max(1,math.ceil(context.grid_estimate/max(context.active_compute_units_estimate,1.)))
    value=resident_stream(phases,blocks,resident)
    return value,dict(evidence,formula='finite resident-CTA resource calendar',
        CTAs_on_completion_CU=blocks,resident_CTA_limit=resident,
        phases=[dict(tail=p.tail,services=p.services,source=p.source) for p in phases],
        phase_contract='Semantic barriers/loop boundaries, calibrated service, dependency tails and resident release; no utilization coefficients')
