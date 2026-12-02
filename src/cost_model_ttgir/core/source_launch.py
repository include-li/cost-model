"""One TTGIR launch pricing rule, independent of optional rate evidence."""
import math

from ..execution import selection_only
from .algebra import work_totals
from .calendar import ReplayPreparation, prepare_cu_replay
from .source_device_packets import device_stream, packet_variants, used_packets
from .source_grid import compose, resident_capacity
from .source_stream_feed import apply_feed


def price_launch(cal, domains, grid, units, resident, windows, *, allow_feed=True, placement=None,
                 fair_hbm_ingress=False):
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
                                      preparation=preparation, totals=adjusted_totals, fair_hbm_ingress=fair_hbm_ingress)
    # A failed device replay does not authorize the adjusted feed price.
    if duration is not None or feed is None:
        domains, variants, totals = adjusted, adjusted_packets, adjusted_totals
    else:
        variants = packet_variants(domains, deferred=True)
        totals = [work_totals(nodes) for nodes, _ in domains]

    expanded, reduced, packets, retained = variants
    run_local, local_proof = prepare_cu_replay(
        expanded, blocks_per_cu, resident, expose_loops=True, placement=placement,
        coarse_domains=domains if packets['source_packet_events'] else None, without_wave_values=reduced,
        preparation=preparation)
    local_proof.update(used_packets(local_proof, packets, retained))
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
    compact = selection_only()
    _, proof = compose(cal, domains, grid, 0., windows, totals=totals)
    port = max(proof['grid_memory_service_ticks'].values(), default=0.)
    credited = duration is not None and (device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes'))
    bounds = {}
    if duration is not None:
        bounds['device'] = duration
    if not credited:
        bounds['grid_memory'] = port
    if compact and replace_cold:
        local = None
    elif compact and duration is not None:
        local = run_local(max(bounds.values()))
    else:
        local = run_local()
    if local is not None and not replace_cold:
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
        'replicas': device.get('identical_cu_replicas', 1),
        'device_batches': sum(repeats for _, repeats in device.get('cohort_classes', ())) or int(duration is not None),
    }
    if local_proof.get('refill_upper_bound_used'):
        proof['replay_choice']['local_certificate'] = local_proof['refill_upper_bound_used']
    if 'balanced_cu_refill_groups' in device:
        proof['replay_choice']['replica_groups'] = device['balanced_cu_refill_groups']
    if 'balanced_refill_unavailable' in device:
        proof['replay_choice']['replica_group_boundary'] = device['balanced_refill_unavailable']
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
