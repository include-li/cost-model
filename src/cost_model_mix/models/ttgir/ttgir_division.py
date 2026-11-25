"""Scope integer quotient reuse to one unbroken source arithmetic block."""
from .predicate_estimates import compile_literal


_INT_DIV = frozenset(('arith.divsi', 'arith.divui', 'arith.remsi', 'arith.remui'))


def quotient_groups(root):
    """Only identical typed operands, signedness and control region may share."""
    result = {}

    def scan(region):
        clusters = {}
        block = None
        for op in region.operations:
            if op.block != block or not op.opcode.startswith('arith.') or op.regions:
                clusters = {}
                block = op.block
            if op.opcode in _INT_DIV and len(op.operands) == 2 and len(op.results) == 1:
                key = (op.opcode[-2:], tuple(v.uid for v in op.operands), op.results[0].typ)
                group = clusters.setdefault(key, {'div':[], 'rem':[]})
                group['div' if op.opcode.startswith('arith.div') else 'rem'].append(op)
                result[op.uid] = group
            for child in op.regions:
                scan(child)
    scan(root)
    return result


def power_of_two_divisor(evaluator, op):
    divisor = compile_literal(evaluator, op.operands[1]) if len(op.operands)>1 else None
    return divisor if type(divisor) is int and divisor > 0 and divisor & (divisor-1) == 0 else None


def order_integer_quotients(hw, operations):
    """Move a shared quotient before the first remainder needing it.

    The first signed/unsigned remainder consumes just the original two
    operands. Its matching quotient therefore has all operands available
    at this position. The static group proof excludes crossing another
    region, block, memory effect or control operation.
    """
    groups = getattr(hw, 'integer_division_quotients', {})
    if not groups or not any(o.opcode in _INT_DIV for o in operations):
        return operations
    available = {o.uid for o in operations}
    seen, ordered = set(), []
    for op in operations:
        if op.uid in seen:
            continue
        group = groups.get(op.uid)
        if group and op.opcode.startswith('arith.rem') and group['div'] and not power_of_two_divisor(hw.symbolic, op):
            q = group['div'][0]
            if q.uid in available and q.uid not in seen:
                ordered.append(q)
                seen.add(q.uid)
        ordered.append(op)
        seen.add(op.uid)
    return ordered
