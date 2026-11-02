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

from .models.native.calibration import Price
from .models.native.cfg import build_cfg
from .native_recurrence import prove_native_recurrences, RecurrenceNotProven
from .native_expansion import prepare_expansion, expanded_schedule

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


def schedule_path(cfg, path, prices, issued=None, requested=None, event_budget=MAX_ISSUE_EVENTS):
    """One feasible forward alternative; physical state crosses every block.

    Timing arithmetic and finite LDS issue-batch interpolation are inherited
    from schedule_paths. No merged/union counter queues or fabricated control
    prices. The returned event count includes repetitions, not just opcodes.
    """
    issued = issued or {}
    requested = requested or {}
    pc = 0.
    slots, service_slots, registers = {}, {}, {}
    pending = {'vmem': [], 'lgkm': []}
    selfloops = {loop['header'] for loop in cfg.loop_carried
                 if loop['header'] == loop['latch'] and len(loop['blocks']) == 1}
    critical = 0.
    events = 0
    max_pending = {'vmem': 0, 'lgkm': 0}
    drains = []
    for block in path:
        instructions = cfg.blocks[block].instructions
        repetitions = 1
        if block in selfloops:
            weights = {inst.loop_weight for inst in instructions}
            if len(weights) == 1:
                count = next(iter(weights))
                if float(count).is_integer() and 0 <= count <= 4096:
                    repetitions = int(count)
        for iteration in range(repetitions):
            burst_key = None
            burst_count = 0
            burst_begin = 0.
            for inst in instructions:
                events += 1
                if events > event_budget:
                    raise RefinementLimit('physical issue-event budget')
                price = prices[inst.index]
                active = issued.get(inst.index, 1)
                if active == 0 and inst.kind not in ('salu', 'control', 'wait', 'barrier'):
                    continue
                operand = max((registers.get(reg, 0.) for reg in inst.uses), default=0.)
                if inst.kind == 'wait':
                    for family, token in (('vmem', 'vmcnt'), ('lgkm', 'lgkmcnt')):
                        match = re.search(r'\b' + token + r'\((\d+)\)', inst.operands)
                        if match:
                            keep = int(match[1])
                            drain = max(len(pending[family]) - keep, 0)
                            operand = max([operand] + pending[family][:drain])
                            if len(drains) < 32:
                                drains.append({'instruction': inst.index, 'iteration': iteration,
                                               'family': family, 'outstanding': len(pending[family]),
                                               'kept': keep, 'drained': drain})
                            pending[family] = pending[family][drain:]
                if inst.kind == 'barrier':
                    operand = max([operand] + pending['lgkm'])
                    pending['lgkm'] = []
                start = max(pc, operand, slots.get(price.resource, 0.))
                latency = price.latency
                key = ((inst.opcode, price.source) if price.issue_batch_cycles and
                       inst.kind in ('lds_load', 'lds_store') else None)
                if key is not None and key == burst_key:
                    burst_count += 1
                else:
                    burst_key, burst_count, burst_begin = key, 1, start
                if key is not None and active > 0:
                    points = price.issue_batch_cycles
                    if burst_count <= points[-1][0]:
                        value = points[0][1]
                        for (lo, a), (hi, b) in zip(points, points[1:]):
                            if lo <= burst_count <= hi:
                                value = a + (b-a)*(burst_count-lo)/(hi-lo)
                                break
                        start = max(start, burst_begin + value - points[0][1])
                if inst.kind.startswith('vmem') and requested.get(inst.index, 1) == 0:
                    latency = 0.
                interval = price.interval if active else 0.
                if not active:
                    latency = 0.
                service_interval = price.service_interval if price.service_interval is not None else interval
                if not active:
                    service_interval = 0.
                resource = price.service_resource or price.resource
                service_begin = max(start, service_slots.get(resource, 0.)) if service_interval > 0 else start
                complete = service_begin + latency
                critical = max(critical, complete)
                service_slots[resource] = service_begin + service_interval
                for reg in inst.defs:
                    registers[reg] = complete
                slots[price.resource] = start + interval
                pc = complete if inst.kind in ('control', 'barrier', 'wait') else start
                if inst.kind.startswith(('vmem', 'scratch')) or inst.kind == 'atomic':
                    pending['vmem'].append(complete)
                if inst.kind.startswith('lds') or inst.kind == 'shuffle' and inst.opcode.startswith('ds_'):
                    pending['lgkm'].append(complete)
                for family in max_pending:
                    max_pending[family] = max(max_pending[family], len(pending[family]))
    return critical, {'blocks': list(path), 'issued_instruction_events': events,
                      'maximum_outstanding_requests': max_pending, 'first_counter_waits': drains}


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
        result[inst.index] = (raw, normalized)
    return result


def path_sensitive_latency(kernel, cfg, regions, services=None, stream_length=1.):
    if any(loop['header'] != loop['latch'] or len(loop['blocks']) != 1 for loop in cfg.loop_carried):
        raise RefinementLimit('multi-block/nested recurrence retains original forward envelope')
    if cfg.warnings:
        raise RefinementLimit('; '.join(cfg.warnings))
    paths = forward_paths(cfg)
    prices, issued, requested = lookup_maps(kernel, regions)
    worst = 0.
    worst_value = -1.
    witness = None
    chosen_raw, chosen_service = {}, {}
    events = 0
    for path in paths:
        cost, trace = schedule_path(cfg, path, prices, issued, requested, MAX_ISSUE_EVENTS-events)
        events += trace['issued_instruction_events']
        raw, normalized = {}, {}
        if services is not None:
            for block in path:
                for inst in cfg.blocks[block].instructions:
                    work, service = services[inst.index]
                    for resource, value in work.items():
                        raw[resource] = raw.get(resource, 0.) + value
                    for resource, value in service.items():
                        normalized[resource] = normalized.get(resource, 0.) + value
        service = max(normalized.values(), default=0.)
        value = max(cost, service) + (max(stream_length, 1.)-1.)*service
        if witness is None or value > worst_value:
            worst, worst_value, witness = cost, value, trace
            chosen_raw, chosen_service = raw, normalized
    return worst, {'method': 'separate physical register/issue/counter state for every forward path',
                   'forward_paths': len(paths), 'issued_instruction_events': events,
                   'worst_path_witness': witness,
                   'branch_semantics': 'max over syntactic alternatives; no branch probabilities or feasibility solver',
                   'resource_semantics': 'max whole single-sided stream score over alternatives, not a synthetic latency/service path join' if services is not None else 'original per-resource forward-path service envelope retained',
                   'worst_path_stream_score': worst_value,
                   'path_resource_service': chosen_service if services is not None else None,
                   'path_resource_demand': chosen_raw if services is not None else None}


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
        approximations.append({'kind': 'original_native_recurrence', 'reason': str(exc),
            'semantics': 'original source-mapped service weights and forward dependency/CFG approximation; not a full dynamic instruction count'})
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
            latency, refinement = path_sensitive_latency(kernel, cfg, regions, services, context.incoming_blocks)
            regions = [replace(regions[0], critical_latency=latency,
                               active_service_demand=refinement['path_resource_service'],
                               resource_demand=refinement['path_resource_demand'])]
    except (RecurrenceNotProven, RefinementLimit) as exc:
        refinement = {'method': 'original ISA scheduler', 'refinement_status': 'original_envelope_retained',
                      'reason': str(exc)}
    return kernel, regions, {'version': VERSION, 'native_backedges': cfg.backedges,
        'recurrence_proofs': proofs, 'approximations': approximations,
        'scheduling': refinement, 'prices_changed': False,
        'not_a_complete_elapsed_time_prediction': True}
