"""One TTGIR launch pricing rule, independent of optional rate evidence."""
import math

from .calendar import replay
from .source_device_packets import device_stream, expose_packets
from .source_grid import compose, resident_capacity
from .source_stream_feed import apply_feed


def price_launch(cal, domains, grid, units, resident, windows, *, allow_feed=True, placement=None):
    """Return the effective domain work, cost, and the two clock witnesses.

    The resident-footprint case describes aggregate L2 traffic only. It has
    no proof of per-CTA fill arrivals. Other launches attempt a joint replay
    even when the whole grid fits in the first set of resident slots.
    """
    blocks = math.prod(grid)
    blocks_per_cu = math.ceil(blocks / units)
    def compute_unit_clock(work):
        expanded, packets = expose_packets(work)
        ticks, details = replay(expanded, blocks_per_cu, resident, expose_loops=True, placement=placement)
        return ticks, dict(details, **packets)

    local, local_proof = compute_unit_clock(domains)
    cost, proof = compose(cal, domains, grid, local, windows)
    if 'resident_read_model' in proof:
        proof['source_device_replay'] = {'mode': 'resident_window_envelope', 'reason': 'no per-CTA fill chronology'}
        return domains, cost, local_proof, proof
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
        cost, proof = compose(cal, domains, grid, local, windows=None)
        proof['strided_read_feed'] = feed
    proof['source_device_replay'] = device
    proof['source_device_replay_ticks'] = duration
    if device.get('forwarded_load_bytes') or device.get('stationary_read_l2_bytes'):
        proof['pre_forwarding_grid_memory_service_ticks'] = proof['grid_memory_service_ticks']
        proof['grid_memory_service_ticks'] = device['device_port_work']
        cost = local
    return domains, max(cost, duration), local_proof, proof
