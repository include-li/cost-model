"""Compile the logical view projection once; no ownership or data estimates."""

VIEWS = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape',
                   'tt.trans', 'ttg.convert_layout', 'tt.bitcast', 'arith.extsi',
                   'arith.extui', 'arith.trunci', 'arith.index_cast',
                   'arith.extf', 'arith.truncf'))


def coordinate_map(value):
    """Output coordinate -> first operand coordinate, with specialized closures."""
    cached = getattr(value, 'logical_coordinate_map', None)
    if cached is not None:
        return cached
    op = value.producer
    source = op.operands[0]
    code = op.opcode
    if code in ('tt.splat', 'tt.broadcast'):
        shape = source.typ.shape
        mapping = (lambda c: tuple(0 if n == 1 else x for x, n in zip(c, shape))) if shape else (lambda c: ())
    elif code == 'tt.expand_dims':
        axis = op.attrs.get('axis', 0)
        mapping = lambda c: c[:axis] + c[axis + 1:]
    elif code == 'tt.reshape':
        output_shape, input_shape = value.typ.shape, source.typ.shape
        def mapping(c):
            flat = 0
            for x, n in zip(c, output_shape):
                flat = flat * n + x
            result = []
            for n in reversed(input_shape):
                result.append(flat % n)
                flat //= n
            return tuple(reversed(result))
    elif code == 'tt.trans':
        order = tuple(op.attrs.get('order', reversed(range(len(value.typ.shape)))))
        def mapping(c):
            result = [0] * len(c)
            for index, axis in enumerate(order):
                result[axis] = c[index]
            return tuple(result)
    else:
        mapping = lambda c: c
    value.logical_coordinate_map = mapping
    return mapping


def mapped_coordinate(value, coordinate):
    return coordinate_map(value)(coordinate)
