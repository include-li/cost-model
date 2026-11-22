"""One TTGIR launch pricing rule, independent of optional rate evidence."""
import math

from .calendar import replay
from .source_device_packets import device_stream, packet_variants, used_packets
from .source_grid import compose, resident_capacity
from .source_stream_feed import apply_feed


def price_launch(cal, domains, grid, units, resident, windows, *, allow_feed=True, placement=None):
    """Return the effective domain work, cost, and the two clock witnesses.

    A capacity bound is not a heat or arrival-order proof. Every launch
    attempts the same joint replay even when the grid fits in the first
    resident slots or its entire address window fits in L2.
    """
    blocks = math.prod(grid)
    blocks_per_cu = math.ceil(blocks / units)
    def compute_unit_clock(work):
        expanded, reduced, packets, retained = packet_variants(work)
        count = packets['source_packet_events']
        ticks, details = replay(expanded, blocks_per_cu, resident, expose_loops=True, placement=placement,
                                coarse_domains=work if count else None, without_wave_values=reduced)
        return ticks, dict(details, **used_packets(details, packets, retained))

    local, local_proof = compute_unit_clock(domains)
    cost, proof = compose(cal, domains, grid, local, windows)
    adjusted, feed = apply_feed(domains) if allow_feed else (domains, None)
    capacity = getattr(cal, 'vmem_store_reload_window', 0)
    read_capacity = resident_capacity(cal)
    reference = cal.memory_service_contract.bound(1, 'load', 'L2', 1) if capacity or read_capacity else None
    duration, device = device_stream(adjusted, blocks, units, resident,
                                      reuse_capacity=capacity, read_capacity=read_capacity,
                                      l2_rate=reference[1] if reference else 0.,
                                      placement=placement)
    if duration is None:
        # No substitute rate without a joint schedule. The same fallback
        # envelope and reason apply to matched and unmatched candidates.
        proof['source_device_replay'] = dict(device, mode='independent_port_envelope')
        return domains, cost, local_proof, proof
    if feed is not None:
        domains = adjusted
        local, local_proof = compute_unit_clock(domains)
        cost, proof = compose(cal, domains, grid, local, windows)
        proof['strided_read_feed'] = feed
    proof['source_device_replay'] = device
    proof['source_device_replay_ticks'] = duration
    if device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes'):
        proof['pre_forwarding_grid_memory_service_ticks'] = proof['grid_memory_service_ticks']
        proof['grid_memory_service_ticks'] = device['device_port_work']
        cost = local
    if (device.get('l2_response_retimed_reads') and device['mode'] == 'streaming_device_ports'
            and device['scheduled_ctas'] == blocks and not local_proof.get('opaque_control_scopes')
            and local_proof.get('mode') in ('single_cta', 'port_events')
            and local_proof.get('replay_graph_detail') == device.get('replay_graph_detail')
            and local_proof.get('expanded_iterations') == device.get('expanded_iterations')):
        # Exact joint replay already includes the CU clocks with the proved
        # responses. The standalone cold replay is not a lower bound on it.
        proof['pre_response_cold_local_ticks'] = local
        return domains, duration, local_proof, proof
    return domains, max(cost, duration), local_proof, proof
