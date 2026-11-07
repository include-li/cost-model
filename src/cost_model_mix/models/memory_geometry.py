"""Shared exact wave/phase geometry; IR-specific symbolic values stay outside."""
from collections import defaultdict


def wave_geometry(offsets, active_lanes, width, wave_size, line_size, normalize):
    waves = []
    for start in range(0, len(offsets), wave_size):
        groups = defaultdict(set)
        phases = [defaultdict(set) for _ in range(0, wave_size, 32)]
        missing = [0] * len(phases)
        active = unknown = 0
        minimum = None
        block = offsets[start:start + wave_size]
        enabled = active_lanes[start:start + wave_size]
        for lane, off in enumerate(block):
            value = normalize(off) if off is not None else None
            if value is not None:
                minimum = value.const if minimum is None else min(minimum, value.const)
            if lane >= len(enabled) or not enabled[lane]: continue
            active += 1
            half = lane // 32
            if value is None:
                unknown += 1
                missing[half] += 1
                continue
            first, last = value.const // line_size, (value.const + width - 1) // line_size
            groups[value.terms].add(first)
            phases[half][value.terms].add(first)
            if last != first:
                groups[value.terms].add(last)
                phases[half][value.terms].add(last)
        lines = sum(len(rows) for rows in groups.values()) + unknown
        phase_lines = sum(sum(len(rows) for rows in phase.values()) + count
                          for phase, count in zip(phases, missing))
        if wave_size % 32:
            # Preserve the established custom-wave API's 32-lane phase slices.
            # HCU wave64 uses the single pass above.
            phase_lines = 0
            for half in range(0, wave_size, 32):
                phase = defaultdict(set)
                count = 0
                for off, on in zip(offsets[start + half:start + half + 32],
                                   active_lanes[start + half:start + half + 32]):
                    if not on: continue
                    if off is None:
                        count += 1
                        continue
                    value = normalize(off)
                    for byte in (value.const, value.const + width - 1):
                        phase[value.terms].add(byte // line_size)
                phase_lines += sum(len(rows) for rows in phase.values()) + count
        waves.append({'active_lanes': active, 'lines': lines, 'phase32_lines': phase_lines,
                      'groups': len(groups), 'unknown_lanes': unknown,
                      'offset_min': minimum if minimum is not None else 0})
    return waves
