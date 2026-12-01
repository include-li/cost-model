"""Prove the variation scope of immutable TTGIR buffer reads.

Launch geometry classes can have a concrete representative PID even for an
address that varies across the class. Prove independence from SSA, not from
the lack of a PID term in the representative's evaluated address.
"""
from enum import Flag, auto

from ..models.static_memory import written_bases
from ..models.ttgir.memory_access import default_cache
from ..models.ttgir.ttgir_ir import selected_value
from .control import affine_step
from .memory import CACHE_LINE_BYTES, Region, cache_line_coverage


_POINTER_VIEWS = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape',
                            'tt.trans', 'ttg.convert_layout'))
_PURE = _POINTER_VIEWS | {'tt.make_range', 'tt.get_num_programs', 'tt.join', 'tt.split', 'tt.bitcast'}


class ReadScope(Flag):
    LAUNCH = 0
    CTA = auto()
    ITERATION = auto()


def immutable_load_scopes(program, instance, *, control_pids=(), grid=(1, 1, 1)):
    """Label addresses AND predicates by where the same footprint can recur.

    The same SSA load can execute again within a CTA even when PID changes
    its address between CTAs. Loop occurrence is part of identity only
    when an induction (or its bounds) can affect the request. Unknown
    progress through a carry is never assumed to be a repeat.
    """
    bindings = instance.get('provenance', {}).get('compiler_buffer_bindings', {})
    if not bindings:
        return {}
    written = written_bases(program)
    if any(name not in bindings or not bindings[name].get('storage') for name in written):
        return {}
    modified_storage = {bindings[name]['storage'] for name in written}
    inductions, carries = {}, {}
    for op in program.operations:
        if op.opcode != 'scf.for' or op.induction is None:
            continue
        inductions[op.induction.uid] = op.bounds
        body = op.regions[-1]
        terminal = body.operations[-1] if body.operations else None
        if terminal is not None and terminal.opcode == 'scf.yield' and len(terminal.operands) == len(op.loop_arguments):
            for argument, yielded in zip(op.loop_arguments, terminal.operands):
                if (argument.initial is not None and argument.typ == yielded.typ
                        and argument.typ.element.startswith('i') and not argument.typ.pointer):
                    carries[argument.uid] = yielded
    args = {arg.uid for arg in program.arguments}
    memo = {}
    evaluator = None
    fixed = dict(control_pids)
    dimensions = tuple(grid) + (1,) * (3 - len(grid))
    def scope_evaluator():
        nonlocal evaluator
        if evaluator is None:
            from ..models.grid_domain import coordinates
            from ..models.ttgir.ttgir_ir import Evaluator
            pid = tuple(fixed.get(axis, 0 if dimensions[axis] == 1 else symbol)
                        for axis, symbol in enumerate(coordinates(None, grid)))
            evaluator = Evaluator(program, instance.get('sizes', {}), pid, dimensions)
        return evaluator

    def selected(value):
        # Never use the numeric representative PID or read a tensor payload.
        return selected_value(value, scope_evaluator()) if fixed else None

    def combined(values):
        scope = ReadScope.LAUNCH
        for value in values:
            other = variation(value)
            if other is None:
                return None
            scope |= other
        return scope

    def variation(value):
        if value.uid in memo:
            return memo[value.uid]
        memo[value.uid] = None
        producer = value.producer
        scope = None
        if value.uid in args:
            scope = ReadScope.LAUNCH
        elif value.uid in inductions:
            bounds = combined(inductions[value.uid])
            if bounds is not None:
                scope = bounds | ReadScope.ITERATION
        elif value.uid in carries:
            yielded = carries[value.uid]
            initial_scope = variation(value.initial)
            update = yielded.producer
            # The offset evaluator already uses this same recurrence proof.
            # Additionally require all non-carried inputs to be invariant:
            # an unbound induction, another carry, or a data-dependent step
            # cannot be evaluated using its first iteration as evidence.
            update_inputs = update.operands if update is not None else ()
            stable_delta = (len(update_inputs) == 2 and sum(operand is value for operand in update_inputs) == 1
                            and all(operand is value or variation(operand) == ReadScope.LAUNCH
                                    for operand in update_inputs))
            if initial_scope is not None and (yielded is value or stable_delta):
                step = affine_step(scope_evaluator(), value, yielded)
                if step is not None:
                    scope = initial_scope | (ReadScope.ITERATION if step else ReadScope.LAUNCH)
        elif producer is not None:
            if producer.opcode == 'tt.get_program_id':
                axis = producer.attrs.get('dimension', 0)
                scope = ReadScope.LAUNCH if axis in fixed or fixed and dimensions[axis] == 1 else ReadScope.CTA
            elif (source := selected(value)) is not None:
                scope = variation(source)
            elif producer.opcode in _PURE or producer.opcode.startswith('arith.'):
                scope = combined(producer.operands)
        memo[value.uid] = scope
        return scope

    def pointer_scope(value):
        """Prove one bound global root and the scope of its address offsets."""
        seen = set()
        scope = ReadScope.LAUNCH
        while value.typ.pointer and value.typ.address_space == 1 and value.uid not in seen:
            if value.uid in args:
                return value, scope
            seen.add(value.uid)
            producer = value.producer
            if producer is None:
                break
            choice = selected(value)
            if choice is not None:
                value = choice
                continue
            if producer.opcode == 'tt.addptr' and len(producer.operands) == 2:
                offset = variation(producer.operands[1])
                if offset is None:
                    break
                scope |= offset
            elif producer.opcode not in _POINTER_VIEWS or len(producer.operands) != 1:
                break
            value = producer.operands[0]
        return None

    loads = {}
    for op in program.operations:
        if op.opcode not in ('hcug.buffer_load', 'tt.load') or not op.operands or not default_cache(op):
            continue
        operands = op.operands
        if op.opcode == 'hcug.buffer_load':
            if len(operands) < 2:
                continue
            proof = pointer_scope(operands[0]) if fixed else (
                (operands[0], ReadScope.LAUNCH) if operands[0].uid in args and operands[0].typ.address_space == 1 else None)
            if proof is None:
                continue
            base, inherited = proof
            offsets = operands[1:2]
            mask_args = operands[2:3]
        else:
            proof = pointer_scope(operands[0])
            if proof is None:
                continue
            base, inherited = proof
            offsets, mask_args = (), operands[1:2]
        binding = bindings.get(base.name.lstrip('%'), {})
        if not binding.get('storage') or binding['storage'] in modified_storage:
            continue
        scope = combined([*offsets, *(v for v in mask_args if v.typ.element == 'i1')])
        if scope is not None:
            loads[op.uid] = inherited | scope
    return loads


def read_key(op, region, geometry, scopes, *, alignment=1):
    scope = scopes.get(op.uid)
    if scope is None or not isinstance(region, Region) or not region.complete or not region.spans:
        return None
    if any(row.get('unknown_control') for row in geometry):
        return None
    prefixes = ()
    if scope & ReadScope.CTA:
        prefixes += ('program_id:',)
    if scope & ReadScope.ITERATION:
        prefixes += ('iteration:',)
    if any(not symbol.startswith(prefixes) for terms, _, _ in region.spans for symbol, _ in terms):
        return None
    # Aggregate and packet admission use the same physical proof, with the
    # exact active address region of the corresponding transfer.
    return region.storage, cache_line_coverage(region.spans, alignment)


def immutable_footprint_bound(key):
    """Upper bound on the distinct lines of one certified packet identity.

    Each interval assumes its worst base phase; different affine terms may
    be disjoint. Overcount overlap rather than guessing the seed alignment.
    This is a cache capacity bound, not the number of channel transactions.
    A synthetic packet key carries no capacity proof.
    """
    if (not isinstance(key, tuple) or len(key) != 2 or not isinstance(key[0], str)
            or not key[0].startswith('global:') or key[0] == 'global:?' or not isinstance(key[1], tuple)):
        return 0
    _, coverage = key
    return CACHE_LINE_BYTES * sum((hi - lo + 2 * CACHE_LINE_BYTES - 2) // CACHE_LINE_BYTES
                                  for _, lo, hi in coverage if hi > lo)
