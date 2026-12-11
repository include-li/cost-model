"""Bound SCF while control through the before/after region interfaces."""

from dataclasses import dataclass

from .analysis_context import frame_facts
from .geometry import Expr, expression
from .runtime_estimates import coordinate_axes
from .runtime_facts import AffineBinding, LoopValue, SSAValueBinding, uniform_integer
from .scalar_literals import ceil_div, integer_bits, integer_bounds, integer_value
from .ttgir_ir import Pointer, known


MAX_STATES = 128
MAX_AFFINE_STATES = 16
_REVERSE = {'lt': 'gt', 'le': 'ge', 'gt': 'lt', 'ge': 'le'}


@dataclass(frozen=True)
class WhileIterations:
    count: int
    condition: object
    yielded: tuple
    initial: dict
    steps: dict
    states: tuple | None = None

    @property
    def forwarded(self):
        return self.condition.operands[1:]

    def token(self, op, evaluator):
        return 'while-iteration:' + str(op.uid) + ':' + repr(evaluator.evaluation_epoch)

    def before_bindings(self, op, evaluator, index):
        if self.states is not None:
            return self.states[index]
        iteration = Expr.symbol(self.token(op, evaluator)) if index is None else index
        bindings = {}
        for arg in op.loop_arguments:
            initial, step = self.initial[arg.uid], self.steps[arg.uid]
            if index == 0 or step == 0:
                binding = initial
            elif step is None:
                axes = tuple(sorted(coordinate_axes(arg, evaluator.program)))
                binding = LoopValue(evaluator.fork(), arg.initial,
                                    self.token(op, evaluator) + f':{arg.uid}:{index}', axes)
            else:
                delta = iteration.times(step) if isinstance(iteration, Expr) else iteration * step
                if isinstance(initial, SSAValueBinding):
                    binding = AffineBinding(initial, delta)
                elif isinstance(initial, Pointer):
                    binding = Pointer(initial.base, initial.offset.plus(delta), initial.element_bytes, initial.address_space)
                else:
                    binding = expression(initial).plus(delta)
            bindings[arg.uid] = binding
        return bindings

    def after_bindings(self, op, before):
        return {arg.uid: before.snapshot_binding(value)
                for arg, value in zip(op.regions[1].arguments, self.forwarded)}


def _interface(op):
    if len(op.regions) != 2 or any(len(region.blocks) != 1 or not region.operations for region in op.regions):
        return None
    before, after = op.regions
    condition, yielded = before.operations[-1], after.operations[-1]
    if condition.opcode != 'scf.condition' or not condition.operands or yielded.opcode != 'scf.yield':
        return None
    if len(condition.operands) != 1 + len(after.arguments) or len(after.arguments) != len(op.results):
        return None
    if len(op.loop_arguments) != len(before.arguments) or len(op.loop_arguments) != len(yielded.operands):
        return None
    if any(arg.initial is None or arg.typ != value.typ for arg, value in zip(op.loop_arguments, yielded.operands)):
        return None
    for source, argument, result in zip(condition.operands[1:], after.arguments, op.results):
        if source.typ != argument.typ or source.typ != result.typ:
            return None
    return condition, tuple(yielded.operands)


def _affine_count(op, evaluator, condition, yielded, initial):
    predicate = condition.operands[0].producer
    if predicate is None or predicate.opcode != 'arith.cmpi' or len(predicate.operands) != 2:
        return None
    comparison = predicate.attrs.get('predicate', '')
    if len(comparison) != 3 or comparison[1:] not in _REVERSE:
        return None
    before_arguments = {arg.uid: arg for arg in op.loop_arguments}
    left, right = predicate.operands
    direction = comparison[1:]
    if left.uid in before_arguments:
        carry, limit = left, right
    elif right.uid in before_arguments:
        carry, limit = right, left
        direction = _REVERSE[direction]
    else:
        return None

    local = set()
    regions = list(op.regions)
    while regions:
        region = regions.pop()
        local.update(value.uid for value in region.arguments)
        for statement in region.operations:
            local.update(result.uid for result in statement.results)
            regions.extend(statement.regions)

    def invariant(value):
        if value.uid in local and (value.producer is None or value.producer.opcode != 'arith.constant'):
            return None
        return uniform_integer(evaluator, value)

    forwarded = dict(zip((arg.uid for arg in op.regions[1].arguments), condition.operands[1:]))

    def previous(value):
        return forwarded.get(value.uid, value)

    def delta(argument, value):
        value = previous(value)
        if value.uid == argument.uid:
            return 0
        producer = value.producer
        if not producer or producer.opcode not in ('arith.addi', 'arith.subi', 'tt.addptr'):
            return None
        a, b = (previous(operand) for operand in producer.operands)
        if a.uid == argument.uid:
            number = invariant(b)
            return -number if number is not None and producer.opcode == 'arith.subi' else number
        if producer.opcode == 'arith.addi' and b.uid == argument.uid:
            return invariant(a)
        return None

    steps = {arg.uid: delta(arg, value) for arg, value in zip(op.loop_arguments, yielded)}
    step, start, bound = steps[carry.uid], known(initial[carry.uid]), invariant(limit)
    bits = integer_bits(carry.typ)
    if step is None or bound is None or type(start) is not int or not bits:
        return None
    signed = comparison.startswith('s')
    start, bound = (integer_value(value, bits, signed=signed) for value in (start, bound))
    rising = direction.startswith('l')
    if not (step > 0 if rising else step < 0):
        return None
    distance = (bound - start if rising else start - bound) + int(direction.endswith('e'))
    count = max(0, ceil_div(distance, abs(step)))
    low, high = integer_bounds(bits, signed=signed)
    if not low <= start + count * step <= high:
        return None
    for arg in op.loop_arguments:
        step = steps[arg.uid]
        if not step or arg.typ.pointer:
            continue
        start, bits = known(initial[arg.uid]), integer_bits(arg.typ)
        if type(start) is not int or bits is None:
            steps[arg.uid] = None
            continue
        low, high = integer_bounds(bits, signed=bits != 1)
        if not low <= start + count * step <= high:
            steps[arg.uid] = None
    if steps[carry.uid] is None:
        return None
    return count, steps


def analyze_while(evaluator, op):
    cache = frame_facts(evaluator).while_iterations
    if op.uid not in cache:
        cache[op.uid] = _analyze(evaluator, op)
    return cache[op.uid]


def _analyze(evaluator, op):
    ports = _interface(op)
    if ports is None:
        return None, {'source': 'unsupported SCF while region interface'}
    condition, yielded = ports
    initial = {arg.uid: evaluator.snapshot_binding(arg.initial) for arg in op.loop_arguments}
    shape = WhileIterations(0, condition, yielded, initial, {})
    states = []
    current = initial
    for index in range(MAX_STATES + 1):
        before = evaluator.fork(current, evaluator.evaluation_epoch + ((op.uid, 'while-before', index),))
        test = known(before.evaluate(condition.operands[0]))
        if test == 0:
            plan = WhileIterations(index, condition, yielded, initial, {}, tuple((*states, current)))
            return plan, {'source': 'evaluated SCF before/after transfers through the exit test'}
        if test != 1:
            return None, {'source': 'unresolved SCF while predicate', 'verified_iterations': index}
        if index == 0:
            affine = _affine_count(op, evaluator, condition, yielded, initial)
            if affine is not None and affine[0] > MAX_AFFINE_STATES:
                count, steps = affine
                plan = WhileIterations(count, condition, yielded, initial, steps)
                return plan, {'source': 'monotone SCF while recurrence with invariant step and no wrap'}
        if index == MAX_STATES:
            break
        states.append(current)
        after = before.fork(shape.after_bindings(op, before),
                            evaluator.evaluation_epoch + ((op.uid, 'while-after', index),))
        current = {arg.uid: after.snapshot_binding(value) for arg, value in zip(op.loop_arguments, yielded)}
    return None, {'source': 'SCF while transfer budget exhausted', 'verified_iterations': MAX_STATES}
