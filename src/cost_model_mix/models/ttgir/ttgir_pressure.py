"""A bounded TTGIR packed-register materialization witness.

Not an estimate of the backend's exact register allocation. Only a single
straight-line block is covered; descriptors, address scaffolding, constants
and cheap/rematerializable operations do not consume these packed data slots.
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


def packed_register_trace(operations, sizes, capacity):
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
    if capacity < 1:
        raise ValueError('Register trace requires a positive capacity')
    live, backing = {}, {}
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

    for i, (operation, operands, definitions) in enumerate(operations):
        # Very large operands can be streamed by the backend. Charge the
        # already-evicted fragments once, but don't force all operands to be
        # simultaneously assigned on the refill side of this witness.
        reloads = tuple((v, sizes[v] - live.get(v, 0)) for v in operands
                        if v in live and sizes[v] > live[v])
        before = evict(set(operands), sum(words for _, words in reloads))
        available = capacity - sum(live.values())
        for value, words in reloads:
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
                live[value] = sizes[value]
        after = evict(set())
        if before or reloads or after:
            result[operation] = SpillEvent(tuple(before), reloads, tuple(after))
    return result


def can_trace_pressure(program):
    return len(program.root.blocks)<=1 and not any(
        op.regions and op.opcode not in ('tt.reduce','tt.scan') for op in program.root.operations)


def pressure_trace(program, root, sizes, capacity, free_alias):
    """Build the source-supported schedule, or leave pressure time unknown."""
    if not can_trace_pressure(program):
        return {}
    tracked = set()
    for op in program.root.operations:
        if free_alias(op):
            continue
        # Conversion/arithmetic of a packed data payload can stay live
        # after the load itself dies. Ignoring it models cheap/free
        # rematerialization without its now-dead operand. Affine address
        # scaffolding is still excluded: only already-loaded/computed
        # data can seed a newly materialized tensor value here.
        derived = (op.opcode in PACKED_ARITH or op.opcode.startswith('math.')) and any(
            root(v.uid) in tracked for v in op.operands)
        if op.opcode in PACKED_DATA or derived:
            tracked.update(root(v.uid) for v in op.results if v.typ.shape and not v.typ.pointer and v.typ.element != 'i1'
                           and v.typ.storage == 'register' and sizes.get(root(v.uid), 0) > 0)
    if sum(sizes[x] for x in tracked) <= capacity:
        return {}

    def roots(values):
        return tuple(sorted({root(v.uid) for v in values} & tracked))

    operations = [(op.uid, roots(op.operands), roots(op.results)) for op in program.root.operations
                  if not free_alias(op)]
    return packed_register_trace(operations, sizes, capacity)


def width_adjusted_trace(program, recipe, scalar_load_roots, capacity):
    """Use exactly the compiled packet width inferred in this TTGIR frame.

    A scalar byte/ushort VMEM instruction defines a complete VGPR. Keeping
    those discrete values until their consumer is the unpacked witness, not
    an assertion that native register allocation cannot pack earlier.
    """
    if recipe is None:
        return {}
    roots, packed, loose, aliases = recipe
    sizes = dict(packed)
    for uid in scalar_load_roots:
        value=roots[uid]
        if value in loose:
            sizes[value]=loose[value]
    return pressure_trace(program,roots.__getitem__,sizes,capacity,lambda op:op.uid in aliases)
