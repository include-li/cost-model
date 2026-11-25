"""Expose independent store preparation around compiler-generated LDS waits."""
from collections import Counter

from ..models.ttgir.ttgir_hardware import register_words
from .algebra import Work
from .hardware_contract import GFX936_PACKED_VGPR_ADDRESSABLE


_STORES = frozenset(('tt.store', 'hcug.buffer_store'))
_PURE = frozenset((
    'arith.constant', 'arith.addi', 'arith.subi', 'arith.muli', 'arith.extsi', 'arith.extui',
    'arith.trunci', 'arith.andi', 'arith.ori', 'arith.xori', 'arith.cmpi', 'arith.cmpf',
    'arith.addf', 'arith.subf', 'arith.mulf', 'arith.truncf', 'arith.extf',
    'tt.splat', 'tt.expand_dims', 'tt.broadcast', 'tt.trans', 'tt.reshape', 'tt.bitcast',
))


def _pure(node, op):
    return bool(op and op.opcode in _PURE and node.outputs and not (
        node.memory or node.reads or node.writes or node.gate or node.barrier or node.waits or
        node.request or node.in_order or node.scratch_begin or node.scratch_end or node.wire or
        any(port not in ('VALU', 'SALU') for port in node.services)))


def schedule_store_preparation(hw, nodes, estimate, resident, evidence):
    """Move allowed register preparation between scratch issue and publication.

    HCU inserts the LDS scratch fence inside convert_layout lowering. It
    is not a source barrier between unrelated outputs. The backend can
    select already-defined values for a later epilogue before that wait;
    don't make their computation artificially depend on scratch readback.
    Keep the original order and aliases of all memory and fence events.
    """
    root = hw.p.root
    if len(root.blocks) > 1:
        return nodes
    ops = {op.uid: op for op in root.operations}
    # Only the terminal writeback suffix, with no hidden memory effects
    # except a pinned output conversion and its raw stores, is eligible.
    suffix = len(nodes)
    stores = []
    for i in reversed(range(len(nodes))):
        node = nodes[i]
        if not isinstance(node, Work):
            break
        op = ops.get(node.source_operation)
        if op is None:
            break
        if op.opcode in _STORES:
            if not node.writes or node.reads or not getattr(node.memory, 'complete', False):
                break
            stores.append((i, node, op))
        elif op.opcode == 'ttg.convert_layout':
            if node.wire or node.shared_allocations or node.in_order:
                break
        elif op.opcode != 'tt.return' and not _pure(node, op):
            break
        suffix = i
    if len(stores) < 2:
        return nodes
    layout_outputs = {v.producer.uid for _, _, op in stores for v in op.operands[:1]
                      if v.producer is not None and v.producer.opcode == 'ttg.convert_layout'}
    publish = next((i for i in range(suffix, len(nodes))
                    if nodes[i].source_operation in layout_outputs
                    and nodes[i].barrier_scope == 'lds_publication' and nodes[i].barrier), None)
    if publish is None:
        return nodes

    need = set(v for i, n, _ in stores if i > publish for v in n.inputs)
    # A conversion is not movable, but its independent data preparation is
    # still live. Trace precisely the operand frontier of the later stores.
    for i in reversed(range(publish + 1, len(nodes))):
        n = nodes[i]
        if need.intersection(n.outputs):
            need.update(n.inputs)
    ready = {v.uid for v in hw.p.arguments}
    ready.update(v for node in nodes[:publish] if isinstance(node, Work) for v in node.outputs)
    moved = set()
    shifted = []
    vregs = 0
    counted = set()
    for i in range(publish + 1, len(nodes)):
        node = nodes[i]
        op = ops[node.source_operation]
        if not _pure(node, op) or not need.intersection(node.outputs) or not ready.issuperset(node.inputs):
            continue
        moved.add(i)
        shifted.append(node)
        ready.update(node.outputs)
        if node.services and op.uid not in counted:
            counted.add(op.uid)
            # Bound the size even if every moved result and conversion
            # temporary overlaps an earlier VGPR peak. This is not a claim
            # about register allocation; it only protects the replay's
            # original residency scenario.
            vregs += sum(register_words(hw.p, v.typ) for v in op.results)
            temporary = hw.plan(op).temporary_registers
            vregs += 0 if not temporary else temporary[-1]
    if not counted:
        return nodes
    vgpr = max(estimate['vgpr'], estimate.get('vgpr_upper', estimate['vgpr'])) + vregs
    if (vgpr > GFX936_PACKED_VGPR_ADDRESSABLE
            or hw.cal.contract.balanced_occupancy(dict(estimate, vgpr=vgpr)) < resident):
        return nodes
    evidence['epilogue_store_preparation'] = {'operations':len(counted), 'nodes':len(moved),
        'first_layout_publish':nodes[publish].source, 'extra_vgpr_upper':vregs}
    return [*nodes[:publish], *shifted, *(n for i, n in enumerate(nodes[publish:], publish) if i not in moved)]
