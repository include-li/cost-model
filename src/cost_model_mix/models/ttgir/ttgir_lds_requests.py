"""Independent LDS request phases with their actual issuing wave owners.

Publication, reuse fences and value recurrences are caller boundaries. Requests
inside one phase share an issue/drain burst, rather than each waiting for the
previous request's completion. No address geometry is rescanned here.
"""
from collections import defaultdict

from .ttgir_issue_scope import assign_work


def issuing_waves(geometry, warps):
    rows = geometry.get('waves')
    if rows is not None:
        return tuple(i for i, row in enumerate(rows) if row.get('active_lanes', 0) > 0)
    lanes = geometry.get('lds_lane_offsets')
    if lanes is None:
        return tuple(range(warps))
    return tuple(w for w in range(warps) if any(row.get('active', True) for row in lanes[w*64:(w+1)*64]))


def independent_phase(hardware, requests):
    """Price contiguous equal opcode/phase/owner bursts, retaining every row."""
    from .ttgir_hardware import Plan
    bursts = []
    for request in requests:
        if len(request.lookups) != 1 or request.unknown:
            # An unsupported request must remain visible and unpriced.
            bursts.append((None, [request]))
            continue
        row = request.lookups[0]
        geometry = next((g for g in request.geometry if 'lds_lane_offsets' in g or 'waves' in g), {})
        owners = issuing_waves(geometry, hardware.p.warps)
        if not owners:
            continue
        conflict = geometry.get('bank_conflict', geometry.get('lds_phase', {})).get('factor', 1)
        width = geometry.get('width', geometry.get('vector_bytes', 4))
        key = row['primitive'], row['kind'], width, conflict, owners
        if bursts and bursts[-1][0] == key:
            bursts[-1][1].append(request)
        else:
            bursts.append((key, [request]))
    out = Plan()
    clocks = defaultdict(float)
    for key, members in bursts:
        if key is None:
            for member in members:
                out.add(member)
            continue
        opcode, kind, width, conflict, owners = key
        count = sum(row['inferred_instructions_per_wave'] for member in members for row in member.lookups)
        part = hardware.primitive(opcode, kind, count, width, waves=len(owners), conflict=conflict,
                                  notes=members[0].lookups[0].get('notes', '') + ' Independent requests before the next phase fence.')
        assign_work(part, {wave: 1. for wave in owners})
        part._issue_scope_ready = True
        start = max((clocks[key] for key,work in part.wave_demand.items() if work), default=0.)
        out.latency = max(out.latency, start + part.latency)
        for key,work in part.wave_demand.items():clocks[key] = start + work
        latency = out.latency
        out.add(part, serial=False)
        out.latency = latency
        for member in members:
            out.geometry.extend(member.geometry)
        out.geometry.append({'independent_lds_phase': {'primitive': opcode, 'requests_per_wave': count,
                            'issuing_waves': list(owners), 'completion_paid_once': True}})
    return out
