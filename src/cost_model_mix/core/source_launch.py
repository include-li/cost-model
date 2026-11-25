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
    # A certified cold delivery overlap, like a qualified hot reply,
    # changes a dependency clock. A separate local replay that anchors
    # the full cold tail after byte service is not a lower bound for it.
    # For this cold route require one resident window of physical CTAs;
    # keep the existing conservative envelope for refill/cohort cases.
    overlapped_cold = device.get('overlapped_cold_read_responses') and blocks_per_cu <= resident
    replace_cold = (duration is not None and (device.get('l2_response_retimed_reads') or overlapped_cold)
                    and device['mode'] == 'streaming_device_ports' and device['scheduled_ctas'] == blocks
                    and not local_proof.get('opaque_control_scopes')
                    and local_proof.get('mode') in ('single_cta', 'port_events')
                    and local_proof.get('replay_graph_detail') == device.get('replay_graph_detail')
                    and local_proof.get('expanded_iterations') == device.get('expanded_iterations'))
    if replace_cold and selection_only():
        # The separate cold calendar would only furnish a diagnostic,
        # not another bound for this matched response route.
        return domains, duration, local_proof, {}

    if duration is not None and selection_only():
        budget = duration
        if not (device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes')):
            budget = max(duration, compose(cal, domains, grid, 0., None, totals=totals)[0])
        local = run_local(budget)
        return domains, budget if local is None else max(budget, local), local_proof, {}

    local = run_local()
    cost, proof = compose(cal, domains, grid, local, windows, totals=totals)
    if duration is None:
        proof['source_device_replay'] = dict(device, mode='independent_port_envelope')
        return domains, cost, local_proof, proof
    if feed is not None:
        proof['strided_read_feed'] = feed
    proof['source_device_replay'] = device
    proof['source_device_replay_ticks'] = duration
    if device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes'):
        proof['pre_forwarding_grid_memory_service_ticks'] = proof['grid_memory_service_ticks']
        proof['grid_memory_service_ticks'] = device['device_port_work']
        cost = local
    if replace_cold:
        proof['pre_response_cold_local_ticks'] = local
        return domains, duration, local_proof, proof
    return domains, max(cost, duration), local_proof, proof
