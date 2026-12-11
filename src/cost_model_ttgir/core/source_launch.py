"""One TTGIR launch pricing rule, independent of optional rate evidence."""
import math

from ..execution import selection_only
from .algebra import walk, work_totals
from .calendar import ReplayPreparation, prepare_cu_replay
from .source_device_packets import device_stream, expose_packets, packet_variants, used_packets
from .source_fixed_control import specialize_control_paths
from .source_grid import (
    compose, fixed_case_memory_service, proved_backing_service, resident_capacity, weighted_memory_service,
)
from .source_stream_feed import apply_feed
from ..models.resource_scopes import SIMD_RESOURCES


def scheduling_comparison(domains, totals, blocks, placement, hbm):
    """Resources that do not depend on the guessed inter-CU phase order."""
    turnaround = 0.
    for nodes, _ in domains:
        for work in walk(nodes):
            if not getattr(work, 'reads', False):
                continue
            wire = getattr(work, 'wire', None)
            if wire is not None and wire.cold_delivery_ticks is not None:
                turnaround = max(turnaround, wire.tail)
    if not turnaround or not hbm or placement is None:
        return None
    issue = math.fsum(blocks * weight * placement.fluid_capacity *
                     math.fsum(work.get(port, 0.) for port in SIMD_RESOURCES)
                     for (_, weight), work in zip(domains, totals))
    return dict(response_window_ticks=turnaround, hbm_service_ticks=hbm, frontend_issue_ticks=issue)


def price_launch(cal, domains, grid, units, resident, windows, *, allow_feed=True, placement=None,
                 fair_hbm_ingress=False, fixed_case_visits=None, fixed_case_paths=None,
                 device_event_budget=None):
    """Return the effective domain work, cost, and the two clock witnesses.

    A capacity bound is not a heat or arrival-order proof. Every launch
    attempts the same joint replay even when the grid fits in the first
    resident slots or its entire address window fits in L2.
    """
    blocks = math.prod(grid)
    blocks_per_cu = math.ceil(blocks / units)
    preparation = ReplayPreparation(placement, expose_loops=True)
    adjusted, feed = apply_feed(domains) if allow_feed else (domains, None)
    adjusted_packets = packet_variants(adjusted, deferred=True)
    adjusted_totals = [work_totals(nodes) for nodes, _ in adjusted]
    capacity = getattr(cal, 'vmem_store_reload_window', 0)
    read_capacity = resident_capacity(cal)
    reference = cal.memory_service_contract.bound(1, 'load', 'L2', 1) if capacity or read_capacity else None
    duration, device = device_stream(adjusted, blocks, units, resident,
                                      reuse_capacity=capacity, read_capacity=read_capacity,
                                      l2_rate=reference[1] if reference else 0.,
                                      placement=placement, variants=adjusted_packets,
                                      preparation=preparation, totals=adjusted_totals, fair_hbm_ingress=fair_hbm_ingress,
                                      allow_cu_share=feed is None,
                                      **({'event_budget': device_event_budget} if device_event_budget is not None else {}))
    # A failed device replay does not authorize the adjusted feed price.
    if duration is not None or feed is None:
        domains, variants, totals = adjusted, adjusted_packets, adjusted_totals
    else:
        variants = packet_variants(domains, deferred=True)
        totals = [work_totals(nodes) for nodes, _ in domains]

    compact = selection_only()
    reason = device.get('reason_code')
    compact_control = reason == 'opaque_control'
    paths = (specialize_control_paths(domains[0][0], fixed_case_paths)
             if compact_control and len(domains) == 1 and fixed_case_paths else None)
    _, proof = compose(cal, paths or domains, grid, 0., windows, totals=None if paths else totals)
    if paths:
        proof['grid_memory_control_paths'] = len(paths)
    elif fixed_case_visits and duration is None and len(domains) == 1:
        reachable = fixed_case_memory_service(domains[0][0], blocks, fixed_case_visits)
        streaming = proof['grid_memory_service_ticks']
        proof['grid_memory_service_ticks'] = {
            port: min(amount, reachable.get(port, amount)) for port, amount in streaming.items()
        }
        proof['fixed_control_memory_service_ticks'] = reachable
    port = max(proof['grid_memory_service_ticks'].values(), default=0.)
    credited = duration is not None and (device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes'))
    population = device.get('balanced_cu_refill_groups')
    whole_population = (population is not None and device.get('mode') == 'replicated_device_ports'
                        and device.get('scheduled_ctas') == blocks)
    lockstep_refill = whole_population and any(quota > resident for _, quota in population)
    # In a recurrent launch without a demonstrated shared cache/response
    # benefit, let one CU admit memory against its sustained fair share of
    # the calibrated device port. Its own CTA slots turn over independently
    # of all other CUs and memory congestion remains on the dependency path.
    refill_envelope = lockstep_refill and not credited and not device.get('overlapped_cold_read_responses')
    first_window = whole_population and not lockstep_refill
    budget_share = reason == 'per_cu_share' or (
        reason == 'event_budget' and fair_hbm_ingress and blocks > units * resident
        and feed is None and proof['grid_memory_service_ticks'].get('MEMORY_HBM', 0.) > 0.)
    if refill_envelope or budget_share:
        preparation = ReplayPreparation(placement, expose_loops=True, hbm_scale=min(blocks, units))
    recurrent_window = False
    local_domains = domains
    if compact_control:
        if blocks_per_cu == 1 and paths:
            local_domains = paths
        condensed, detail = expose_packets(local_domains, deferred=True, compact_circuits=True)
        variants = (condensed, None, detail, variants[3])
        if placement is not None and 1 < blocks <= units and len(local_domains) == len(domains) == 1:
            shape = preparation.describe(domains[0][0], refinement=False)
            recurrent_window = shape.opaque > 0 and shape.opaque == shape.recurrent_hbm_scopes
            if recurrent_window:
                # Identical active CTAs encounter the same recurrence on
                # separate CUs. Use a sustained shared-port schedule when
                # their individual requests exceed the joint replay budget.
                # Its memory queue delays the consuming loop operations.
                preparation = ReplayPreparation(placement, expose_loops=True, hbm_scale=blocks)
    expanded, reduced, packets, retained = variants
    run_local, local_proof = prepare_cu_replay(
        expanded, blocks_per_cu, resident, expose_loops=True, placement=placement,
        coarse_domains=local_domains if packets['source_packet_events'] else None, without_wave_values=reduced,
        preparation=preparation)
    local_proof.update(used_packets(local_proof, packets, retained))
    if local_domains is not domains:
        local_proof['fixed_control_paths'] = len(local_domains)
    if compact_control:
        local_proof['local_component_circuits'] = 'whole'
    # The local replay anchors the complete isolated cold RAW after byte
    # service. That is not a lower bound on the joint clock when delivery
    # overlaps transport, or when a cache fill shortens a RAW dependency.
    # A complete (unreplicated, undrained) calendar witnesses real retire /
    # refill order, not just the placement of its initial resident window.
    replace_cold = (duration is not None and
                    (device.get('l2_response_retimed_reads') or device.get('overlapped_cold_read_responses'))
                    and device['mode'] == 'streaming_device_ports' and device['scheduled_ctas'] == blocks
                    and not local_proof.get('opaque_control_scopes')
                    and local_proof.get('mode') in ('single_cta', 'port_events')
                    and local_proof.get('replay_graph_detail') == device.get('replay_graph_detail')
                    and local_proof.get('expanded_iterations') == device.get('expanded_iterations'))
    bounds = {}
    if duration is not None and not refill_envelope:
        bounds['device'] = duration
    if not credited:
        bounds['grid_memory'] = port
    if compact and (replace_cold or first_window):
        local = None
    elif compact and 'device' in bounds:
        local = run_local(max(bounds.values()))
    else:
        local = run_local()
    if local is not None and not (replace_cold or first_window):
        bounds['local'] = local
    winner = max(bounds, key=bounds.get)
    proof['replay_choice'] = {
        'deciding_clock': winner,
        'local_mode': local_proof.get('mode'),
        'local_detail': local_proof.get('replay_graph_detail', 'whole'),
        'local_fallback': local_proof.get('local_packet_fallback'),
        'local_cohort_ctas': local_proof.get('replayed_ctas_per_cohort'),
        'device_mode': device.get('mode', 'independent_port_envelope'),
        'device_detail': device.get('replay_graph_detail', 'whole') if duration is not None else None,
        'device_fallback': device.get('device_packet_fallback') or device.get('reason'),
        'device_reason': reason,
        'device_budget_limited': device.get('event_budget_limited', False),
        'common_grid_service_ticks': port,
        'replicas': device.get('identical_cu_replicas', 1),
        'device_batches': sum(repeats for _, repeats in device.get('cohort_classes', ())) or int(duration is not None),
    }
    if compact_control:
        proved = weighted_memory_service(
            ((work_totals(nodes, measure=proved_backing_service, min_paths=True), weight)
             for nodes, weight in (paths or domains)), blocks)
        if not paths and fixed_case_visits and len(domains) == 1:
            reached = fixed_case_memory_service(domains[0][0], blocks, fixed_case_visits,
                                                 measure=proved_backing_service, min_paths=True)
            proved = {key: min(ticks, reached.get(key, ticks)) for key, ticks in proved.items()}
        feasible = proof['grid_memory_service_ticks']
        proved = {key: min(ticks, proved.get(key, 0.)) for key, ticks in feasible.items()}
        local_clock = local or 0.
        point = max(local_clock, *proved.values()) if proved else local_clock
        proof['replay_choice']['opaque_traffic'] = {
            'feasible_channel_ticks': dict(feasible), 'proved_backing_scenario_ticks': proved,
            'same_local_clock_ticks': local_clock, 'proved_backing_score': point,
            'contract': 'Reachable path and proved lane/address service with the same local replay; sensitivity scenario.',
        }
    if (local is not None and not local_proof.get('refill_upper_bound_used')
            and (duration is None or winner == 'local')):
        proof['replay_choice']['common_local_ticks'] = local
    if 'required_device_events' in device:
        proof['replay_choice']['required_device_events'] = device['required_device_events']
    if device_event_budget is not None:
        proof['replay_choice']['device_event_budget'] = device_event_budget
        proof['replay_choice']['device_replayed_events'] = device.get('replayed_dispatch_events', 0)
    if local_proof.get('refill_upper_bound_used'):
        proof['replay_choice']['local_certificate'] = local_proof['refill_upper_bound_used']
    if 'balanced_cu_refill_groups' in device:
        proof['replay_choice']['replica_groups'] = device['balanced_cu_refill_groups']
    if refill_envelope or budget_share or recurrent_window:
        proof['replay_choice']['hbm_service_scene'] = 'sustained per-CU share'
    if compact_control:
        proof['replay_choice']['local_component_circuits'] = 'whole'
    if local_domains is not domains:
        proof['replay_choice']['fixed_control_paths'] = len(local_domains)
    active_guard = (device.get('reason_code') == 'opaque_control'
                    and local_proof.get('opaque_control_scopes') == 0)
    if winner == 'local' and (refill_envelope or active_guard or budget_share):
        comparison = scheduling_comparison(expanded if local_domains is domains else domains, totals, blocks, placement,
                                          proof['grid_memory_service_ticks'].get('MEMORY_HBM', 0.))
        if comparison is not None:
            proof['replay_choice']['scheduling_comparison'] = comparison
    if 'balanced_refill_unavailable' in device:
        proof['replay_choice']['replica_group_boundary'] = device['balanced_refill_unavailable']
    from ..execution import shadow_enabled
    if shadow_enabled():
        proof['shadow_clocks'] = {'local': local, 'device': duration, 'grid_memory_service': port,
                                  'used_clocks': tuple(bounds), 'device_reason': reason,
                                  'local_replaced_by_device': replace_cold or first_window,
                                  'local_dominated': bool(local_proof.get('refill_upper_bound_used'))}
    proof['local_replay_ticks'] = local
    if duration is None:
        proof['source_device_replay'] = dict(device, mode='independent_port_envelope')
    else:
        if feed is not None:
            proof['strided_read_feed'] = feed
        proof['source_device_replay'] = device
        proof['source_device_replay_ticks'] = duration
        if credited:
            proof['pre_forwarding_grid_memory_service_ticks'] = proof['grid_memory_service_ticks']
            proof['grid_memory_service_ticks'] = device['device_port_work']
        if replace_cold:
            proof['pre_response_cold_local_ticks'] = local
    return domains, bounds[winner], local_proof, proof
