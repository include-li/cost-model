"""Streaming VMEM/LDS packet → BF16 widen → optional square → reduction.

Each scalar conversion waits for its source register's load packet, and each
locally folded output waits for just its own inputs. The original wave shuffle,
CTA LDS scratch exchange, and publication barriers are still downstream of
the complete local partial set. Everything remains grouped on fallback.
"""
from collections import defaultdict
from dataclasses import replace
import math

from .algebra import Flow, Loop, Work, proved_expansion
from .source_frontiers import register_packet_frontier


def _widen(hw, cast, groups, replay_work):
    op, plan = cast.source_lowering
    if (len(op.operands) != 1 or len(op.results) != 1 or
            op.operands[0].typ.element != 'bf16' or op.results[0].typ.element != 'f32' or
            op.results[0].typ.layout != op.operands[0].typ.layout or
            op.results[0].typ.shape != op.operands[0].typ.shape or
            len(plan.lookups) != 1 or plan.lookups[0]['primitive'] != 'v_lshlrev_b32'):
        return None
    layout = hw.layout(op.operands[0].typ)
    register_cap = layout.extent('register')
    if layout.free_bits('register') or register_cap > 64 or layout.extent('warp') != hw.p.warps:
        return None
    cast_row = plan.lookups[0]
    if cast_row['issued_waves'] != hw.p.warps or cast_row['inferred_instructions_per_wave'] != register_cap:
        return None
    steps = []
    reg_to_packet = {}
    for group, raw in groups:
        if not group or any(reg >= register_cap or reg in reg_to_packet for reg in group):
            return None
        sub = hw.primitive('v_lshlrev_b32', 'valu', len(group))
        if sub.unknown:
            return None
        token = ('widen-registers', op.uid, group[0])
        steps.append(replay_work(hw, op, sub, (raw,), (token,)))
        reg_to_packet.update(dict.fromkeys(group, token))
    if len(reg_to_packet) != register_cap:
        return None
    steps.append(Work(0., inputs=tuple(w.outputs[0] for w in steps), outputs=cast.outputs, source=cast.source))
    return tuple(steps), reg_to_packet


def _extend(hw, cast, reader, replay_work, normalized):
    if len(reader.outputs) != 1 or cast.inputs != reader.outputs:
        return None
    frontier = register_packet_frontier(hw, reader, normalized)
    if frontier is None:
        return None
    modified, groups = frontier
    steps = _widen(hw, cast, groups, replay_work)
    return (*steps, modified, tuple(raw for _, raw in groups)) if steps is not None else None


def _square(hw, work, widened, replay_work):
    """A single, exactly priced v_mul_f32 per live local register."""
    op, plan = work.source_lowering
    if (op.opcode != 'arith.mulf' or len(op.operands) != 2 or len(op.results) != 1
            or op.operands[0].uid != op.operands[1].uid
            or op.results[0].typ != op.operands[0].typ or op.results[0].typ.element != 'f32'
            or len(plan.lookups) != 1):
        return None
    row, = plan.lookups
    if (row['primitive'] != 'v_mul_f32' or row['issued_waves'] != hw.p.warps
            or row['inferred_instructions_per_wave'] != len(widened)):
        return None
    groups = defaultdict(list)
    for reg, token in sorted(widened.items()):
        groups[token].append(reg)
    steps, squared = [], {}
    for source, registers in groups.items():
        target = ('squared-registers', op.uid, registers[0])
        sub = hw.primitive('v_mul_f32', 'valu', len(registers))
        if sub.unknown:
            return None
        steps.append(replay_work(hw, op, sub, (source,), (target,)))
        squared.update(dict.fromkeys(registers, target))
    steps.append(Work(0., inputs=tuple(step.outputs[0] for step in steps), outputs=work.outputs, source=work.source))
    expansion = proved_expansion(work, steps, 'register_square', frontier_inputs=groups)
    return (expansion, squared) if expansion is not None else None


def _locally_reduced(hw, reduction, packets, replay_work):
    op, plan = reduction.source_lowering
    if plan.register_reduce_suffix is None or len(op.operands) != 1 or len(op.results) != 1:
        return None
    warp, axis, size, outputs = plan.register_reduce_suffix
    layout = hw.layout(op.operands[0].typ)
    # Bound expanded ALU events by the exact number of fold edges,
    # not by the length of a loop-carried sum. A 64-point single-lane
    # chain needs only 63 additions, comparable to 8 independent chains.
    if (len(layout.shape) not in (1, 2) or any(n < 1 or n & (n - 1) for n in layout.shape) or
            size <= 1 or outputs * (size - 1) > 64):
        return None
    # A basis may not permute both dimensions. The per-thread output then
    # folds just the register-axis values in unpackLLElements order, at
    # any lane and wave. Each vector group belongs to the same warp set.
    if any(sum(bool(x) for x in basis) > 1 for dim in layout.bases for basis in dim):
        return None
    groups = defaultdict(list)
    for r in sorted(packets):
        coord = layout.apply(r, 0, 0)
        groups[coord[:axis] + coord[axis + 1:]].append(r)
    if len(groups) != outputs or any(len(r) != size for r in groups.values()):
        return None
    if any(len({layout.apply(r, 0, 0)[axis] for r in regs}) != size for regs in groups.values()):
        return None
    if (len(packets) != outputs * size or layout.unique_extent('register') != len(packets) or
            any(any(b) for b in layout.bases[3])):
        return None
    one = hw.primitive('v_add_f32', 'valu', 1)
    parts = []
    current = {key: packets[regs[0]] for key, regs in groups.items()}
    for j in range(1, size):
        for key, values in groups.items():
            result = ('reduction-register-partial', op.uid, key, j)
            parts.append(replay_work(hw, op, one, (current[key], packets[values[j]]), (result,)))
            current[key] = result
    parts.append(replay_work(hw, op, warp, tuple(current.values()), reduction.outputs))
    return tuple(parts)


def one_wave_repack(hw, work):
    """A zero-work f32 reshape keeps the physical unpacked tuple in order.

    HCU ViewOpToLLVM checks isExpensiveView (same free-variable masks
    and equal slot count) before repacking the original LLVM values.
    Coordinate equality is not required for this hardware readiness
    proof. Restrict it to a one-wave feed to a local FP32 fold; it is
    not an address proof, a rule for multi-wave scratch, or an ALU cost.
    """
    if hw.p.warps != 1 or work.services or work.latency or work.memory or work.device_expansion:
        return None
    op, _ = work.source_lowering
    if (op.opcode != 'tt.reshape' or len(op.operands)!=1 or len(op.results)!=1
            or work.inputs!=(op.operands[0].uid,) or work.outputs!=(op.results[0].uid,)):
        return None
    a,b = op.operands[0].typ,op.results[0].typ
    if a.element!='f32' or b.element!='f32' or not a.shape or not b.shape or math.prod(a.shape)!=math.prod(b.shape):
        return None
    src,dst=hw.layout(a),hw.layout(b)
    if (src.extent('register')>64 or src.extent('block')!=1 or dst.extent('block')!=1
            or src.extent('warp')!=1 or dst.extent('warp')!=1
            or any(src.extent(k)!=dst.extent(k) or src.free_bits(k)!=dst.free_bits(k)
                   for k in ('register','lane','warp','block'))):
        return None
    return tuple(range(src.extent('register')))


def expose_register_reductions(hw, nodes, evidence, replay_work, normalized):
    """Rewrite within one acyclic scope at a time; never cross a loop latch."""
    definitions = {}
    aliases = {}
    for n in nodes:
        if isinstance(n, Loop):
            aliases[id(n)] = replace(n, body=expose_register_reductions(hw, n.body, evidence, replay_work, normalized))
            definitions.clear()
            continue
        if isinstance(n, Flow):
            aliases[id(n)] = replace(n, blocks=tuple((name, expose_register_reductions(hw, body, evidence, replay_work, normalized), parents)
                                                    for name, body, parents in n.blocks))
            definitions.clear()
            continue
        if n.barrier or n.gate or n.in_order or n.waits:
            definitions.clear()
            continue
        if n.source_lowering:
            op, plan = n.source_lowering
            if (len(n.outputs) == 1 and (op.opcode in ('arith.extf', 'arith.mulf', 'tt.reshape') or
                    op.opcode in ('hcug.buffer_load', 'tt.load') and n.device_expansion is not None or
                    op.opcode == 'ttg.convert_layout' and plan.lds_packet_stream is not None)):
                definitions[n.outputs[0]] = n
            if op.opcode != 'tt.reduce' or len(n.inputs) != 1 or plan.register_reduce_suffix is None:
                continue
            convert = definitions.get(n.inputs[0])
            repack=None
            if convert is not None and convert.source_lowering[0].opcode=='tt.reshape':
                slots=one_wave_repack(hw,convert)
                if slots is None:
                    continue
                repack=convert
                convert=definitions.get(repack.inputs[0])
            square = None
            if convert is not None and convert.source_lowering[0].opcode == 'arith.mulf':
                square = convert
                if len(square.inputs) != 2 or square.inputs[0] != square.inputs[1]:
                    continue
                convert = definitions.get(square.inputs[0])
            if convert is None or convert.source_lowering[0].opcode != 'arith.extf' or len(convert.inputs) != 1:
                continue
            load = definitions.get(convert.inputs[0])
            if load is None:
                continue
            result = _extend(hw, convert, load, replay_work, normalized)
            if result is None:
                continue
            stages, packets, qualified, raw = result
            square_expansion = None
            if square is not None:
                squared = _square(hw, square, packets, replay_work)
                if squared is None:
                    continue
                square_expansion, packets = squared
            if repack is not None:
                if len(packets)!=len(slots) or any(slot not in packets for slot in slots):
                    continue
                packets={r:packets[slot] for r,slot in enumerate(slots)}
            reduction = _locally_reduced(hw, n, packets, replay_work)
            if not reduction:
                continue
            cast_expansion = proved_expansion(convert, stages, 'register_widen', frontier_inputs=raw)
            fold_expansion = proved_expansion(n, reduction, 'register_reduce', frontier_inputs=packets.values())
            read_expansion = proved_expansion(load, (qualified,), 'lds_prefix') if qualified is not None else None
            if cast_expansion is None or fold_expansion is None or qualified is not None and read_expansion is None:
                continue
            if read_expansion is not None:
                aliases[id(load)] = replace(load, device_expansion=read_expansion)
            aliases[id(convert)] = replace(convert, device_expansion=cast_expansion)
            if square_expansion is not None:
                aliases[id(square)] = replace(square, device_expansion=square_expansion)
            aliases[id(n)] = replace(n, device_expansion=fold_expansion)
            evidence.append({'load_line': load.source, 'load_kind': 'LDS' if qualified is not None else 'VMEM',
                             'widen_line': convert.source, 'reduction_line': n.source,
                             'repack_line': repack.source if repack is not None else None,
                             'widen_packets': len(stages) - 1, 'register_fold_steps': len(reduction) - 1,
                             'square_line': square.source if square is not None else None})
    return [aliases.get(id(n), n) for n in nodes]
