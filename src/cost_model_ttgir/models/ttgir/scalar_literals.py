"""Shared scalar equations for exact known operands."""

import operator


INTEGER_CASTS = frozenset(('arith.trunci', 'arith.extsi', 'arith.extui',
                           'arith.index_cast', 'arith.index_castui'))


def integer_bits(typ):
    if typ.element == 'index':
        return 32  # TritonHCUGPUToLLVM overrides the index width on HCU.
    return typ.bits if typ.element.startswith('i') and typ.element[1:].isdigit() else None


def integer_bounds(bits, *, signed=True):
    return (-(1 << (bits - 1)), (1 << (bits - 1)) - 1) if signed else (0, (1 << bits) - 1)


def integer_value(value, bits, *, signed=None):
    if type(value) not in (int, bool):
        return None
    if signed is None:
        signed = bits != 1  # Preserve the usual Boolean representation of i1.
    value &= (1 << bits) - 1
    return value - (1 << bits) if signed and value >= (1 << (bits - 1)) else value


def cast_literal(opcode, value, source_bits, result_bits):
    if source_bits is None or result_bits is None:
        return None
    if result_bits > source_bits:
        value = integer_value(value, source_bits, signed=opcode in ('arith.extsi', 'arith.index_cast'))
    return integer_value(value, result_bits)


def cast_preserves_range(opcode, bounds, source_bits, result_bits):
    if source_bits is None or result_bits is None:
        return False
    if source_bits == result_bits:
        return True
    if bounds is None or None in bounds:
        return False
    width = min(source_bits, result_bits)
    signed = (width != 1 if result_bits < source_bits else
              opcode in ('arith.extsi', 'arith.index_cast'))
    low, high = integer_bounds(width, signed=signed)
    return low <= bounds[0] <= bounds[1] <= high


def ceil_div(numerator, denominator):
    return -(-numerator // denominator)


def for_trip_count(bounds, bits, *, unsigned=False):
    if bits is None or any(type(value) not in (int, bool) for value in bounds):
        return None, bounds
    start, stop, step = values = [integer_value(value, bits, signed=not unsigned) for value in bounds]
    if step <= 0:
        return None, values
    count = max(0, ceil_div(stop - start, step))
    low, high = integer_bounds(bits, signed=not unsigned)
    return (count if low <= start + count * step <= high else None), values


def trunc_div(left, right):
    quotient = abs(left) // abs(right)
    return -quotient if (left < 0) != (right < 0) else quotient


_BINARY = {
    'addi': operator.add, 'subi': operator.sub, 'muli': operator.mul,
    'divsi': trunc_div, 'divui': operator.floordiv, 'floordivsi': operator.floordiv,
    'ceildivsi': ceil_div, 'ceildivui': ceil_div,
    'remsi': lambda x, y: x - trunc_div(x, y) * y, 'remui': operator.mod,
    'andi': operator.and_, 'ori': operator.or_, 'xori': operator.xor,
    'shli': operator.lshift, 'shrui': operator.rshift, 'shrsi': operator.rshift,
    'minsi': min, 'minui': min, 'maxsi': max, 'maxui': max,
    'addf': operator.add, 'subf': operator.sub, 'mulf': operator.mul, 'divf': operator.truediv,
    'maxnumf': max, 'minnumf': min,
}
_SHIFTS = frozenset(('shli', 'shrsi', 'shrui'))
_SIGNED_DIVISIONS = frozenset(('divsi', 'ceildivsi', 'floordivsi'))


def binary_literal(opcode, left, right, bits=None):
    opcode = opcode.removeprefix('arith.')
    equation = _BINARY.get(opcode)
    if equation is None:
        return None
    if bits is not None:
        signed = not opcode.endswith('ui')
        left = integer_value(left, bits, signed=signed)
        right = integer_value(right, bits, signed=signed and opcode not in _SHIFTS)
        if left is None or right is None:
            return None
        if opcode in _SHIFTS and not 0 <= right < bits:
            return None
        if opcode in _SIGNED_DIVISIONS and left == -(1 << (bits - 1)) and right == -1:
            return None
    try:
        result = equation(left, right)
    except (ArithmeticError, ValueError, TypeError):
        return None
    return integer_value(result, bits) if bits is not None else result


def comparison_literal(predicate, left, right, bits=None):
    if bits is not None:
        signed = predicate.startswith('s')
        left = integer_value(left, bits, signed=signed)
        right = integer_value(right, bits, signed=signed)
        if left is None or right is None:
            return None
    if predicate in ('eq', 'oeq', 'ueq'): return int(left == right)
    if predicate in ('ne', 'one', 'une'): return int(left != right)
    if predicate.endswith('lt'): return int(left < right)
    if predicate.endswith('le'): return int(left <= right)
    if predicate.endswith('gt'): return int(left > right)
    if predicate.endswith('ge'): return int(left >= right)
    return None
