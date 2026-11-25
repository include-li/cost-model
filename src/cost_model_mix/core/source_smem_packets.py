"""Combine source-proved adjacent entry SMEM lanes into native-width packets."""

from collections import Counter

from ..execution import selection_only
from ..models.ttgir.ttgir_ir import Pointer
from .algebra import Work


_WIDTHS = (16, 8, 4, 2)  # dwords, as accepted by the GFX9 SMEM opcode family


def _address(hw, op):
    # The compile evaluator, not a sampled PID, must establish adjacency.
    ptr = hw.symbolic.evaluate(op.operands[0])
    arg = hw.arguments.get(ptr.base) if isinstance(ptr, Pointer) else None
    if (arg is None or ptr.address_space != 1 or type(ptr.offset.const) is not int
            or any(type(k) is not int for _, k in ptr.offset.terms)):
        return None
    return ptr.base, ptr.offset.terms, ptr.offset.const, arg.alignment


def _packet_widths(cells):
    """Only aligned dword addresses and full packets; never fetch a hole.

    gfx9 SMEM vector opcodes still use a dword-aligned memory address;
    the contiguous SGPR tuple has a different, width-dependent alignment.
    Keep a naturally grouped immediate/affine displacement as a sufficient
    combining condition even when the ABI base only guarantees dword alignment.
    """
    i = 0
    while i < len(cells):
        _, _, (_, terms, offset, base_alignment) = cells[i]
        count = next((n for n in _WIDTHS if i + n <= len(cells) and
                      base_alignment % 4 == 0 and offset % n == 0 and
                      all(coefficient % n == 0 for _, coefficient in terms)), 1)
        yield cells[i:i + count]
        i += count


def combine_entry_smem(hw, nodes, evidence, replay_work):
    """Use measured SMEM packet prices for a straight-line read-only prefix.

    HCU lowers the eligible scalar loads to a shared uniform base with
    immediate displacements (cf. LLVM SILoadStoreOptimizer). Only collapse
    consecutive byte ranges of the very same pointer/affine base. Do not
    cross a memory effect, control, a publication or a use of a pending
    result. All original SSA outputs are published by the merged packet.
    """
    eligible = getattr(hw, 'entry_smem_sites', ())
    if len(eligible) < 2:
        return nodes
    root_ops = {op.uid: op for op in hw.p.root.operations}
    operations = {uid: root_ops[uid] for uid in eligible if uid in root_ops}
    run, pending = [], set()
    changed = {}
    reports = []
    dead_addresses = set()

    def flush():
        for subset in _packet_widths(run):
            count = len(subset)
            if count == 1:
                continue
            last, op, _ = subset[-1]
            opcode = 's_load_dwordx' + str(count)
            price = hw.primitive(opcode, 'smem_load', width=4*count,
                                 smem_same_address_waves=hw.p.warps)
            if (price.unknown or len(price.lookups) != 1 or
                    not price.lookups[0]['price']['evidence'].startswith('measured')):
                continue  # Do not replace a measured RAW with admission only.
            price.memory_base = subset[0][2][0]
            price.reads = True
            # Adjacent words are selected by the wide packet's immediate;
            # the address DAG needs the first address only.
            arguments = nodes[subset[0][0]].inputs
            results = tuple(nodes[idx].outputs[0] for idx, _, _ in subset)
            merged = replay_work(hw, op, price, arguments, results)
            # Each original spans all waves and has exactly the same read
            # effect on this storage, so one wide request preserves aliases.
            if merged.memory != nodes[last].memory or merged.request != 'lgkm':
                continue
            for idx, _, _ in subset:
                changed[idx] = None
            changed[last] = merged
            dead_addresses.update(uid for idx, _, _ in subset[1:] for uid in nodes[idx].inputs)
            reports.append({'primitive': opcode, 'scalar_words': count,
                            'lines': [nodes[idx].source for idx, _, _ in subset]})
        run.clear()
        pending.clear()

    for i, node in enumerate(nodes):
        if not isinstance(node, Work) or node.barrier or node.gate or node.in_order or node.waits or node.writes:
            break
        op = operations.get(node.source_operation)
        if op is None:
            if node.reads or node.memory or pending.intersection(node.inputs):
                flush()
            continue
        address = _address(hw, op)
        if (address is None or not node.reads or node.request != 'lgkm' or node.device_expansion is not None
                or node.wire is not None or len(node.outputs) != 1 or not node.memory):
            flush()
            continue
        if run:
            _, _, (base, terms, prior, _) = run[-1]
            if (address[:3] != (base, terms, prior + 1) or pending.intersection(node.inputs)
                    or node.memory != nodes[run[-1][0]].memory or len(run) == max(_WIDTHS)):
                flush()
        run.append((i, op, address))
        pending.add(node.outputs[0])
    flush()
    if not reports:
        return nodes
    evidence['entry_smem_packets'] = reports
    # Only remove now-dead, side-effect-free address definitions. Count
    # users across nested control too; a value still used anywhere stays.
    updated = [changed.get(i, node) for i, node in enumerate(nodes) if i not in changed or changed[i] is not None]
    # Structured boundary descriptors (carry/yield/phi) are not Work
    # operands. This optimization is restricted to a fully flat region.
    removed = set()
    if all(isinstance(node, Work) for node in updated):
        uses = Counter(value for node in updated for value in node.inputs)
        for i in range(len(updated) - 1, -1, -1):
            node = updated[i]
            op = root_ops.get(node.source_operation)
            if (op is None or op.opcode not in ('tt.addptr', 'arith.addi') or len(node.outputs) != 1
                    or node.outputs[0] not in dead_addresses or uses[node.outputs[0]] or node.gate or node.barrier
                    or node.memory or node.request or node.in_order or node.waits):
                continue
            removed.add(i)
            dead_addresses.update(node.inputs)
            uses.subtract(node.inputs)
    if not selection_only():
        for row in reports:
            evidence['instructions']['s_load_dword'] -= row['scalar_words'] * hw.p.warps
            evidence['instructions'][row['primitive']] += hw.p.warps
            evidence['primitives'].add(row['primitive'])
        if not evidence['instructions']['s_load_dword']:
            evidence['primitives'].discard('s_load_dword')
    if removed:
        evidence['entry_smem_removed_address_instructions'] = len(removed)
    return [node for i, node in enumerate(updated) if i not in removed]
