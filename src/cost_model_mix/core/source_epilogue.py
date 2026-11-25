"""Expose independent store preparation around compiler-generated LDS waits."""
from bisect import bisect_left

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


def _register_only(node, op):
    return bool(op and (op.opcode in _PURE or op.opcode.startswith(('arith.', 'math.'))) and node.outputs and not (
        node.memory or node.reads or node.writes or node.gate or node.barrier or node.waits or
        node.request or node.in_order or node.scratch_begin or node.scratch_end or node.wire or
        any(port not in ('VALU', 'SALU', 'SFU') for port in node.services)))


def _pure(node, op):
    # A fixed MODE/division or opaque multi-port arithmetic bundle does
    # not move. It also does not act as a source memory fence; an unrelated
    # preparation may pass the *entire* bundle without using its state.
    return _register_only(node, op) and op.opcode in _PURE and 'SFU' not in node.services


def schedule_store_preparation(hw, nodes, estimate, resident, evidence):
    """Move allowed register preparation between scratch issue and publication.

    HCU inserts an LDS scratch fence inside convert_layout lowering, not
    a source barrier between independent address/operand preparations.
    Walk only the terminal, load-free writeback corridor. Each pure
    producer can occupy the first generated publication slot for which
    all its operands are available; other allocations, source fences, and
    memory effects cannot move. Keep the original occupancy scenario.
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
        elif op.opcode != 'tt.return' and not _register_only(node, op):
            break
        suffix = i
    if not stores:
        return nodes
    publications = tuple(i for i in range(suffix, len(nodes))
                         if ops[nodes[i].source_operation].opcode == 'ttg.convert_layout'
                         and nodes[i].barrier_scope == 'lds_publication' and nodes[i].barrier)
    if not publications:
        return nodes

    need = set(v for i,n,_ in stores if i > publications[0] for v in n.inputs)
    # A conversion is not movable, but its independent data preparation is
    # live. Follow exactly the operand frontier of stores, not dead work.
    for i in reversed(range(publications[0]+1, len(nodes))):
        n = nodes[i]
        if need.intersection(n.outputs):
            need.update(n.inputs)
    ready = dict.fromkeys((v.uid for v in hw.p.arguments), suffix)
    ready.update((v, suffix) for node in nodes[:suffix] if isinstance(node, Work) for v in node.outputs)
    moved = set()
    slots = {}
    last_source = {nodes[i].source_operation:i for i in range(suffix,len(nodes))}
    intervals = {}
    charged = set()
    for i in range(suffix, len(nodes)):
        node = nodes[i]
        op = ops[node.source_operation]
        # i+1 means a value defined by an unmoved instruction at i cannot
        # fund a move in front of it. Earlier moved values in the same slot
        # can be used, in the original SSA order of those moved producers.
        location = i+1
        if i > publications[0] and _pure(node, op) and need.intersection(node.outputs):
            earliest = max((ready.get(v, i+1) for v in node.inputs), default=suffix)
            boundary = bisect_left(publications, earliest)
            if boundary < len(publications) and publications[boundary] < i:
                location = publications[boundary]
                slots.setdefault(location, []).append(node)
                moved.add(i)
                if node.services and op.uid not in charged:
                    charged.add(op.uid)
                    # Charge the entire new interval including temporaries
                    # against the previously estimated VGPR bound. Separate
                    # intervals need not coexist, but overlapping ones do.
                    temporary = hw.plan(op).temporary_registers
                    words = sum(register_words(hw.p,v.typ) for v in op.results) + (temporary[-1] if temporary else 0)
                    intervals[location] = intervals.get(location,0) + words
                    end = last_source[op.uid]
                    intervals[end] = intervals.get(end,0) - words
        ready.update((v,location) for v in node.outputs)
    if not charged:
        return nodes
    peak = extra = 0
    for _, delta in sorted(intervals.items()):
        extra += delta
        peak = max(peak, extra)
    vgpr = max(estimate['vgpr'], estimate.get('vgpr_upper', estimate['vgpr'])) + peak
    if (vgpr > GFX936_PACKED_VGPR_ADDRESSABLE
            or hw.cal.contract.balanced_occupancy(dict(estimate, vgpr=vgpr)) < resident):
        return nodes
    evidence['epilogue_store_preparation'] = {'operations':len(charged), 'nodes':len(moved),
        'first_layout_publish':nodes[min(slots)].source, 'publication_windows':len(slots),
        'extra_vgpr_upper':peak}
    result = list(nodes[:suffix])
    for i in range(suffix, len(nodes)):
        result.extend(slots.get(i, ()))
        if i not in moved:
            result.append(nodes[i])
    return result
