"""TTGIR witnesses of early DS returns consumed by HCU matrix fragments.

Only accept directly fed, full 16x16x16 BF16 instructions and exact wave
ownership. The original bank and issue reservations of each DS burst stay
whole. A read prefix exposes an additional RAW clock, never another charge or
a release of the LDS allocation. No native instruction order is an input.
"""
from dataclasses import replace
from functools import lru_cache
import math

from .algebra import Flow, Loop, Work


@lru_cache(maxsize=512)
def _fragments(layout, registers, vector_mask, wave_count, non_k, tile_reps, k_reps, axis_waves):
    """One prefix per logical instruction fragment, across all CTA waves.

    Prove every wave's 16x16 input coordinates and which physical packet
    contains each. A packet that supplies multiple fragments appears in
    each consumer's prefix. Empty, partial and non-rectangular tiles fail.
    """
    if not registers or len(registers) > 64:
        return None
    if layout.extent('warp') != wave_count or layout.extent('lane') != 64:
        return None
    if len(registers) * (1 << vector_mask.bit_count()) * wave_count > 512:
        return None
    k_axis = 1 - non_k
    across = layout.shape[non_k]
    if across != 16 * axis_waves * tile_reps or layout.shape[k_axis] != 16 * k_reps:
        return None
    if any(any(axis) for axis in layout.bases[3]):
        return None
    positions = {(t, k): 0 for t in range(tile_reps) for k in range(k_reps)}
    offsets = set()
    subregs = [0]
    for i in range(layout.extent('register').bit_length() - 1):
        if vector_mask & (1 << i):
            subregs.extend(r | (1 << i) for r in tuple(subregs))
    expected = (1 << 256) - 1
    for w in range(wave_count):
        base = layout.apply(0, 0, w)
        if base[k_axis] or base[non_k] % 16 or base[non_k] >= 16 * axis_waves:
            return None
        wave_tile = base[non_k] // 16
        offsets.add(wave_tile)
        coverage = dict.fromkeys(positions, 0)
        for position, reg in enumerate(registers, 1):
            if reg & vector_mask:
                return None
            for lane in range(64):
                for j in subregs:
                    c = layout.apply(reg | j, lane, w)
                    part, lane_coord = divmod(c[non_k], 16)
                    k, k_coord = divmod(c[k_axis], 16)
                    t, owner = divmod(part, axis_waves)
                    key = (t, k)
                    if owner != wave_tile or key not in coverage:
                        return None
                    coverage[key] |= 1 << (16 * lane_coord + k_coord)
                    positions[key] = max(positions[key], position)
        if any(value != expected for value in coverage.values()):
            return None
    return tuple(sorted(positions.items())) if len(offsets) == axis_waves else None


def _read_frontier(hw, work, mapping, prefix_plan, normalized, *, scratch_phase=False):
    """Bounds from the measured issue/RAW and bank-work prefixes."""
    if not work.lds_completion_tail or work.barrier or work.writes or len(work.outputs) != 1:
        return None
    if scratch_phase:
        # A proved final read of a single-wave, single-tile conversion.
        # The original preceding store-to-read phase edge is unchanged.
        if (work.memory or not work.source_lowering or
                work.source_lowering[0].opcode != 'ttg.convert_layout' or hw.p.warps != 1):
            return None
    elif not work.reads or not getattr(work.memory, 'storage', '').startswith('shared:'):
        return None
    n = len(prefix_plan.registers)
    token = ('ds-result', work.source_operation)
    marks = {}
    clocks = []
    full_issue = work.issue if work.issue is not None else work.services
    lds_total = full_issue.get('LDS_MEMORY', 0.) + work.lds_completion_tail
    raw_total = max(work.latency, max((amount for key, amount in full_issue.items()
                                    if key in ('LGKM', 'SALU', 'VALU')), default=0.))
    from ..models.ttgir.ttgir_lds_requests import issue_bursts
    for count in sorted(set(mapping.values())):
        if count == n:
            marks[count] = work.outputs[0]
            continue
        part = issue_bursts(hw, 'lds_load', ((prefix_plan.burst, count),))
        issue = normalized(hw, part, hw.p.warps, True)
        bank = issue.get('LDS_MEMORY', 0.)
        raw = max(part.latency, max((t for k, t in issue.items() if k in ('LGKM', 'SALU', 'VALU')), default=0.))
        end = bank + (part.lds_completion_tail or 0.)
        if (part.unknown or not bank or raw > raw_total + 1e-9 or end > lds_total + 1e-9 or
                clocks and (raw < clocks[-1][1] or end < clocks[-1][2])):
            return None
        marks[count] = (token, count)
        clocks.append((marks[count], raw, end))
    return replace(work, lds_results=tuple(clocks)), {key: marks[count] for key, count in mapping.items()}


def _mode(hw, work):
    op, plan = work.source_lowering
    if op.opcode != 'tt.dot' or len(op.operands) != 3 or len(op.results) != 1 or len(plan.lookups) != 1:
        return None
    a, b, c = op.operands
    result = op.results[0]
    if (a.typ.element != 'bf16' or b.typ.element != 'bf16' or c.typ != result.typ or
            result.typ.element != 'f32' or any(len(v.typ.shape) != 2 for v in (a, b, result))):
        return None
    fields = hw.p.layouts.fields(result.typ.layout)
    if (fields.get('version') != 3 or fields.get('mmacLayout') != 1 or fields.get('isTransposed') is not False or
            fields.get('instrShape') != [16, 16, 16] or any(x != 1 for x in fields.get('tilesPerWarp', (1, 1)))):
        return None
    warps = fields.get('warpsPerCTA')
    if not warps or len(warps) != 2 or any(w <= 0 for w in warps) or math.prod(warps) != hw.p.warps:
        return None
    m, n = result.typ.shape
    k = a.typ.shape[1]
    if (a.typ.shape[0] != m or b.typ.shape != (k, n) or m % (16 * warps[0]) or n % (16 * warps[1]) or
            k % 16 or not 16 < k <= 256):
        return None
    metadata = (m // (16 * warps[0]), n // (16 * warps[1]), k // 16)
    row = plan.lookups[0]
    if row['primitive'] != 'v_mmac_f32_16x16x16_bf16' or row['inferred_instructions_per_wave'] != math.prod(metadata):
        return None
    for i, v in enumerate((a, b)):
        fields = hw.p.layouts.fields(v.typ.layout)
        if (fields.get('opIdx') != i or fields.get('kWidth') != 4 or
                hw.p.layouts.raw(fields.get('parent')) != hw.p.layouts.raw(result.typ.layout)):
            return None
    return op, row['primitive'], warps, metadata


def expose_frontiers(hw, nodes, evidence, replay_work, normalized):
    """Only lower local-load → matrix pairs in the same proved control scope."""
    reads = {}
    replaced = {}
    for node in nodes:
        if isinstance(node, Loop):
            body = expose_frontiers(hw, node.body, evidence, replay_work, normalized)
            replaced[id(node)] = (replace(node, body=body),)
            continue
        if isinstance(node, Flow):
            blocks = tuple((lbl, expose_frontiers(hw, body, evidence, replay_work, normalized), ps)
                           for lbl, body, ps in node.blocks)
            replaced[id(node)] = (Flow(blocks),)
            continue
        entry = node.source_lowering
        if entry is None:
            continue
        op, plan = entry
        if op.opcode == 'ttg.local_load' and plan.lds_packet_stream is not None:
            reads[op.results[0].uid] = node
            continue
        if op.opcode != 'tt.dot' or len(op.operands) != 3:
            continue
        parents = [reads.get(v.uid) for v in op.operands[:2]]
        if any(parent is None or id(parent) in replaced for parent in parents):
            continue
        mode = _mode(hw, node)
        if mode is None:
            continue
        _, primitive, warps, (mt, nt, kt) = mode
        frontiers = []
        for i, (value, parent, tiles) in enumerate(zip(op.operands, parents, (mt, nt))):
            stream = parent.source_lowering[1].lds_packet_stream
            mapping = _fragments(hw.layout(value.typ), stream.registers, stream.vector_mask,
                                 hw.p.warps, i, tiles, kt, warps[i])
            if mapping is None:
                break
            result = _read_frontier(hw, parent, dict(mapping), stream, normalized)
            if result is None:
                break
            frontiers.append(result)
        if len(frontiers) != 2 or not any(p.lds_results for p, _ in frontiers):
            continue
        part = hw.primitive(primitive, 'matrix', 1)
        if part.unknown:
            continue
        for parent, (qualified, _) in zip(parents, frontiers):
            replaced[id(parent)] = (qualified,)
        a, b = [keys for _, keys in frontiers]
        previous = {(m, n): op.operands[2].uid for m in range(mt) for n in range(nt)}
        instructions = []
        # Distinct accumulator tiles do not depend on each other. Interleave
        # them in a K-major issue witness, allowing an earlier returned prefix
        # to feed an MMAC while later DS packets still own the bank port.
        for k in range(kt):
            for m, n in previous:
                ix = ('matrix-acc', op.uid, m, n, k)
                inputs = (a[m, k], b[n, k], previous[m, n])
                instructions.append(replay_work(hw, op, part, inputs, (ix,)))
                previous[m, n] = ix
        instructions.append(Work(0., inputs=tuple(previous.values()), outputs=node.outputs,
                                 source=node.source, source_operation=node.source_operation))
        replaced[id(node)] = tuple(instructions)
        evidence.append({'dot_line': node.source, 'read_lines': [p.source for p in parents],
                         'independent_accumulator_tiles_per_wave': mt * nt,
                         'k_fragments': kt, 'ds_prefix_results': sum(len(p.lds_results) for p, _ in frontiers)})
    return [entry for node in nodes for entry in replaced.get(id(node), (node,))]
