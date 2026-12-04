"""A bounded TTGIR packed-register materialization witness.

Each straight-line region has its own packed working set. Loop-carried data
and captured or hoisted lane-index tables enter it as live inputs.
"""
from collections import defaultdict, deque
from dataclasses import dataclass


PACKED_DATA = frozenset(('tt.load', 'hcug.buffer_load', 'ttg.local_load', 'tt.dot',
                         'tt.reduce', 'tt.scan', 'ttg.convert_layout'))
PACKED_ARITH = frozenset(('arith.addf', 'arith.subf', 'arith.mulf', 'arith.divf',
                         'arith.extf', 'arith.truncf', 'tt.fp_to_fp', 'tt.clampf',
                         'arith.select', 'arith.addi', 'arith.subi', 'arith.muli',
                         'arith.andi', 'arith.ori', 'arith.xori', 'arith.shli',
                         'arith.shrsi', 'arith.shrui', 'arith.fptosi', 'arith.fptoui',
                         'arith.sitofp', 'arith.uitofp'))


@dataclass(frozen=True)
class SpillEvent:
    # The operand-refill boundary can spill earlier values. Stores from a
    # newly defined tile belong after its producer, not before it.
    before: tuple = ()  # (source value/storage root, words per lane)
    reloads: tuple = ()
    after: tuple = ()


def packed_register_trace(operations, sizes, capacity, live_inputs=(), resident_indices=None):
    """Schedule whole SSA tile accesses with packed, partially evictable ranges.

    Each tuple is (op, touched slots, newly produced slots). Values are SSA:
    once a fragment has backing storage it need not be written again. Cheap
    values must be filtered out before the call. Select a farthest future use
    rather than using an empirical spill multiplier on the peak pressure.
    """
    uses = defaultdict(deque)
    for i, (_, operands, _) in enumerate(operations):
        for value in operands:
            uses[value].append(i)
    resident_indices = resident_indices or {}
    for value in resident_indices:
        uses[value].append(len(operations))  # Live at the surrounding loop boundary.
    if capacity < 1:
        raise ValueError('Register trace requires a positive capacity')
    live = {value: sizes[value] for value in live_inputs}
    live.update(resident_indices)
    # Immutable indices can use backing initialized at the loop preheader.
    # This body clock measures their private reloads at use.
    backing = {value: sizes[value] for value in resident_indices}
    result = {}

    def evict(protected, to_fit=0):
        excess = sum(live.values()) + to_fit - capacity
        writes = []
        if excess <= 0:
            return writes
        options = sorted((v for v in live if v not in protected and live[v]),
                         key=lambda v: (uses[v][0] if uses[v] else float('inf'), v), reverse=True)
        for value in options:
            removed = min(excess, live[value])
            live[value] -= removed
            if uses[value]:
                needed_backing = sizes[value] - live[value]
                new_words = max(0, needed_backing - backing.get(value, 0))
                backing[value] = max(needed_backing, backing.get(value, 0))
                if new_words:
                    writes.append((value, new_words))
            excess -= removed
            if excess <= 0:
                break
        return writes

    entry_spills = evict(set())
    for i, (operation, operands, definitions) in enumerate(operations):
        # Very large operands can be streamed by the backend. Charge the
        # already-evicted fragments once, but don't force all operands to be
        # simultaneously assigned on the refill side of this witness.
        reloads = tuple((v, sizes[v] - live.get(v, 0)) for v in operands
                        if v in live and sizes[v] > live[v])
        before = (entry_spills if i == 0 else []) + evict(set(operands), sum(words for _, words in reloads))
        available = max(0, capacity - sum(live.values()))
        for value, words in reloads:
            if value in resident_indices:
                continue  # The extra words are temporary operands of this use.
            kept = min(words, max(0, available))
            live[value] += kept
            available -= kept
        for value in operands:
            assert uses[value].popleft() == i
            if not uses[value]:
                live.pop(value, None)
                backing.pop(value, None)
        for value in definitions:
            if uses[value]:
                # A loop backedge or tied matrix output can define the same
                # storage root. Earlier backing belongs to the old contents.
                backing.pop(value, None)
                live[value] = sizes[value]
        after = evict(set())
        if before or reloads or after:
            result[operation] = SpillEvent(tuple(before), reloads, tuple(after))
    return result


def _straight_line_regions(region, loop_body=False):
    if len(region.blocks) > 1:
        return
    structured = [op for op in region.operations if op.regions and op.opcode not in ('tt.reduce', 'tt.scan')]
    if not structured:
        yield region, loop_body
    for op in structured:
        if op.opcode in ('scf.for', 'scf.while', 'scf.if'):
            for child in op.regions:
                yield from _straight_line_regions(child, op.opcode in ('scf.for', 'scf.while'))


def can_trace_pressure(program):
    return next(_straight_line_regions(program.root), None) is not None


def loop_index_ranges(region, repeated=False):
    """Lane-dependent range tables that the lowering can hoist across a loop."""
    for op in region.operations:
        if repeated and op.opcode == 'tt.make_range':
            yield from op.results
        for child in op.regions:
            yield from loop_index_ranges(child, repeated or op.opcode in ('scf.for', 'scf.while'))


def captured_loop_indices(program, root, free_alias):
    """Integer tables already materialized before a repeated body."""
    for region, loop_body in _straight_line_regions(program.root):
        if not loop_body:
            continue
        definitions = {root(value.uid) for value in region.arguments}
        definitions.update(root(value.uid) for op in region.operations if not free_alias(op)
                           for value in op.results)
        uses = {root(value.uid) for op in region.operations for value in op.operands}
        for uid in uses - definitions:
            value = program.values[uid]
            producer = value.producer
            if (producer is not None and producer.opcode in PACKED_ARITH and value.typ.shape
                    and value.typ.element.startswith('i') and value.typ.bits > 1):
                yield value


def allocate_index_slots(index_words, uses, available):
    """Choose one persistent index allocation against the shader's data peak."""
    slots = {}
    for uid in sorted(index_words, key=lambda key: (-uses[key], key)):
        words = index_words[uid]
        resident = min(available, words)
        slots[uid] = words, resident
        available -= resident
    return slots


def _payload_roots(values, root, sizes):
    return {root(v.uid) for v in values if v.typ.shape and not v.typ.pointer and v.typ.element != 'i1'
            and v.typ.storage == 'register' and sizes.get(root(v.uid), 0) > 0}


def pressure_trace(program, root, sizes, capacity, free_alias, index_slots=None):
    """Build independent straight-line traces, without joining branch liveness."""
    materialized = set()
    for op in getattr(program, 'operations', program.root.operations):
        if not free_alias(op) and op.opcode in PACKED_DATA:
            materialized.update(_payload_roots(op.results, root, sizes))
    index_slots = index_slots or {}
    resident_indices = {uid: resident for uid, (_, resident) in index_slots.items()}
    if index_slots:
        sizes = {**sizes, **{uid: words for uid, (words, _) in index_slots.items()}}
    traces = {}
    for region, _ in _straight_line_regions(program.root):
        operations = [op for op in region.operations if not free_alias(op)]
        traces.update(_trace_region(region, operations, root, sizes, capacity, materialized, resident_indices))
    return traces


def _trace_region(region, operations, root, sizes, capacity, materialized, resident_indices):
    # A value formed before a branch can be live on entry even if the region
    # has no block arguments. Only data with a materializing producer gets
    # this treatment; shape and address expressions remain rematerializable.
    live_inputs = _payload_roots(getattr(region, 'arguments', ()), root, sizes)
    written = set()
    for op in operations:
        imported = _payload_roots(op.operands, root, sizes) & materialized
        live_inputs.update(imported - written)
        written.update(root(v.uid) for v in op.results)
    used_indices = {root(value.uid) for op in operations for value in op.operands} & resident_indices.keys()
    resident_indices = {uid: resident_indices[uid] for uid in used_indices}
    live_inputs.difference_update(resident_indices)
    tracked = set(live_inputs) | resident_indices.keys()
    for op in operations:
        # Conversion/arithmetic of a packed data payload can stay live
        # after the load itself dies. Ignoring it models cheap/free
        # rematerialization without its now-dead operand. Affine address
        # scaffolding is still excluded: only already-loaded/computed
        # data can seed a newly materialized tensor value here.
        derived = (op.opcode in PACKED_ARITH or op.opcode.startswith('math.')) and any(
            root(v.uid) in tracked for v in op.operands)
        if op.opcode in PACKED_DATA or derived:
            tracked.update(_payload_roots(op.results, root, sizes))
    if (sum(sizes[x] for x in tracked) <= capacity
            and all(sizes[uid] == resident for uid, resident in resident_indices.items())):
        return {}

    def roots(values):
        return tuple(sorted({root(v.uid) for v in values} & tracked))

    accesses = [(op.uid, roots(op.operands), tuple(value for value in roots(op.results) if value not in resident_indices))
                for op in operations]
    reads = {value for _, operands, _ in accesses for value in operands}
    return packed_register_trace(accesses, sizes, capacity, sorted(live_inputs & reads), resident_indices)


def width_adjusted_trace(program, recipe, scalar_load_roots, capacity):
    """Use exactly the compiled packet width inferred in this TTGIR frame.

    A scalar byte/ushort VMEM or LDS read defines a complete VGPR. Keeping
    those discrete values until their consumer is the unpacked witness, not
    an assertion that native register allocation cannot pack earlier.
    """
    if recipe is None:
        return {}
    roots, packed, loose, aliases, index_slots = recipe
    sizes = dict(packed)
    for uid in scalar_load_roots:
        value=roots[uid]
        if value in loose:
            sizes[value]=loose[value]
    return pressure_trace(program,roots.__getitem__,sizes,capacity,lambda op:op.uid in aliases,index_slots)
