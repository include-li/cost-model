"""A calibrated packed add witness for matching raw BF16 input pairs."""

from .source_reduce_frontier import paired_widen_add


def _groups(hw, load, plan, registers):
    if (load.opcode != 'hcug.buffer_load' or len(load.operands) not in (2, 3) or
            plan is None or plan.unknown or not plan.issue_packets):
        return None
    groups = []
    for packet in plan.issue_packets:
        start, count = packet['register_group'], packet['vector_elements']
        if not count or start % 2 or count % 2 or packet.get('retained_oob'):
            return None
        loads = [row for row in packet['plan'].lookups if row['kind'] == 'vmem_load']
        if (len(loads) != 1 or loads[0]['issued_waves'] != hw.p.warps or
                loads[0]['inferred_instructions_per_wave'] != 1 or
                loads[0]['primitive'] not in ('buffer_load_dword', 'buffer_load_dwordx2', 'buffer_load_dwordx4')):
            return None
        groups.append((start, count))
    if tuple(r for start, count in sorted(groups) for r in range(start, start + count)) != tuple(range(registers)):
        return None
    return tuple(sorted(groups))


def packed_add(hw, op, plan, load_plans):
    """Use a source-supported VectorCombine endpoint, not a native artifact.

    Both inputs must come from matching, complete dword-or-wide vector
    loads followed by BF16 bit widening. LLVM can keep each pair of these
    FP32 lanes in a vector fadd. No packed credit for separate narrow
    requests, unmatched extraction groups, scalar arithmetic, or matrix
    blocks (HCU ScalarizePackedFOps removes those packed fadds).
    """
    if (not load_plans or hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64 or
            not paired_widen_add(op) or len(op.results[0].typ.shape) != 1 or
            len(plan.lookups) != 1 or plan.unknown):
        return plan
    row, = plan.lookups
    if row['primitive'] != 'v_add_f32' or row['issued_waves'] != hw.p.warps:
        return plan
    layout = hw.layout(op.results[0].typ)
    registers = layout.extent('register')
    if (registers < 2 or layout.free_bits('register') or layout.contiguous_registers() < 2 or
            row['inferred_instructions_per_wave'] != registers):
        return plan
    groups = []
    loads = []
    for value in op.operands:
        narrow = value.producer.operands[0]
        load = narrow.producer
        if (hw.layout(narrow.typ) != layout or load.block != op.block or value.producer.block != op.block):
            return plan
        part = _groups(hw, load, load_plans.get(load.uid), registers)
        if part is None or (groups and groups[0] != part):
            return plan
        groups.append(part)
        loads.append(load)
    if loads[0] is loads[1] or any('dot' in item.opcode for item in hw.p.operations):
        return plan
    packed = hw.primitive('v_pk_add_f32', 'valu', registers // 2,
                          notes='Matched BF16 raw-load pair extraction; HCU LLVM VectorCombine FP32 add witness.')
    if (packed.unknown or len(packed.lookups) != 1 or
            not packed.lookups[0]['price']['source'].endswith('lane_local/lane_summary.csv:v_pk_add_f32')):
        return plan
    packed.geometry.append({'packed_f32_input_add': {'register_groups': groups[0], 'values_per_instruction': 2,
        'scope': 'same-lane f32 pairs; TTGIR VectorCombine witness, not observed ISA'}})
    return packed
