"""Bounded source-only transfer of scalar integer SCF loop carries."""
from contextvars import ContextVar
from dataclasses import dataclass

from .ttgir_ir import known

MAX_STEPS = 128
_remaining = ContextVar('static_integer_loop_remaining', default=None)


def scalar_integer(value):
    return not value.typ.shape and not value.typ.pointer and value.typ.element in ('i1', 'i8', 'i16', 'i32', 'i64')


@dataclass(frozen=True)
class IntegerLoop:
    states: tuple
    final: tuple


def resolve(evaluator, op, count, proof):
    """Instantiate a finite scalar transfer only with proved operands.

    Both unknown values and exhausted budgets decline the proof. The caller
    keeps its ordinary symbolic behavior. No tensor values are materialized.
    """
    if (evaluator.static_memory is None or evaluator.symbolic_runtime or op.opcode != 'scf.for'
            or not op.loop_arguments or not all(scalar_integer(v) for v in op.loop_arguments)
            or len(op.regions) != 1 or len(op.regions[0].blocks)>1 or count is None
            or not 0 <= count <= MAX_STEPS):
        return None
    bounds = tuple(known(v) for v in proof.get('bounds', ()))
    if len(bounds) != 3 or not all(type(v) is int for v in bounds):
        return None
    terminal = op.regions[0].operations[-1]
    if (terminal.opcode != 'scf.yield' or len(terminal.operands) != len(op.loop_arguments)
            or not all(scalar_integer(v) for v in terminal.operands)):
        return None
    from .abstract_addresses import evaluate
    values = tuple(known(evaluate(evaluator, arg.initial)) for arg in op.loop_arguments)
    if not all(type(v) is int for v in values):
        return None
    budget = _remaining.get()
    token = None
    if budget is None:
        budget = [4096]
        token = _remaining.set(budget)
    try:
        if count > budget[0]:
            return None
        budget[0] -= count
        states = []
        start, _, step = bounds
        for iteration in range(count):
            bindings = {v.uid:n for v,n in zip(op.loop_arguments, values)}
            bindings[op.induction.uid] = start + iteration * step
            states.append(bindings)
            child = evaluator.fork(bindings, evaluator.evaluation_epoch + ((op.uid, 'integer-transfer', iteration),))
            values = tuple(known(evaluate(child, v)) for v in terminal.operands)
            if not all(type(v) is int for v in values):
                return None
        return IntegerLoop(tuple(states), values)
    finally:
        if token is not None:
            _remaining.reset(token)
