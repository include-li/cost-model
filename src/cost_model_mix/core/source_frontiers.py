"""Expose LDS return prefixes without shortening the allocation or counter event."""
from dataclasses import replace


def lds_read_frontier(hw, work, mapping, prefix_plan, normalized, *, scratch_phase=False):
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


def register_packet_frontier(hw, reader, normalized):
    """Current-frame register indices and the packets that make them ready.

    Returns an optional replacement of the LDS producer and a sequence of
    (register indices, clock token). VMEM tokens are already in its expansion.
    The caller must prove ownership/coverage at the consumer separately.
    """
    if not reader.source_lowering or len(reader.outputs) != 1:
        return None
    producer, plan = reader.source_lowering
    stream = plan.lds_packet_stream
    if stream is not None and reader.device_expansion is None:
        positions = {reg: i for i, reg in enumerate(stream.registers, 1)}
        result = lds_read_frontier(hw, reader, positions, stream, normalized,
                                   scratch_phase=producer.opcode == 'ttg.convert_layout')
        if result is None or not result[0].lds_results:
            return None
        modified, raw = result
        subregs = [0]
        for bit in range(stream.vector_mask.bit_length()):
            if stream.vector_mask & (1 << bit):
                subregs.extend(r | (1 << bit) for r in tuple(subregs))
        return modified, tuple((tuple(reg | r for r in subregs), raw[reg]) for reg in stream.registers)

    from .source_device_packets import packet_proof
    quotas = packet_proof(plan)
    expansion = reader.device_expansion
    if quotas is None or expansion is None or expansion.kind != 'vmem_requests':
        return None
    if len(quotas) != len(plan.issue_packets):
        return None
    # The producer joins its packet completions in issue-packet order.
    tokens = expansion.nodes[-1].inputs
    if len(tokens) != len(plan.issue_packets):
        return None
    groups = []
    for packet, token in zip(plan.issue_packets, tokens):
        first, width = packet['register_group'], packet['vector_elements']
        if width <= 0:
            return None
        groups.append((tuple(range(first, first + width)), token))
    return None, tuple(groups)


def register_group_budget(groups):
    """Analysis limit for cross-operation register packet propagation."""
    return 2 <= len(groups) <= 4


def vmem_register_groups(hw, reader, normalized):
    """Map each proved VMEM register group to its exported ready token."""
    if reader.device_expansion is None or reader.device_expansion.kind != 'vmem_requests':
        return None
    frontier = register_packet_frontier(hw, reader, normalized)
    if frontier is None or frontier[0] is not None or not register_group_budget(frontier[1]):
        return None
    groups = dict(frontier[1])
    return groups if len(groups) == len(frontier[1]) else None
