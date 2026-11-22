"""Native ranking refinements outside the frozen pairwise ISA snapshot.

Keep primitive lookup, topology, occupancy and service arithmetic unchanged.
For small forward CFGs, retain separate physical-register/counter states on
alternative paths. Each issued memory request has its own identity, including
successive issues of the same instruction across a loop backedge. This avoids
inventing a wait on the union of mutually exclusive branches, or coalescing
outstanding requests from different iterations at a basic-block boundary.

This is an inferred ranking envelope, NOT a complete elapsed-time predictor.
Unsupported dynamic/nested recurrences explicitly retain the original ISA
approximation; missing prices are never excused by that approximation policy.
"""
from dataclasses import replace
import re
import math

from .models.native.calibration import Price
from .models.native.cfg import build_cfg
from .native_recurrence import prove_native_recurrences, RecurrenceNotProven, _native_count, _source_count
from .native_expansion import prepare_expansion, expanded_schedule,physical_multiblock_count

VERSION = 'native-ranking.v1'
MAX_FORWARD_PATHS = 128
MAX_ISSUE_EVENTS = 200_000


class RefinementLimit(ValueError):
    """Optional precision budget exhausted, not model/execution failure."""


def forward_paths(cfg, limit=MAX_FORWARD_PATHS):
    """Enumerate ALL reachable forward alternatives or fall back, never truncate."""
    backedges = set(cfg.backedges)
    paths = []
    stack = [(0, ())] if cfg.blocks else []
    while stack:
        node, prefix = stack.pop()
        if node in prefix:
            raise RefinementLimit('irreducible forward cycle')
        path = prefix + (node,)
        successors = [n for n in cfg.blocks[node].successors if (node, n) not in backedges]
        if not successors:
            paths.append(path)
        else:
            stack.extend((n, path) for n in reversed(successors))
        # Each frontier entry contributes at least one eventual path.
        if len(paths) + len(stack) > limit:
            raise RefinementLimit('forward path enumeration budget')
    return paths


def lookup_maps(kernel, regions):
    if len(regions) != 1:
        raise RefinementLimit('joined original native region required')
    lookups = regions[0].lookups
    if len(lookups) != len(kernel.instructions):
        raise RefinementLimit('complete instruction/lookup correspondence unavailable')
    prices, issued, requested = {}, {}, {}
    for inst, row in zip(kernel.instructions, lookups):
        if row['opcode'] != inst.opcode or row['count_per_wave'] != inst.loop_weight:
            raise RefinementLimit('instruction/lookup correspondence differs')
        prices[inst.index] = (row['price'] if isinstance(row['price'],Price) else Price(**row['price']))
        issued[inst.index] = row['issued_waves']
        requested[inst.index] = row['active_waves']
    return prices, issued, requested


def schedule_path(cfg,path,prices,issued=None,requested=None,event_budget=MAX_ISSUE_EVENTS):
    from .models.native.scheduling import State,advance,StateBudget
    state=State();budget=[event_budget]
    selfloops={loop['header'] for loop in cfg.loop_carried if loop['header']==loop['latch'] and len(loop['blocks'])==1}
    try:
        for node in path:
            weights={inst.loop_weight for inst in cfg.blocks[node].instructions}
            repetitions=int(next(iter(weights))) if node in selfloops and len(weights)==1 else 1
            state=advance(state,cfg.blocks[node].instructions,prices,issued or {},requested or {},None,repetitions,budget)
    except StateBudget as exc:raise RefinementLimit(str(exc)) from exc
    return state.critical,dict(blocks=list(path),issued_instruction_events=state.events,
        maximum_outstanding_requests=state.maximum_pending,first_counter_waits=state.drains)


def instruction_services(model, kernel, instance, context, regions):
    """Recover exactly the original per-instruction topology/issue service.

    Primitive prices and issued/active-wave evidence come from original
    lookups. The cached original geometry matcher reproduces only its topology
    multiplier; nothing is inferred from pairwise labels or observed timing.
    """
    from .models.native.memory_alignment import MemoryGeometryIndex
    if not hasattr(model, 'memory_geometry'):
        raise RefinementLimit('original geometry/service instrumentation unavailable')
    lookup_maps(kernel, regions)  # enforce complete correspondence first
    index = MemoryGeometryIndex(model.memory_geometry(kernel, instance, context))
    result = {}
    memory_kinds = ('vmem_load', 'vmem_store', 'lds_load', 'lds_store', 'atomic', 'lds_atomic')
    for inst, row in zip(kernel.instructions, regions[0].lookups):
        price = (row['price'] if isinstance(row['price'],Price) else Price(**row['price']))
        factor = 1.
        geom = index.match(inst)[0] if inst.kind in memory_kinds else None
        if geom is not None and inst.kind.startswith('vmem'):
            waves = geom.get('waves', [])
            active = sum(wave['active_lanes'] > 0 for wave in waves)
            if active:
                factor = model.cal.topology(inst.width, inst.kind.endswith('store'),
                    sum(wave['active_lanes'] for wave in waves)/active,
                    sum(wave['lines'] for wave in waves)/active,
                    cache=model.cache_scene(kernel,instance,geom)[0],
                    path='buffer' if inst.opcode.startswith(('buffer','scratch')) else 'global',
                    phase32_lines=sum(wave.get('phase32_lines', wave['lines']) for wave in waves)/active)['factor']
        raw, normalized = {}, {}
        if inst.kind != 'barrier':
            scale = max(inst.loop_weight, 0)*row['issued_waves']*factor
            resource = price.service_resource or price.resource
            work = (price.service_interval if price.service_interval is not None else price.interval)*scale
            raw[resource] = work
            normalized[resource] = work/row['contributing_resource_capacity']
            if price.service_resource is not None:
                front = price.interval*scale
                raw[price.resource] = raw.get(price.resource, 0.) + front
                normalized[price.resource] = normalized.get(price.resource, 0.) + front/model._active_service_capacity(price.resource, context, row['issued_waves'])
            if row.get('memory_service'):
                family,quantity=row['memory_service']
                raw[family]=raw.get(family,0.)+quantity*inst.loop_weight
                normalized[family]=normalized.get(family,0.)+quantity*inst.loop_weight
        result[inst.index] = (raw, normalized)
    return result


def path_sensitive_latency(kernel,cfg,regions,services=None,stream_length=1.,resident=math.inf):
    if any(loop['header']!=loop['latch'] or len(loop['blocks'])!=1 for loop in cfg.loop_carried):
        raise RefinementLimit('multi-block/nested recurrence needs exact control expansion')
    if cfg.warnings:raise RefinementLimit('; '.join(cfg.warnings))
    from .models.native.scheduling import run,StateBudget
    from .models.stream_cost import Phase,resident_stream
    prices,issued,requested=lookup_maps(kernel,regions)
    try:states,trace=run(cfg,prices,issued,requested,services,MAX_ISSUE_EVENTS)
    except StateBudget as exc:raise RefinementLimit(str(exc)) from exc
    if not states:raise RefinementLimit('native CFG has no completed forward state')
    def value(state):
        return resident_stream([Phase(state.critical,state.service)],max(1,math.ceil(stream_length)),resident)
    worst=max(states,key=value)
    witness=dict(blocks=list(worst.path),issued_instruction_events=worst.events,
                 maximum_outstanding_requests=worst.maximum_pending,first_counter_waits=worst.drains)
    return worst.critical,dict(trace,
        method='coherent physical CFG states with proved dominance at joins',
        worst_path_witness=witness,branch_semantics='all forward alternatives; no probability',
        resource_semantics='one retained physical state, never a union of alternative counter queues',
        worst_path_stream_score=value(worst),path_resource_service=worst.service,
        path_resource_demand=worst.raw)


def native_regions(model, kernel, instance, context):
    """Refine when justified, otherwise disclose the original ranking approximation."""
    cfg = build_cfg(kernel.instructions)
    proofs = []
    approximations = []
    repetitions = None
    multiblock = any(loop['header'] != loop['latch'] or len(loop['blocks']) != 1
                     for loop in cfg.loop_carried)
    try:
        if multiblock:
            kernel, repetitions, proofs = prepare_expansion(kernel, cfg)
        else:
            kernel, proofs = prove_native_recurrences(kernel, cfg)
    except RecurrenceNotProven as exc:
        from .iterations import location_key
        from .plan_inputs import Unscorable
        resolution=getattr(model,'iteration_resolution',None)
        policy=getattr(model,'analysis_policy',{})
        permitted=resolution.permitted_sources if resolution is not None and policy.get('allow_unknown_iteration_fallback') else set()
        fallback=[]
        for loop in cfg.loop_carried:
            instructions=cfg.blocks[loop['latch']].instructions
            source=location_key(instructions[-1].source_location) if instructions else None
            if loop['header']==loop['latch'] and len(loop['blocks'])==1:
                physical=_native_count(cfg,loop)
                if physical is None:physical=_source_count(kernel,cfg,loop)
            else:physical=physical_multiblock_count(cfg,loop)
            known=[row['trip_count'] for row in kernel.loops if location_key(row.get('source_location'))==source and row.get('trip_count') is not None]
            if physical is not None or len(known)==1:continue
            if source is None or source not in permitted:
                raise Unscorable('Native loop count is unproved; no same-source dual-layer fallback permission',
                    'unproved_native_iteration_count',{'native_loop':loop,'source':source})
            fallback.append(source)
        approximations.append({'kind': 'original_native_recurrence', 'reason': str(exc),
            'iteration_fallback_sources':fallback,
            'fallback_rule':'Only same-source TTGIR and ISA unknown iterations may use existing diagnostic repetition weights; other work uses structural/measured bounds',
            'semantics': 'source-mapped work and conservative forward control bound; not a complete dynamic trace'})
    # Bound proofs return copied instructions; schedule those weights, not
    # the pre-proof CFG objects.
    cfg = build_cfg(kernel.instructions)
    regions = model._regions(kernel, instance, context)
    refinement = None
    try:
        if repetitions is not None:
            expanded, refinement = expanded_schedule(kernel, cfg, repetitions, regions)
            regions = [expanded]
        else:
            if multiblock:
                raise RefinementLimit('unproved multi-block/nested recurrence retains original ISA envelope')
            services = instruction_services(model, kernel, instance, context, regions)
            latency, refinement = path_sensitive_latency(kernel,cfg,regions,services,context.incoming_blocks,getattr(context,'resident_blocks',math.inf))
            regions = [replace(regions[0], critical_latency=latency,
                               active_service_demand=refinement['path_resource_service'],
                               resource_demand=refinement['path_resource_demand'])]
    except (RecurrenceNotProven, RefinementLimit) as exc:
        refinement = {'method':'conservative CFG dependency/resource bound',
                      'refinement_status':'conservative_control_bound',
                      'reason':str(exc),'not_a_coherent_exact_schedule':True}
    return kernel, regions, {'version': VERSION, 'native_backedges': cfg.backedges,
        'recurrence_proofs': proofs, 'approximations': approximations,
        'scheduling': refinement, 'prices_changed': False,
        'not_a_complete_elapsed_time_prediction': True}
