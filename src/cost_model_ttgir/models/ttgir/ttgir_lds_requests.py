"""Issue and service of independent gfx936 LDS packets in one fenced phase."""
from collections import defaultdict
from dataclasses import dataclass

from .ttgir_issue_scope import assign_work


def issuing_waves(geometry, warps):
    rows = geometry.get('waves')
    if rows is not None:
        return tuple(i for i, row in enumerate(rows) if row.get('active_lanes', 0) > 0)
    lanes = geometry.get('lds_lane_offsets')
    if lanes is None:
        return tuple(range(warps))
    return tuple(w for w in range(warps) if any(row.get('active', True) for row in lanes[w*64:(w+1)*64]))


@dataclass(frozen=True)
class BankBurst:
    opcode: str
    width: int
    factor: int
    owners: tuple
    phases: tuple = ()


def packet_profiles(hw, opcode, width, geometry):
    proof = hw.cal.phase_conflict(opcode, geometry)
    phases = proof.get('phase_degrees_per_wave', ())
    owners = issuing_waves(geometry, hw.p.warps)
    if not owners:
        return (), proof
    if phases and len(phases) > max(owners) and hasattr(hw.cal, 'source_lds_price'):
        groups = defaultdict(list)
        for wave in owners:
            groups[phases[wave]].append(wave)
        def factor(row):
            peak = max(1, max(row))
            return 1 << (peak - 1).bit_length()
        return tuple(BankBurst(opcode, width, factor(row), tuple(waves), row)
                     for row, waves in groups.items()), proof
    return (BankBurst(opcode, width, proof['factor'], owners),), proof


def append_packet(queue, packet, count=1):
    if queue and queue[-1][0] == packet:
        queue[-1] = packet, queue[-1][1] + count
    else:
        queue.append((packet, count))


def issue_bursts(hw, kind, bursts, notes='', *, measure_short_read=False):
    from .ttgir_hardware import Plan
    out = Plan()
    clocks = defaultdict(float)
    for burst, count in bursts:
        opcode, width, factor, owners, profile = burst.opcode, burst.width, burst.factor, burst.owners, burst.phases
        if not owners or not count:
            continue
        part = hw.primitive(opcode, kind, count, width, waves=len(owners), conflict=factor, bank_phases=profile,
                            notes=(notes + ' ' if notes else '') + 'TTGIR-proven wave packet; independent requests before next LDS fence.')
        assign_work(part, {wave: 1. for wave in owners})
        start = max((clocks[key] for key, work in part.wave_demand.items() if work), default=0.)
        latency = max(out.latency, start + part.latency)
        out.add(part, serial=False)
        out.latency = latency
        for key, work in part.wave_demand.items():
            clocks[key] = start + work
        out.geometry.append({'lds_request_burst': {'primitive': opcode, 'requests_per_wave': count,
                            'issuing_waves': list(owners), 'active_phase_degrees': profile,
                            'bank_conflict': factor, 'completion_paid_once': True}})
    if measure_short_read and kind == 'lds_load' and len(bursts) == 1 and hw.p.target == 'hip:gfx936':
        burst, count = bursts[0]
        if (burst.opcode == 'ds_read_b128' and burst.owners == tuple(range(hw.p.warps))
                and burst.phases and all(degree == burst.phases[0] for degree in burst.phases)):
            from .lds_broadcast_calibration import apply_conflict_free_b128_price, apply_conflicted_b128_price
            degree = burst.phases[0]
            if degree == 1:
                apply_conflict_free_b128_price(hw.cal, out, hw.p.warps, count)
            elif degree in (2, 4, 8):
                apply_conflicted_b128_price(hw.cal, out, degree, hw.p.warps, count)
    out._issue_scope_ready = True
    return out


def independent_phase(hardware, requests):
    """Price all independent scratch requests before their next fence."""
    from .ttgir_hardware import Plan
    pending = defaultdict(list)
    notes = {}
    out = Plan()
    geometry_records = []
    for request in requests:
        if len(request.lookups) != 1 or request.unknown:
            out.add(request)
            continue
        row = request.lookups[0]
        geometry = next((g for g in request.geometry if 'lds_lane_offsets' in g or 'waves' in g), {})
        width = geometry.get('width', geometry.get('vector_bytes', 4))
        bursts, _ = packet_profiles(hardware, row['primitive'], width, geometry)
        notes.setdefault(row['kind'], row.get('notes', ''))
        for burst in bursts:
            append_packet(pending[row['kind']], burst, row['inferred_instructions_per_wave'])
        geometry_records.extend(request.geometry)
    for kind, bursts in pending.items():
        out.add(issue_bursts(hardware, kind, bursts, notes[kind]))
    out.geometry.extend(geometry_records)
    out._issue_scope_ready = True
    return out
