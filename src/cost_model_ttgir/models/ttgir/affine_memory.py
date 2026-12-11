"""Prove a single-base VMEM access with exact integer coordinate offsets."""

from dataclasses import dataclass
from functools import lru_cache, reduce
import math
from operator import or_

from .abstract_addresses import evaluate
from .coordinate_maps import coordinate_map
from .geometry import Expr, expression
from .runtime_facts import interval
from .runtime_estimates import coordinate_axes, runtime_dependent
from .scalar_literals import INTEGER_CASTS, cast_preserves_range, integer_bits, integer_bounds
from .ttgir_ir import Pointer, known


def _dot(strides, coordinate):
    return sum(s * c for s, c in zip(strides, coordinate))


def _bounds(origin, strides, shape):
    spans = [stride * (extent - 1) for stride, extent in zip(strides, shape)]
    return origin + sum(min(0, span) for span in spans), origin + sum(max(0, span) for span in spans)


def _integer_expr(item):
    if type(item) is int:
        return expression(item)
    if isinstance(item, Expr) and type(item.const) is int and all(type(s) is int for _, s in item.terms):
        return item
    return None


_LINEAR_VIEWS = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.trans', 'ttg.convert_layout'))


def _form(evaluator, value, memo):
    if value.uid not in memo:
        memo[value.uid] = None
        memo[value.uid] = _derive(evaluator, value, memo)
    return memo[value.uid]


def _derive(evaluator, value, memo):
    shape, op = value.typ.shape, value.producer
    rank = len(shape)
    if shape and value.uid in evaluator.bindings:
        return None
    if not shape or (op is not None and op.opcode == 'arith.constant' and '[' not in op.attrs.get('literal', '')):
        item = evaluate(evaluator, value, (0,) * rank)
        origin = item if isinstance(item, Pointer) and not shape else _integer_expr(item)
        return (origin, (0,) * rank) if origin is not None else None
    if op is None:
        return None
    code, inputs = op.opcode, op.operands
    if code == 'tt.make_range' and rank == 1:
        origin, strides = expression(op.attrs.get('start', 0)), (1,)
    elif code in _LINEAR_VIEWS or code in INTEGER_CASTS:
        child = _form(evaluator, inputs[0], memo)
        if child is None:
            return None
        origin, strides = child
        if code in _LINEAR_VIEWS:
            if code == 'tt.broadcast' and len(strides) != rank:
                return None
            project = coordinate_map(value)
            return origin, tuple(_dot(strides, project(tuple(int(i == axis) for i in range(rank))))
                                 for axis in range(rank))
        source_bits, bits = integer_bits(inputs[0].typ), integer_bits(value.typ)
        if not isinstance(origin, Expr):
            return None
        bounds = interval(evaluator, inputs[0]) if origin.terms else _bounds(origin.const, strides, shape)
        if not cast_preserves_range(code, bounds, source_bits, bits):
            return None
    elif code in ('arith.addi', 'arith.subi', 'arith.muli', 'tt.addptr'):
        if len(inputs) != 2 or any(arg.typ.shape != shape for arg in inputs):
            return None
        left, right = (_form(evaluator, arg, memo) for arg in inputs)
        if left is None or right is None or not isinstance(right[0], Expr):
            return None
        a, sa = left
        b, sb = right
        if code == 'tt.addptr':
            if not isinstance(a, Pointer):
                return None
            return Pointer(a.base, a.offset.plus(b), a.element_bytes, a.address_space), tuple(x + y for x, y in zip(sa, sb))
        if not isinstance(a, Expr) or any(integer_bits(arg.typ) != integer_bits(value.typ) for arg in inputs):
            return None
        if code == 'arith.muli':
            if not b.terms and not any(sb):
                origin, strides = a.times(b.const), tuple(b.const * s for s in sa)
            elif not a.terms and not any(sa):
                origin, strides = b.times(a.const), tuple(a.const * s for s in sb)
            else:
                return None
        else:
            sign = -1 if code == 'arith.subi' else 1
            origin, strides = a.plus(b.times(sign)), tuple(x + sign * y for x, y in zip(sa, sb))
    else:
        return None
    bits = integer_bits(value.typ)
    if bits is None or not 1 <= bits <= 64:
        return None
    low, high = integer_bounds(bits, signed=bits != 1)
    bounds = interval(evaluator, value) if origin.terms else _bounds(origin.const, strides, shape)
    return (origin, strides) if bounds is not None and low <= bounds[0] <= bounds[1] <= high else None


def _mask_literals(hw, mask, shape):
    if mask is None:
        return None, (1,), (1,)
    if hw.eval.bindings or runtime_dependent(mask) or mask.typ.element != 'i1' or mask.typ.shape != shape:
        return None
    axes = coordinate_axes(mask, hw.p)
    if len(axes) > 1:
        return None
    axis = next(iter(axes), None)
    extent = shape[axis] if axis is not None else 1
    if extent > 4096:
        return None
    coordinates = [tuple(i if dim == axis else 0 for dim in range(len(mask.typ.shape))) for i in range(extent)]
    bound = tuple(known(hw.eval.evaluate(mask, c)) for c in coordinates)
    if any(v not in (0, 1) for v in bound) or any(a < b for a, b in zip(bound, bound[1:])):
        return None
    return axis, bound, tuple(known(hw.symbolic.evaluate(mask, c)) for c in coordinates)


@lru_cache(maxsize=32)
def _lane_bytes(layout, strides):
    # LinearLayout composes inputs with XOR. Addition of the lane offsets
    # is exact when the lane and wave/register bits of each used axis differ.
    for axis, stride in enumerate(strides):
        bits = tuple(reduce(or_, (col[axis] for col in group), 0) for group in layout.bases[:3])
        if (bits[0] | bits[1] | bits[2]) >= layout.shape[axis] or (stride and bits[1] & (bits[0] | bits[2])):
            return None
    return tuple(_dot(strides, layout.apply(lane=lane)) for lane in range(64))


@dataclass(frozen=True)
class AffineMemory:
    pointer: Pointer
    strides: tuple
    lane_bytes: tuple
    base_bytes: Expr
    granule: int
    mask_axis: int | None
    masks: tuple
    compile_masks: tuple

    def address(self, coordinate):
        return self.pointer.offset.plus(_dot(self.strides, coordinate))

    def pointer_at(self, coordinate):
        p = self.pointer
        return Pointer(p.base, self.address(coordinate), p.element_bytes, p.address_space)

    def wave_origin(self, layout, register, wave):
        return self.base_bytes.const + self.pointer.element_bytes * _dot(self.strides, layout.apply(register, 0, wave))

    def mask_slot(self, coordinate):
        return 0 if self.mask_axis is None else coordinate[self.mask_axis]


def affine_memory(hw, typ, pointers, mask, layout):
    if not typ.shape or len(typ.shape) > 4 or hw.p.wave_size != 64:
        return None
    if any(runtime_dependent(value) for value in pointers):
        return None
    memo = {}
    base = _form(hw.eval, pointers[0], memo)
    if base is None or not isinstance(base[0], Pointer):
        return None
    pointer, strides = base
    if pointer.address_space != 1 or _integer_expr(pointer.offset) is None:
        return None
    if not strides:
        strides = (0,) * len(typ.shape)
    elif pointers[0].typ.shape != typ.shape:
        return None
    origin = pointer.offset
    offset = pointers[1]
    if offset is not None:
        form = _form(hw.eval, offset, memo)
        if form is None or not isinstance(form[0], Expr) or offset.typ.shape != typ.shape:
            return None
        origin = origin.plus(form[0])
        strides = tuple(a + b for a, b in zip(strides, form[1]))
    start, end = _bounds(origin.const, strides, typ.shape)
    if max(abs(start), abs(end)) * typ.bytes >= 1 << 50:
        return None
    lane_bytes = _lane_bytes(layout, tuple(s * typ.bytes for s in strides))
    literals = _mask_literals(hw, mask, typ.shape) if lane_bytes is not None else None
    if literals is None:
        return None
    pointer = Pointer(pointer.base, origin, typ.bytes, pointer.address_space)
    base_bytes = origin.times(typ.bytes)
    granule = math.gcd(64, *(scale for _, scale in base_bytes.terms))
    return AffineMemory(pointer, strides, lane_bytes, base_bytes, granule, *literals)
