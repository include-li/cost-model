"""Streaming VMEM packet → BF16 widen → row-local reduction dependency.

Each scalar conversion waits for its source register's load packet, and each
locally folded output waits for just its own inputs. The original wave shuffle,
CTA LDS scratch exchange, and publication barriers are still downstream of
the complete local partial set. Everything remains grouped on fallback.
"""
from collections import defaultdict
from dataclasses import replace
import math

from .algebra import Work
from .source_device_packets import packet_proof


def _extend(hw, cast, reader, replay_work):
    load, mem_plan = reader.source_lowering
    op, plan = cast.source_lowering
    if (not reader.device_packets or len(reader.outputs) != 1 or cast.inputs != reader.outputs or
            op.operands[0].typ.element != 'bf16' or op.results[0].typ.element != 'f32' or
            op.results[0].typ.layout != op.operands[0].typ.layout or
            op.results[0].typ.shape != op.operands[0].typ.shape or
            len(plan.lookups) != 1 or plan.lookups[0]['primitive'] != 'v_lshlrev_b32'):
        return None
    quotas = packet_proof(mem_plan)
    if quotas is None or len(reader.device_packets) != len(quotas) + 1:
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
    for index, (packet, part) in enumerate(zip(mem_plan.issue_packets, reader.device_packets)):
        r, n = packet['register_group'], packet['vector_elements']
        if not n or len(part.outputs) != 1 or part.outputs[0] != ('device-packet', load.uid, index):
            return None
        group = tuple(range(r, r + n))
        if any(reg >= register_cap or reg in reg_to_packet for reg in group):
            return None
        sub = hw.primitive('v_lshlrev_b32', 'valu', n)
        if sub.unknown:
            return None
        token = ('widen-registers', op.uid, r)
        steps.append(replay_work(hw, op, sub, part.outputs, (token,)))
        reg_to_packet.update(dict.fromkeys(group, token))
    if len(reg_to_packet) != register_cap:
        return None
    steps.append(Work(0., inputs=tuple(w.outputs[0] for w in steps), outputs=cast.outputs, source=cast.source))
    return tuple(steps), reg_to_packet


def _locally_reduced(hw, reduction, packets, replay_work):
    op, plan = reduction.source_lowering
    if plan.register_reduce_suffix is None or len(op.operands) != 1 or len(op.results) != 1:
        return None
    warp, axis, size, outputs = plan.register_reduce_suffix
    layout = hw.layout(op.operands[0].typ)
    # Bound expanded ALU events by the exact number of fold edges,
    # not by the length of a loop-carried sum. A 64-point single-lane
    # chain needs only 63 additions, comparable to 8 independent chains.
    if (len(layout.shape) != 2 or any(n < 1 or n & (n - 1) for n in layout.shape) or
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
        groups[coord[1 - axis]].append(r)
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


def expose_register_reductions(hw, nodes, evidence, replay_work):
    """Do not use these acyclic packet replacements in opaque control scopes."""
    if any(not isinstance(node, Work) for node in nodes):
        return nodes
    definitions = {}
    aliases = {}
    for n in nodes:
        if n.source_lowering:
            op, plan = n.source_lowering
            if ((op.opcode in ('hcug.buffer_load', 'tt.load') and n.device_packets) or op.opcode == 'arith.extf') and len(n.outputs) == 1:
                definitions[n.outputs[0]] = n
            if op.opcode != 'tt.reduce' or len(n.inputs) != 1 or plan.register_reduce_suffix is None:
                continue
            convert = definitions.get(n.inputs[0])
            if convert is None or convert.source_lowering[0].opcode != 'arith.extf' or len(convert.inputs) != 1:
                continue
            load = definitions.get(convert.inputs[0])
            if load is None or not load.device_packets:
                continue
            result = _extend(hw, convert, load, replay_work)
            if result is None:
                continue
            stages, packets = result
            reduction = _locally_reduced(hw, n, packets, replay_work)
            if not reduction:
                continue
            aliases[id(convert)] = replace(convert, device_packets=stages)
            aliases[id(n)] = replace(n, device_packets=reduction)
            evidence.append({'load_line': load.source, 'widen_line': convert.source, 'reduction_line': n.source,
                             'widen_packets': len(stages) - 1, 'register_fold_steps': len(reduction) - 1})
    return [aliases.get(id(n), n) for n in nodes]
