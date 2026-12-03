"""Pointwise consumers of already decoded homogeneous raw-register packets."""
from dataclasses import replace
import math

from ..models.ttgir.ttgir_lowering import serial_components
from .algebra import Flow, Loop, Work, proved_expansion, walk
from .source_circuits import expose_component_circuit, uniform_wave_issue
from .source_frontiers import vmem_register_groups
from .source_store_frontier import store_frontier


POINTWISE_REGISTERS = frozenset((
    'arith.extf', 'arith.truncf', 'arith.addf', 'arith.subf', 'arith.mulf', 'math.exp', 'math.exp2',
))

PACKET_POINTWISE = frozenset(('arith.extf', 'arith.cmpf', 'arith.mulf'))


def _layout_type(ty):
    return ty.shape, ty.layout


def _packet_partition(hw, ty, pieces):
    if not ty.shape:
        return None
    layout = hw.layout(ty)
    if layout.free_bits('register'):
        return None
    regs = layout.extent('register')
    if regs > 32 or tuple(r for indices, _ in pieces for r in indices) != tuple(range(regs)):
        return None
    return regs


def split_packet_pointwise(hw, work, op, register_ready, previous):
    """Unblock a ready register span without waiting for the other half."""
    if (op.opcode not in PACKET_POINTWISE or work.source_lowering is None or
            work.services.keys() != {'VALU'} or not work.outputs or
            len(work.outputs) != 1 or work.request or work.memory or work.reads or work.writes):
        return None
    readers = {v: register_ready[v] for v in work.inputs if v in register_ready}
    if not readers:
        return None
    half = next(iter(readers.values()))[0]
    ty = op.results[0].typ
    if (not ty.shape or hw.layout(ty).extent('register') != 2 * half or
            any(width != half for width, _ in readers.values()) or
            any(v.typ.shape and _layout_type(v.typ) != _layout_type(ty) for v in op.operands)):
        return None
    waves = hw.p.warps
    _, plan = work.source_lowering
    if len(plan.lookups) != 1:
        return None
    row, = plan.lookups
    issued = uniform_wave_issue(work, waves)
    price = row['price']
    if (issued is None or issued.keys() != {'VALU'} or row['issued_waves'] != waves
            or row['inferred_instructions_per_wave'] != 2 * half
            or not math.isclose(issued['VALU'], 2 * half * price['interval'])):
        return None

    value, = work.outputs
    parts, copies, ready = [], [], [[], []]
    external = set()
    per_piece = {'VALU': work.services['VALU'] / (2 * waves)}
    issue = issued['VALU'] / 2
    for w in range(waves):
        outputs = []
        for group in range(2):
            inputs = []
            for v in work.inputs:
                if v in readers:
                    inputs.extend(readers[v][1][group][w])
                else:
                    inputs.append(('wave-value', v, w) if v in previous else v)
            inputs = tuple(dict.fromkeys(inputs))
            external.update(inputs)
            token = ('reg-half', value, w, group)
            ready[group].append((token,))
            outputs.append(token)
            latency = price['latency'] + (half - 1) * price['interval']
            parts.append(Work(latency, per_piece, inputs, (token,), source=work.source,
                              issue={'VALU': issue}, logical_wave=w, wave_services=(('VALU', w, issue),)))
        copies.append((tuple(outputs), ('wave-value', value, w), None))
    parts.append(Work(0., inputs=tuple(v for ins, _, _ in copies for v in ins),
                      outputs=(*(out for _, out, _ in copies), value),
                      clock_transfers=tuple(copies), source=work.source))
    expansion = proved_expansion(work, parts, 'wave_local', frontier_inputs=external)
    return (expansion, (half, tuple(tuple(group) for group in ready))) if expansion is not None else None



def wave_component_packets(work, uid, circuit, fragments, waves, wave_ready):
    """Factor both known register and wave clocks without scaling issue rates."""
    # The same instruction packet budget used for a component expansion.
    if (waves <= 1 or waves * len(fragments) * len(circuit.instructions) > 48
            or not any(v in wave_ready for _,args,_ in fragments for v in args)):
        return None
    per_wave = uniform_wave_issue(work, waves)
    if per_wave is None:
        return None
    nodes, dependencies = [], set()
    for wave in range(waves):
        local = replace(work, services={port:d/waves for port,d in work.services.items()},
                        issue=per_wave, outputs=(('wave-reg-whole', uid, wave),),
                        wave_services=tuple((p,wave,v) for p,v in per_wave.items()))
        groups = tuple((n, tuple(('wave-value', v, wave) if v in wave_ready else v for v in args),
                        ('wave-value', out, wave)) for n,args,out in fragments)
        dependencies.update(v for _, args, _ in groups for v in args)
        expansion = expose_component_circuit(local, (uid,wave), circuit, fragments=groups)
        if expansion is None:
            return None
        # The enclosing exports below already retain the full SSA join.
        nodes.extend(replace(n, logical_wave=wave) for n in expansion.nodes[:-1])
    outputs = tuple(out for _,_,out in fragments)
    nodes.extend(Work(0., inputs=tuple(('wave-value', out, w) for w in range(waves)),
                      outputs=(out,), source=work.source) for out in outputs)
    nodes.append(Work(0., inputs=outputs, outputs=work.outputs, source=work.source))
    return proved_expansion(work, nodes, 'register_pointwise', frontier_inputs=dependencies)

def expose_register_pointwise(hw, nodes, evidence, replay_work, normalized):
    """Propagate true packet arrival through a local pointwise chain.

    There is no cross-register fusion or reshaping here. The same typed
    layout supplies the same registers to a pure operation, with identical
    component work in every owning wave, then to a proved disjoint store.
    Keep the whole SSA result, actual bytes/effects, and group budget. A
    control/scratch boundary withdraws the extra operand information.
    """
    reloadable = {
        n.memory.storage for n in walk(nodes)
        if n.reads and not n.writes and n.wire is not None
        and n.wire.kind == 'global_load' and getattr(n.memory, 'complete', False)
    }

    def scope(body):
        bound = {}
        wave_ready = set()
        result = []
        for node in body:
            if isinstance(node, Loop):
                result.append(replace(node, body=scope(node.body)))
                bound.clear()
                wave_ready.clear()
                continue
            if isinstance(node, Flow):
                result.append(replace(node, blocks=tuple((name, scope(block), parents)
                                                         for name, block, parents in node.blocks)))
                bound.clear()
                wave_ready.clear()
                continue
            result.append(node)
            if node.barrier or node.in_order or node.waits or node.gate or node.scratch_begin or node.scratch_end:
                bound.clear()
                wave_ready.clear()
                continue
            if node.source_lowering is None:
                continue
            op, plan = node.source_lowering
            if op.opcode == 'hcug.buffer_load' and node.device_expansion is not None and node.device_expansion.kind == 'vmem_requests':
                ready = vmem_register_groups(hw, node, normalized)
                if (ready is not None
                        and _packet_partition(hw, op.results[0].typ, ready.items()) is not None):
                    bound[node.outputs[0]] = ready
                    exports = {v for part in node.device_expansion.nodes for v in part.outputs}
                    wave_ready.update(token for token in ready.values()
                                      if all(('wave-value',token,w) in exports for w in range(hw.p.warps)))
                continue
            if op.opcode == 'hcug.buffer_store' and node.inputs and node.inputs[0] in bound:
                storage = getattr(node.memory, 'storage', None)
                pieces = bound[node.inputs[0]]
                prepared = store_frontier(hw, node, pieces, replay_work, normalized,
                                          unused_write_witness=storage is not None and storage not in reloadable)
                if prepared is not None:
                    result[-1] = replace(node, device_expansion=prepared)
                    evidence.append({'store_line':node.source, 'groups':len(pieces)})
                continue
            if (not bound or op.opcode not in POINTWISE_REGISTERS or len(node.outputs) != 1
                    or node.memory or node.request or node.reads or node.writes or node.backing_charges
                    or plan.unknown or plan.fixed_wave_math or plan.ordered_phases
                    or node.device_expansion is not None and node.device_expansion.kind != 'component_circuit'):
                continue
            typ = op.results[0].typ
            if any(v.typ.shape and _layout_type(v.typ) != _layout_type(typ) for v in op.operands):
                continue
            ready = [bound[v] for v in node.inputs if v in bound]
            if not ready or any(row.keys() != ready[0].keys() for row in ready[1:]):
                continue
            groups = tuple(ready[0])
            regs = _packet_partition(hw, typ, tuple(ready[0].items()))
            if regs is None or any(row.get('issued_waves') != hw.p.warps for row in plan.lookups):
                continue
            circuit = plan.component_circuit or serial_components(plan, regs)
            if circuit is None or circuit.count != regs:
                continue
            partials = []
            for g in groups:
                ins = tuple(bound[v][g] if v in bound else v for v in node.inputs)
                value = ('reg-group-value', node.outputs[0], g)
                partials.append((len(g), ins, value))
            split = wave_component_packets(node, op.uid, circuit, tuple(partials), hw.p.warps, wave_ready)
            fused = split or expose_component_circuit(node, op.uid, circuit, fragments=tuple(partials))
            if fused is not None:
                result[-1] = replace(node, device_expansion=fused)
                bound[node.outputs[0]] = {g:p[2] for g,p in zip(groups,partials)}
                if split is not None:
                    wave_ready.update(p[2] for p in partials)
                evidence.append({'pointwise_line':node.source, 'groups':len(groups),
                                 'wave_local': split is not None})
        return result

    return scope(nodes)
