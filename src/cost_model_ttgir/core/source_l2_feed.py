"""Bind complete-wave L2 request work without predicting a cache hit."""

from ..models.memory_service import full_width_packets
from ..models.ttgir.memory_access import default_cache


_OPCODES = {2: 'buffer_load_ushort', 4: 'buffer_load_dword',
            8: 'buffer_load_dwordx2', 16: 'buffer_load_dwordx4'}


def buffer_l2_feed_ticks(hw, op, plan):
    """Per-packet feed service for a proved raw, fully coalesced wave group.

    The output is independent of first-touch byte quotas and only becomes
    work if chronological replay subsequently routes a packet to L2. A
    masked, unbound, partial-wave or different-policy packet is not the
    measured full-wave stream scene. Do not infer a shorter return latency.
    """
    prices = getattr(hw.cal, 'buffer_l2_wave_feed_ticks', {})
    if (not prices or op.opcode != 'hcug.buffer_load' or hw.p.target != 'hip:gfx936'
            or hw.p.wave_size != 64 or not default_cache(op) or not plan.issue_packets):
        return ()
    geometry = {row['register_group']: row for row in plan.geometry if 'register_group' in row and 'waves' in row}
    result = []
    for packet in plan.issue_packets:
        ticks = 0.
        width = packet.get('width')
        rate = prices.get(width)
        row = geometry.get(packet['register_group'])
        if rate and row is not None and not row.get('unknown_control') and row.get('address_ranges_complete'):
            waves = row['waves']
            loads = [price for price in packet['plan'].lookups if price['kind'] == 'vmem_load']
            if (len(waves) == hw.p.warps and len(loads) == 1
                    and loads[0]['primitive'] == _OPCODES[width]
                    and loads[0]['inferred_instructions_per_wave'] == 1
                    and loads[0]['issued_waves'] == len(waves)
                    and all(w.get('groups') == 1 for w in waves)
                    and full_width_packets(waves, 64, width, len(waves))):
                ticks = rate * len(waves)
        result.append(ticks)
    return tuple(result) if any(result) else ()
