"""Compile-visible FP32 register pairs originating in vectorized BF16 loads."""
import re

from .source_view_frontier import view_registers


def widening_source(hw, op):
    """Per-register CSE key for widening the same BF16 SSA input."""
    if op.opcode != 'arith.extf' or len(op.operands) != 1 or len(op.results) != 1:
        return None
    narrow, = op.operands
    wide, = op.results
    if (narrow.typ.element != 'bf16' or wide.typ.element != 'f32' or not narrow.typ.shape
            or (narrow.typ.shape, narrow.typ.layout) != (wide.typ.shape, wide.typ.layout)):
        return None
    view = narrow.producer
    if view is not None and view.opcode == 'tt.expand_dims' and len(view.operands) == 1:
        src, = view.operands
        # The singleton view must keep the complete unpacked LLVM tuple
        # in the original order, for all registers, lanes and waves.
        if view_registers(hw.layout(src.typ), hw.layout(narrow.typ), None) is not None:
            narrow = src
    return op.block, narrow.uid, repr(sorted(op.attrs.items()))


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


def loop_pairs(loop, terminal):
    """Map self-updates of an initially uniform FP32 loop-carried tensor.

    Uniform initialization can form the first pair without a lane exchange.
    Later iterations must consume the same SSA accumulator that this packed
    update yields. Other recurrences retain normal one-component accounting.
    """
    if terminal is None or loop.opcode != 'scf.for':
        return {}
    pairs = {}
    for arg, value in zip(loop.loop_arguments, terminal.operands):
        typ = arg.typ
        initial = arg.initial
        producer = initial.producer if initial is not None else None
        if (producer is not None and producer.opcode == 'arith.constant'
                and typ.shape and typ.element == 'f32' and typ == value.typ == initial.typ
                and re.fullmatch(r'dense<[-+0-9.eE]+>', producer.attrs.get('literal', ''))):
            pairs[value.uid] = arg.uid
    return pairs


def _broadcast_projection(hw, source, result):
    """A broadcast may replicate source coordinates, not change pair owners."""
    if len(source.shape) != len(result.shape):
        return False
    if any(a != b and a != 1 for a, b in zip(source.shape, result.shape)):
        return False
    src, dst = hw.layout(source), hw.layout(result)
    return all(len(lhs) == len(rhs) and all(tuple(value if size != 1 else 0
        for size, value in zip(source.shape, y)) == x for x, y in zip(lhs, rhs))
        for lhs, rhs in zip(src.bases, dst.bases))


def _widened_input(hw, value, op, layout, registers, load_plans):
    producer = value.producer
    if producer is not None and producer.opcode == 'tt.broadcast':
        if len(producer.operands) != 1 or producer.block != op.block:
            return None
        source, = producer.operands
        if not _broadcast_projection(hw, source.typ, value.typ):
            return None
        value = source
        producer = value.producer
        layout = hw.layout(value.typ)
    if (producer is None or producer.opcode != 'arith.extf' or producer.block != op.block
            or value.typ.element != 'f32' or len(producer.operands) != 1):
        return None
    narrow, = producer.operands
    load = narrow.producer
    if (narrow.typ.element != 'bf16' or load is None or load.block != op.block
            or hw.layout(narrow.typ) != layout):
        return None
    groups = _groups(hw, load, load_plans.get(load.uid), registers)
    return (load.uid, groups) if groups is not None else None


def packed_arithmetic(hw, op, plan, load_plans, packed_values=None, recurrences=None):
    """Price opcode-shaped pairs only when both data arms preserve pairing.

    A paired operation can consume another such operation, a matched full
    vector BF16 widening (possibly broadcast over a non-register dimension),
    or, for an add, the exact accumulator it yields to the next iteration.
    The change only prices the issued opcode: SSA dependencies and the full
    loop result remain unchanged. This is a backend-form inference, not an
    observed candidate instruction or a promise of later register allocation.
    """
    codes = {'arith.addf': ('v_add_f32', 'v_pk_add_f32'),
             'arith.mulf': ('v_mul_f32', 'v_pk_mul_f32')}
    keys = codes.get(op.opcode)
    if (keys is None or not load_plans or hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64
            or len(op.operands) != 2 or len(op.results) != 1 or len(plan.lookups) != 1 or plan.unknown):
        return plan
    result, = op.results
    if not result.typ.shape or result.typ.element != 'f32' or any(v.typ != result.typ for v in op.operands):
        return plan
    row, = plan.lookups
    layout = hw.layout(result.typ)
    registers = layout.extent('register')
    if (registers < 2 or layout.free_bits('register') or layout.contiguous_registers() < 2
            or row['primitive'] != keys[0] or row['issued_waves'] != hw.p.warps
            or row['inferred_instructions_per_wave'] != registers):
        return plan
    witnessed, packed_arms = [], 0
    recur = (recurrences or {}).get(result.uid) if op.opcode == 'arith.addf' else None
    used_recur = False
    for value in op.operands:
        if value.uid in (packed_values or ()):
            packed_arms += 1
        elif value.uid == recur and not used_recur:
            used_recur = True
        else:
            witness = _widened_input(hw, value, op, layout, registers, load_plans)
            if witness is None:
                return plan
            witnessed.append(witness)
    if used_recur and not packed_arms:
        return plan
    if (len(witnessed) == 2 and (witnessed[0][0] == witnessed[1][0] or
                                witnessed[0][1] != witnessed[1][1])):
        return plan
    if any('dot' in item.opcode for item in hw.p.operations):
        return plan
    packed = hw.primitive(keys[1], 'valu', registers // 2,
                          notes='Complete BF16 load pairs following FP32 same-lane dataflow; HCU VectorCombine form.')
    if packed.unknown or len(packed.lookups) != 1:
        return plan
    price = packed.lookups[0]['price']
    if not (price['source'].endswith('lane_local/lane_summary.csv:' + keys[1]) or
            keys[1] == 'v_pk_mul_f32' and price['source'].endswith(':packed_fp32_multiply')):
        return plan
    packed.geometry.append({'packed_fp32': {'register_groups': [groups for _, groups in witnessed],
        'values_per_instruction': 2, 'existing_pair_inputs': packed_arms, 'loop_carried_pair': used_recur}})
    if packed_values is not None:
        packed_values.add(result.uid)
    return packed
