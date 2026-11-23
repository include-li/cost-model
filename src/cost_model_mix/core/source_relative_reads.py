"""Affine byte identities for private immutable reads in replicated CTA replay.

One concrete geometry class representative says nothing about equality across
its PIDs. Record a uniform SSA-proved byte translation, and substitute only
a real counted-loop occurrence. No payload, profiler hit rate, or backing
instruction from a candidate is part of this proof.
"""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass

from ..models.ttgir.geometry import Expr
from ..models.ttgir.memory_access import default_cache
from .memory import CACHE_LINE_BYTES, Region, cache_line_coverage

_PID = 'program_id:'
_REPEAT = 'private-read-repeat:'


@dataclass(frozen=True)
class PrivateReadProjection:
    storage: str
    spans: tuple
    alignment: int
    repeats: tuple

    def bind(self, occurrences):
        if any(name not in occurrences for name, _ in self.repeats):
            return None
        offset = sum(scale * occurrences[name] for name, scale in self.repeats)
        spans = tuple((terms, lo + offset, hi + offset) for terms, lo, hi in self.spans)
        return self.storage, cache_line_coverage(spans, self.alignment)

    def line_bound(self):
        # A proved common translation preserves relative gaps for every
        # CTA and iteration. No specific ABI line phase is required here.
        return CACHE_LINE_BYTES * sum((hi - lo + 2 * CACHE_LINE_BYTES - 2) // CACHE_LINE_BYTES
                                      for _, lo, hi in cache_line_coverage(self.spans, 1))


@dataclass(frozen=True)
class AffineShape:
    """One uniform actor translation plus a range of lane-relative offsets."""
    slope: Expr
    lo: int
    hi: int

    def plus(self, other):
        return AffineShape(self.slope.plus(other.slope), self.lo + other.lo, self.hi + other.hi)

    def scaled(self, factor):
        low, high = sorted((self.lo * factor, self.hi * factor))
        return AffineShape(self.slope.times(factor), low, high)


class PrivateReadFrame:
    """A shape proof with symbolic grid IDs and exact counted-loop variables."""
    def __init__(self, window, evaluator=None):
        self.window = window
        self.eval = window.eval if evaluator is None else evaluator
        self._affine = {}
        self._cache_line_bound = {}
        self._loops = {}
        self._masked = {}

    def loop(self, operation, bounds, representative, period, repeats, token):
        # A finite count at one PID is insufficient. Require equal literal
        # bounds in the enclosing symbolic frame, not just equal trip counts.
        if operation.opcode != 'scf.for' or operation.induction is None or representative is None:
            return None
        if operation.uid not in self._loops:
            ranges = [self.interval(v) for v in operation.bounds]
            self._loops[operation.uid] = (tuple(r[0] for r in ranges) if len(ranges) == 3 and
                                         all(r is not None and r[0] == r[1] and type(r[0]) is int for r in ranges)
                                         else None)
        if self._loops[operation.uid] != tuple(bounds or ()) or not bounds:
            return None
        lower, upper, step = bounds
        if (not all(type(n) is int for n in (lower, upper, step, representative, period, repeats))
                or min(step, period, repeats) <= 0 or operation.induction.typ.element not in ('i32', 'i64')):
            return None
        first = lower + step * representative
        last = first + (repeats - 1) * period * step
        sign = 1 << (operation.induction.typ.bits - 1)
        if not -sign <= lower <= first <= last < upper < sign or last + step >= sign:
            return None
        index = Expr(first)
        extent = dict(getattr(self.eval, 'symbol_bounds', {}))
        if repeats > 1:
            index = index.plus(Expr.symbol(token).times(period * step))
            extent[token] = 0, repeats - 1
        child = self.eval.fork({operation.induction.uid: index}, self.eval.evaluation_epoch + ((operation.uid, representative),))
        child.symbol_bounds = extent
        # AccessWindow memoizes by evaluator identity; keep every distinct
        # frame reachable while the launch facts and memo are in use.
        self.window.frames.append(child)
        return PrivateReadFrame(self.window, child)

    def interval(self, value):
        return self.window.interval(self.eval, value)

    def shape(self, value):
        if value.uid not in self._affine:
            self._affine[value.uid] = None
            self._affine[value.uid] = self._form(value)
        return self._affine[value.uid]

    def _form(self, value):
        bounds = self.interval(value)
        if bounds is None or any(type(v) is not int for v in bounds):
            return None  # includes a possible signed-i32 overflow
        if bounds[0] == bounds[1]:
            return AffineShape(Expr(), *bounds)
        if value.uid in self.eval.bindings:
            item = self.eval.bindings[value.uid]
            return (AffineShape(Expr(0, item.terms), item.const, item.const)
                    if isinstance(item, Expr) and type(item.const) is int else None)
        op = value.producer
        if op is None:
            return None
        code, args = op.opcode, op.operands
        if code == 'tt.get_program_id':
            axis = op.attrs.get('dimension', 0)
            return AffineShape(Expr.symbol(_PID + str(axis)), 0, 0) if type(axis) is int and 0 <= axis < 3 else None
        if code in ('tt.make_range', 'arith.constant'):
            return AffineShape(Expr(), *bounds)
        if (code in self.window.forwards or code in ('arith.extsi', 'arith.extui', 'arith.trunci', 'arith.index_cast')) and len(args) == 1:
            # AccessWindow has rejected reinterpretations or overflow in
            # the allowed actor range. A pure layout view only permutes or
            # selects a subset of the lane-relative values.
            return self.shape(args[0])
        if code in ('arith.addi', 'arith.subi') and len(args) == 2:
            a, b = (self.shape(v) for v in args)
            return a.plus(b.scaled(-1 if code == 'arith.subi' else 1)) if a is not None and b is not None else None
        if code == 'arith.muli' and len(args) == 2:
            for data, factor in (args, args[::-1]):
                factor_range = self.interval(factor)
                if factor_range is not None and factor_range[0] == factor_range[1] and type(factor_range[0]) is int:
                    shape = self.shape(data)
                    return None if shape is None else shape.scaled(factor_range[0])
        return None

    def known_actors(self, shape):
        extents = getattr(self.eval, 'symbol_bounds', {})
        return shape is not None and all(type(step) is int and
            (name in ('program_id:0', 'program_id:1', 'program_id:2') or name.startswith(_REPEAT) and name in extents)
            for name, step in shape.slope.terms)

    def cache_line_bound(self, op):
        if op.uid not in self._cache_line_bound:
            self._cache_line_bound[op.uid] = self._line_bound(op)
        return self._cache_line_bound[op.uid]

    def _line_bound(self, op):
        """Bound interference, even when no precise read identity exists.

        Raw buffer masks can suppress any subset, but cannot add addresses.
        For unprojected scalar traffic prove the entire CTA uses one scalar
        pointer chain; this is a line bound, not a cacheability/SMEM claim.
        """
        if not default_cache(op) or not op.operands:
            return 0
        store = op.opcode in ('hcug.buffer_store', 'tt.store')
        if not store and len(op.results) != 1:
            return 0
        if op.opcode in ('hcug.buffer_load', 'hcug.buffer_store'):
            first = int(store)
            if len(op.operands) < first + 2:
                return 0
            base, offset = op.operands[first:first + 2]
            typ = (op.operands[0] if store else op.results[0]).typ
            if not base.argument or base.typ.shape or base.typ.address_space != 1 or base.typ.loaded().bytes != typ.bytes:
                return 0
            absolute = self.interval(offset)
            shape = self.shape(offset)
            if (not self.known_actors(shape) or absolute is None or absolute[0] < 0
                    or typ.bytes * (absolute[1] + 1) > (1 << 31) - 2):
                return 0
            n = (shape.hi - shape.lo + 1) * typ.bytes
            return CACHE_LINE_BYTES * ((n + 2 * CACHE_LINE_BYTES - 2) // CACHE_LINE_BYTES)
        if op.opcode not in ('tt.load', 'tt.store') or len(op.operands) < 1 + int(store):
            return 0
        typ = (op.operands[1] if store else op.results[0]).typ
        pointer = op.operands[0]
        if typ.shape or not 0 < typ.bytes <= CACHE_LINE_BYTES:
            return 0
        seen = set()
        while (pointer.uid not in seen and not pointer.typ.shape and pointer.typ.address_space == 1
               and pointer.typ.loaded().bytes == typ.bytes):
            if pointer.argument:
                natural = pointer.alignment % typ.bytes == 0 and CACHE_LINE_BYTES % typ.bytes == 0
                return CACHE_LINE_BYTES if natural else 2 * CACHE_LINE_BYTES
            seen.add(pointer.uid)
            step = pointer.producer
            if (step is None or step.opcode != 'tt.addptr' or len(step.operands) != 2
                    or step.operands[1].typ.shape or not self.known_actors(self.shape(step.operands[1]))):
                return 0
            pointer = step.operands[0]
        return 0

    def mask_all(self, value):
        if value.uid not in self._masked:
            self._masked[value.uid] = False
            self._masked[value.uid] = self._mask_all(value)
        return self._masked[value.uid]

    def _mask_all(self, value):
        op = value.producer
        if value.typ.element != 'i1' or op is None or value.uid in self.eval.bindings:
            return False
        code, args = op.opcode, op.operands
        if code == 'arith.constant':
            return op.attrs.get('literal') in ('true', 'dense<true>', '1', 'dense<1>')
        if code in self.window.forwards and len(args) == 1:
            return self.mask_all(args[0])
        if code == 'arith.andi' and len(args) == 2:
            return all(self.mask_all(v) for v in args)
        if code != 'arith.cmpi' or len(args) != 2:
            return False
        a, b = (self.interval(v) for v in args)
        if a is None or b is None:
            return False
        pred = op.attrs.get('predicate', '')
        if pred.startswith('u') and min(a[0], b[0]) < 0:
            return False
        if pred in ('sgt', 'ugt', 'sge', 'uge'):
            a, b = b, a
        if pred in ('slt', 'ult', 'sgt', 'ugt'):
            return a[1] < b[0]
        if pred in ('sle', 'ule', 'sge', 'uge'):
            return a[1] <= b[0]
        return pred == 'eq' and a[0] == a[1] == b[0] == b[1]

    def project(self, op, region, pid, alignment, *, capacity_only=False):
        store = capacity_only and op.opcode == 'hcug.buffer_store'
        first_operand = int(store)
        if ((not store and op.opcode != 'hcug.buffer_load') or not default_cache(op)
                or not isinstance(region, Region) or not region.complete
                or not region.spans or not region.storage.startswith('global:') or region.storage.endswith(':?')
                or len(op.operands) < first_operand + 2 or (not store and len(op.results) != 1)
                or not op.operands[first_operand].argument
                or any(type(n) is not int for n in pid)):
            return None
        for terms, lo, hi in region.spans:
            if terms or type(lo) is not int or type(hi) is not int or not 0 <= lo < hi:
                return None  # cannot deproject an already-symbolic or incomplete representative
        offset = op.operands[first_operand + 1]
        bound, shape = self.interval(offset), self.shape(offset)
        width = (op.operands[0] if store else op.results[0]).typ.bytes
        if (bound is None or not self.known_actors(shape) or bound[0] < 0 or width not in (1, 2, 4, 8)
                or width * (bound[1] + 1) > (1 << 31) - 2):
            return None  # no descriptor overflow or masked-offset sentinel alias
        if len(op.operands) > first_operand + 2 and not self.mask_all(op.operands[first_operand + 2]):
            return None  # must prove every lane predicate across the translated domain
        pid_terms, repeats, origin = [], [], 0
        for name, step in shape.slope.terms:
            if type(step) is not int:
                return None
            if name.startswith(_PID):
                axis = int(name[len(_PID):])
                if not 0 <= axis < len(pid):
                    return None
                origin += pid[axis] * step * width
                pid_terms.append((name, step * width))
            elif name.startswith(_REPEAT) and name in getattr(self.eval, 'symbol_bounds', {}):
                repeats.append((name, step * width))
            else:
                return None
        merged = tuple((tuple(pid_terms), lo - origin, hi - origin) for _, lo, hi in region.spans)
        return PrivateReadProjection(region.storage, merged, alignment, tuple(repeats))


def repeat_token(op, representative):
    return _REPEAT + str(op.uid) + ':' + str(representative)


def private_read_covers(projected):
    """Bounded line-cover witnesses across physical packet widths.

    Each interval is guaranteed on the same storage and affine PID terms;
    a cache-line phase is never inferred from a class representative. A
    witness may use one covering fill or adjacent subranges. This only
    supplies candidate edges: replay must establish every fill separately.
    """
    families = defaultdict(list)
    for key, token in projected.items():
        storage, spans = key
        if len(spans) == 1:
            terms, lo, hi = spans[0]
            if hi > lo:
                families[storage, terms].append((lo, hi, token))
    witnesses = {}
    for intervals in families.values():
        if len(intervals) < 2:
            continue
        intervals.sort()
        by_start = defaultdict(list)
        starts, prefix = [], []
        best = ()
        for lo, hi, token in intervals:
            by_start[lo].append((hi, token))
            starts.append(lo)
            # Keep an alternative for the case where the prefix's best
            # interval is the read that seeks a distinct predecessor.
            best = tuple(sorted((*best, (-hi, token)))[:2])
            prefix.append(best)
        for lo, hi, token in intervals:
            result = []
            for end, source in prefix[bisect_right(starts, lo) - 1]:
                if source != token and -end >= hi:
                    result.append((source,))
                    break
            parts, end = [], lo
            while end < hi and len(parts) < 4:
                next_range = next(((stop, source) for stop, source in reversed(by_start.get(end, ()))
                                   if end < stop <= hi and source != token), None)
                if next_range is None:
                    break
                end, source = next_range
                parts.append(source)
            if end == hi and len(parts) > 1:
                result.append(tuple(parts))
            if result:
                witnesses[token] = tuple(result)
    return witnesses
