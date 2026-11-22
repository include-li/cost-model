"""Proof for a bounded LDS scatter addressed by distinct atomic tickets.

This is a source mechanism, not a property of the data being sorted or of
which wave wins a bank. Never use an inferred payload or a sampled address.
"""
from collections import defaultdict
from dataclasses import dataclass
import math

from .runtime_estimates import coordinate_axes
from .ttgir_ir import known


@dataclass(frozen=True)
class TicketStore:
    counter: int
    destination: int
    cap: int
    maximum_increments: int


def _layout_source(value):
    """Logical identity only: never strip shape-changing casts or broadcasts."""
    op = value.producer
    if op is None or op.opcode != 'ttg.convert_layout' or len(op.operands) != 1 or len(op.results) != 1:
        return None
    source = op.operands[0]
    if (value.typ.storage == source.typ.storage == 'register' and value.typ.shape
            and (value.typ.shape, value.typ.element) == (source.typ.shape, source.typ.element)):
        return source
    return None


def _logical_origin(value):
    while (source := _layout_source(value)) is not None:
        value = source
    return value


def ticket_candidate(op):
    if op.opcode != 'tt.store' or len(op.operands) != 3:
        return None
    pointer = _logical_origin(op.operands[0]).producer
    if pointer is None or pointer.opcode != 'tle.local_pointers' or len(pointer.operands) != 2:
        return None
    descriptor, index = pointer.operands
    atom = _logical_origin(index).producer
    if atom is None or atom.opcode != 'tt.atomic_rmw' or len(atom.results) != 1 or len(atom.operands) not in (2, 3):
        return None
    return descriptor, index, atom


def _word_layout(program, desc, count):
    t = desc.typ
    if (t.storage != 'shared' or t.shape != (count,) or t.allocation_shape != (count,)
            or t.bits != 32 or desc.producer is None or desc.producer.opcode != 'ttg.local_alloc'
            or 'swizzled_shared' not in program.layouts.raw(t.layout)):
        return False
    fields = program.layouts.fields(t.layout)
    return fields.get('maxPhase') == 1 and tuple(fields.get('order', ())) == (0,)


def _literal(hw, value):
    # An exact fact at lane zero alone is not a proof for a whole wave.
    if coordinate_axes(value, hw.p):
        return None
    result = hw.symbolic.compile_facts.get(value, (0,) * len(value.typ.shape)).exact
    return result if type(result) is int else None


def _conjuncts(value):
    leaves = {}
    pending = [value]
    seen = set()
    while pending:
        value = _logical_origin(pending.pop())
        if value.uid in seen:
            continue
        seen.add(value.uid)
        op = value.producer
        if op and op.opcode == 'arith.andi' and len(op.operands) == 2 and value.typ.element == 'i1':
            pending.extend(op.operands)
        else:
            leaves[value.uid] = value
    return leaves


def _invariant_bound(value, arguments, memo):
    if value.uid in memo:
        return memo[value.uid]
    # Reject loop-IV/loop-carried/branch arguments and loads. Scalar
    # caller arguments and fixed program coordinates remain invariant for
    # the whole allocation life, even if bound only by the call facts.
    memo[value.uid] = False
    if value.typ.shape or value.typ.pointer:
        return False
    producer = value.producer
    answer = value.uid in arguments or (producer is not None and not producer.regions
              and (producer.opcode.startswith('arith.') or producer.opcode in ('tt.get_program_id', 'tt.get_num_programs'))
              and all(_invariant_bound(v, arguments, memo) for v in producer.operands))
    memo[value.uid] = answer
    return answer


def _exact_trip_count(hw, loop):
    from .abstract_addresses import evaluate
    if loop.opcode != 'scf.for' or len(loop.bounds) != 3:
        return None
    arguments, memo = {v.uid for v in hw.p.arguments}, {}
    if not all(_invariant_bound(v, arguments, memo) for v in loop.bounds):
        return None
    lo, hi, step = (known(evaluate(hw.eval, v)) for v in loop.bounds)
    if any(type(v) is not int for v in (lo, hi, step)) or step <= 0:
        return None
    return max(0, (hi - lo + step - 1) // step)


def _structure(program):
    cached = getattr(program, '_ticket_structure', None)
    if cached is not None:
        return cached
    users = defaultdict(list)
    for op in program.operations:
        for v in op.operands:
            users[v.uid].append(op)

    paths = {}

    def walk(region, parents=()):
        # A root-level initializer must dominate every affected operation.
        # SCF if/for are structured; multi-block CFG is not covered here.
        if len(region.blocks) > 1:
            return
        for pos, op in enumerate(region.operations):
            paths[op.uid] = parents + ((op, pos),)
            for child in op.regions:
                walk(child, paths[op.uid])

    walk(program.root)
    # Opaque LDS effects without a direct pointer operand are out of scope.
    hidden = (any(v.typ.storage == 'shared' or v.typ.address_space == 3 for v in program.arguments)
              or any(op.opcode in ('tt.call', 'func.call', 'tt.elementwise_inline_asm',
                                   'tt.extern_elementwise', 'ttg.warp_specialize') for op in program.operations))
    program._ticket_structure = users, paths, hidden
    return program._ticket_structure


def _direct_counter(hw, pointer):
    pointer = _logical_origin(pointer)
    op = pointer.producer
    if (pointer.typ.address_space != 3 or pointer.typ.pointee != 'i32'
            or op is None or op.opcode != 'tle.local_pointers' or len(op.operands) != 2):
        return None
    desc, index = op.operands
    return desc if _word_layout(hw.p, desc, 1) and _literal(hw, index) == 0 else None


def _pointer_effects(address, users):
    """Yield direct users after ownership-only, same-extent layout changes."""
    seen = set()
    pending = [address]
    while pending:
        arg = pending.pop()
        if arg.uid in seen:
            continue
        seen.add(arg.uid)
        for use in users.get(arg.uid, ()):
            if len(use.results) == 1 and _layout_source(use.results[0]) is arg:
                pending.append(use.results[0])
            else:
                yield arg, use


def _increments(hw, counter, requested):
    p = hw.p
    users, paths, hidden = _structure(p)
    if hidden or len(paths.get(counter.producer.uid, ())) != 1:
        return None
    # Accept a single zero initializer and exhaustively account for EVERY
    # alias of the original counter. Descriptor views or escaped pointers
    # are not evidence of disjointness or monotonicity.
    initializers = []
    released = []
    accesses = []
    alloc = counter.producer
    if alloc.operands:
        if len(alloc.operands) != 1 or _literal(hw, alloc.operands[0]) != 0:
            return None
        initializers.append(alloc)
    atoms = {}
    for use in users.get(counter.uid, ()):
        if use.opcode == 'ttg.local_dealloc':
            released.append(use)
            continue
        accesses.append(use)
        if use.opcode == 'ttg.local_load':
            continue
        if use.opcode == 'ttg.local_store' and use.operands[-1].uid == counter.uid:
            if len(use.operands) != 2 or _literal(hw, use.operands[0]) != 0:
                return None
            initializers.append(use)
            continue
        if use.opcode != 'tle.local_pointers' or len(use.results) != 1:
            return None
        address = use.results[0]
        if _direct_counter(hw, address) is not counter:
            return None
        for arg, effect in _pointer_effects(address, users):
            accesses.append(effect)
            if not effect.operands or effect.operands[0].uid != arg.uid:
                return None
            if effect.opcode == 'tt.load':
                continue
            if effect.opcode == 'tt.store':
                if len(effect.operands) != 2 or arg.typ.shape or _literal(hw, effect.operands[1]) != 0:
                    return None
                initializers.append(effect)
                continue
            attrs = effect.attrs
            if (effect.opcode != 'tt.atomic_rmw' or len(effect.operands) not in (2, 3) or len(effect.results) != 1
                    or attrs.get('predicate') != 'add' or attrs.get('atomic_order') != 'relaxed'
                    or attrs.get('atomic_scope') != 'cta' or effect.results[0].typ.element != 'i32'
                    or _literal(hw, effect.operands[1]) != 1):
                return None
            atoms[effect.uid] = effect
    if len(initializers) != 1 or requested.uid not in atoms:
        return None
    initial = paths.get(initializers[0].uid, ())
    if len(initial) != 1:
        return None
    if released:
        # No slot-reuse claim after an early or path-dependent deallocation.
        release = paths.get(released[0].uid, ())
        if len(released) != 1 or len(release) != 1 or release[0][1] <= initial[0][1]:
            return None
        for access in accesses:
            path = paths.get(access.uid, ())
            if not path or path[0][1] >= release[0][1]:
                return None
    # The direct explicit LDS initialization and increment both carry the
    # same allocation effect. HCU Alias.cpp explicitly maps local_pointers
    # to the root memdesc; Membar publishes RAW before the atomic. The TLE
    # atomic/atomic exception does not remove this edge.
    total = 0
    for atom in atoms.values():
        path = paths.get(atom.uid, ())
        if not path or path[0][1] <= initial[0][1]:
            return None
        repeat = 1
        for parent, _ in path[:-1]:
            if parent.opcode == 'scf.if':
                continue  # summing both arms is conservative
            count = _exact_trip_count(hw, parent)
            if count is None:
                return None
            repeat *= count
        # Bound hardware invocations, not just logical element count. Even
        # an unknown runtime mask or redundant encoding cannot add writers.
        typ = atom.results[0].typ
        registers = hw.layout(typ).extent('register') if typ.shape else 1
        total += repeat * p.warps * p.wave_size * registers
        if total >= 1 << 31:
            return None  # signed < cap must also exclude wraparound
    return total


def prove_ticket_store(hw, op):
    candidate = ticket_candidate(op)
    if candidate is None or hw.p.target != 'hip:gfx936' or hw.p.wave_size != 64:
        return None
    desc, index, atom = candidate
    pointer, payload, mask = op.operands
    old = atom.results[0]
    if (len(desc.typ.shape) != 1 or not _word_layout(hw.p, desc, desc.typ.shape[0])
            or not index.typ.shape or index.typ.element != 'i32' or pointer.typ.address_space != 3
            or payload.typ.bits != 32):
        return None
    if (pointer.typ.shape != index.typ.shape or
            any((v.typ.shape, v.typ.layout) != (pointer.typ.shape, pointer.typ.layout) for v in (payload, mask))
            or (atom.operands[0].typ.shape, atom.operands[0].typ.layout) != (old.typ.shape, old.typ.layout)):
        return None
    terms = _conjuncts(mask)
    if len(atom.operands) == 3 and not _conjuncts(atom.operands[2]).keys() <= terms.keys():
        # An inactive atomic has an undefined output. The store must find
        # its atomic-active mask as an exact conjunct, not infer it.
        return None
    caps = []
    for value in terms.values():
        pred = value.producer
        if (pred and pred.opcode == 'arith.cmpi' and len(pred.operands) == 2
                and pred.attrs.get('predicate') in ('slt', 'ult') and _logical_origin(pred.operands[0]).uid == old.uid):
            cap = _literal(hw, pred.operands[1])
            if cap is not None and 0 < cap <= min(32, desc.typ.shape[0]):
                caps.append(cap)
    if not caps:
        return None
    counter = _direct_counter(hw, atom.operands[0])
    if counter is None or counter.uid == desc.uid:
        return None
    bound = _increments(hw, counter, atom)
    if bound is None:
        return None
    return TicketStore(counter.uid, desc.uid, min(caps), bound)
