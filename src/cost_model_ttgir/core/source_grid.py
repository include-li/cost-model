"""TTGIR-only launch service separated from a CTA's local completion clocks."""
from collections import Counter, defaultdict
from itertools import groupby
import math

from ..models.grid_domain import coordinates
from ..models.ttgir.geometry import Expr
from ..models.ttgir.memory_access import default_cache
from ..models.ttgir.runtime_facts import AffineBinding, SSAValueBinding
from ..models.ttgir.ttgir_ir import Evaluator
from ..models.ttgir.scalar_literals import INTEGER_CASTS, cast_preserves_range, integer_bits, integer_bounds
from .algebra import Flow, Loop, Work, work_totals
from .control import loop_bindings
from .memory import storage_byte_offset


class AccessWindow:
    """Small integer interval pass in a symbolic, full-launch TTGIR frame.

    Only ordinary raw-buffer requests with an ABI-bound scalar base, bounded
    byte offsets and disjoint read/write storage are eligible. No actual
    data, candidate LLIR, ISA or cache hits enter the proof.
    """
    forwards = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape',
                          'tt.trans', 'tt.split', 'ttg.convert_layout'))
    arithmetic = frozenset(('arith.addi', 'arith.subi', 'arith.muli', 'arith.andi', 'arith.remui',
                            'arith.divui', 'arith.remsi', 'arith.divsi', 'arith.minsi', 'arith.maxsi',
                            'arith.minui', 'arith.maxui'))

    def __init__(self, program, instance, grid):
        self.program = program
        self.instance = instance
        self.grid = tuple(grid)
        self.bindings = instance.get('provenance', {}).get('compiler_buffer_bindings', {})
        self.eval = Evaluator(program, instance.get('sizes', {}), coordinates(None, grid), grid)
        self.memo = {}
        self.frames = [self.eval]  # Frame identities in memo keys remain live.
        self.spans = {}
        self.complete = False

    def expr(self, evaluator, expression):
        if type(expression) is int:
            return expression, expression
        if not isinstance(expression, Expr):
            return None
        ranges = {f'program_id:{i}': (0, n - 1) for i, n in enumerate(evaluator.grid)}
        ranges.update(getattr(evaluator, 'symbol_bounds', {}))
        lo = hi = expression.const
        for name, coeff in expression.terms:
            if name not in ranges:
                return None
            ends = [coeff * x for x in ranges[name]]
            lo += min(ends)
            hi += max(ends)
        return lo, hi

    def binding(self, evaluator, bound):
        if isinstance(bound, AffineBinding):
            base, step = self.binding(evaluator, bound.source), self.expr(evaluator, bound.delta)
            return None if base is None or step is None else (base[0] + step[0], base[1] + step[1])
        if type(bound) is SSAValueBinding:
            return self.interval(bound.evaluator, bound.value)
        return self.expr(evaluator, bound)

    def interval(self, evaluator, value):
        key = id(evaluator), value.uid
        if key not in self.memo:
            self.memo[key] = None
            bounds = self._interval(evaluator, value)
            # Keep modular wrap and signed reinterpretation out of base
            # windows; do not turn overflow into a smaller access window.
            bits = integer_bits(value.typ)
            if bounds is not None and bits is not None:
                low, high = integer_bounds(bits, signed=bits != 1)
                if low <= bounds[0] <= bounds[1] <= high:
                    self.memo[key] = bounds
        return self.memo[key]

    def _interval(self, evaluator, value):
        if value.uid in evaluator.bindings:
            return self.binding(evaluator, evaluator.bindings[value.uid])
        op = value.producer
        if op is None or op.opcode in ('tt.get_program_id', 'tt.get_num_programs', 'arith.constant'):
            if op is not None and '[' in op.attrs.get('literal', ''):
                return None
            result = evaluator.evaluate(value, (0,) * len(value.typ.shape))
            return self.expr(evaluator, result)
        code = op.opcode
        if code == 'tt.make_range':
            return op.attrs['start'], op.attrs['end'] - 1
        if code in self.forwards:
            return self.interval(evaluator, op.operands[0])
        if code in INTEGER_CASTS:
            source = op.operands[0]
            bounds = self.interval(evaluator, source)
            return bounds if cast_preserves_range(code, bounds, integer_bits(source.typ), integer_bits(value.typ)) else None
        if code == 'tt.join' and len(op.operands) == 2:
            a, b = (self.interval(evaluator, v) for v in op.operands)
            return (min(a[0], b[0]), max(a[1], b[1])) if a is not None and b is not None else None
        if code == 'arith.select' and len(op.operands) == 3:
            a, b = (self.interval(evaluator, v) for v in op.operands[1:])
            return (min(a[0], b[0]), max(a[1], b[1])) if a is not None and b is not None else None
        if code not in self.arithmetic or len(op.operands) != 2:
            return None
        a, b = (self.interval(evaluator, v) for v in op.operands)
        if a is None or b is None:
            return None
        lo, hi = a
        bot, top = b
        if code == 'arith.addi':
            return lo + bot, hi + top
        if code == 'arith.subi':
            return lo - top, hi - bot
        if code == 'arith.muli':
            endpoints = [x * y for x in a for y in b]
            return min(endpoints), max(endpoints)
        if code[-2:] == 'ui' and min(lo, bot) < 0:
            return None
        if code.startswith('arith.min'):
            return min(lo, bot), min(hi, top)
        if code.startswith('arith.max'):
            return max(lo, bot), max(hi, top)
        if code == 'arith.andi' and bot == top and bot >= 0:
            return 0, bot
        if lo >= 0 and bot == top and bot > 0:
            if code.startswith('arith.div'):
                return lo // bot, hi // bot
            if code.startswith('arith.rem'):
                return (lo % bot, hi % bot) if lo // bot == hi // bot else (0, bot - 1)
        return None

    def record(self, evaluator, op):
        store = op.opcode == 'hcug.buffer_store'
        start = 1 if store else 0
        if len(op.operands) < start + 2:
            return False
        base, offset = op.operands[start:start + 2]
        value = op.operands[0] if store else op.results[0]
        bound = self.bindings.get(base.name.lstrip('%')) if base.argument and base.typ.pointer else None
        # Explicit bypass/cache policies and volatile accesses are not the
        # same memory service condition as a default coherent raw descriptor.
        if not bound or not bound.get('storage') or base.typ.loaded().bytes != value.typ.bytes or not default_cache(op):
            return False
        limits = self.interval(evaluator, offset)
        if limits is None or limits[0] < 0:
            return False
        width = value.typ.bytes
        origin = storage_byte_offset(self.instance, base.name, width)
        lo, hi = origin + width * limits[0], origin + width * (limits[1] + 1)
        if lo < 0 or hi - origin >= (1 << 31):
            return False  # HCU raw-buffer byte offset is signed-i32 bounded.
        key = bound['storage'], 'store' if store else 'load'
        a, b = self.spans.get(key, (lo, hi))
        self.spans[key] = min(a, lo), max(b, hi)
        return True

    def region(self, evaluator, region):
        for op in region.operations:
            code = op.opcode
            if code in ('hcug.buffer_load', 'hcug.buffer_store'):
                if not self.record(evaluator, op):
                    return False
            elif code in ('tt.load', 'tt.store'):
                # Explicit address space 3 cannot touch global backing.
                if not op.operands or op.operands[0].typ.address_space != 3:
                    return False
            elif ('atomic' in code or 'async' in code or 'load_to_local' in code or
                  code in ('tt.call', 'tt.extern_elementwise', 'tt.elementwise_inline_asm')):
                return False
            elif code == 'scf.while':
                return False  # Even a zero-trip while enters its before region.
            elif code == 'scf.for':
                count, proof = evaluator.loop_count(op)
                if count == 0:
                    continue
                if count is None:
                    return False
                bindings, bounds, _ = loop_bindings(self.program, op, evaluator, int(count), proof)
                child = evaluator.fork(bindings, evaluator.evaluation_epoch + ((op.uid, 'launch-window'),))
                child.symbol_bounds = bounds
                self.frames.append(child)
                if not self.region(child, op.regions[-1]):
                    return False
                continue
            if any(not self.region(evaluator, sub) for sub in op.regions):
                return False
        return True

    def prove(self):
        self.complete = bool(self.bindings) and self.region(self.eval, self.program.root)
        if not self.complete:
            return None
        owners = defaultdict(set)
        size = Counter()
        for (storage, mode), (lo, hi) in self.spans.items():
            owners[mode].add(storage)
            size[mode] += 64 * ((hi - lo + 126) // 64)  # Unknown line base phase.
        if not size['load'] or owners['load'] & owners['store']:
            return None
        return dict(size)



def proved_backing_service(work):
    """Remove service attributed only to possible masks/coordinate classes."""
    total, optional = Counter(), Counter()
    for charge in work.backing_charges:
        total[charge.port] += charge.bytes
        optional[charge.port] += charge.bytes if charge.conditional else charge.scenario_only_bytes
    return {port: ticks * max(0., 1 - optional[port] / total[port]) if total[port] else ticks
            for port, ticks in work.services.items() if port.startswith('MEMORY_')}


def weighted_memory_service(totals, blocks):
    service = Counter()
    for work, weight in totals:
        for channel, ticks in work.items():
            if channel.startswith('MEMORY_'):
                service[channel] += blocks * weight * ticks
    return dict(service)

def compose(calibration, domains, grid, local_ticks, windows, *, totals=None):
    """The backing-work bound precedes any chronological cache credits."""
    rows = totals if totals is not None else (work_totals(nodes) for nodes, _ in domains)
    service = weighted_memory_service(((row, weight) for (_, weight), row in zip(domains, rows)), math.prod(grid))
    evidence = {'local_replay_ticks': local_ticks, 'streaming_grid_memory_service_ticks': dict(service),
                'memory_overlap_contract': 'CTA dependency/issue replay and independent whole-grid channels'}
    if windows:
        limit = resident_capacity(calibration)
        # An address-span bound alone neither schedules the fills nor orders
        # their reads. Keep it for local causal read proofs and diagnostics;
        # only the device calendar can debit traffic from the backing port.
        evidence['launch_footprint'] = {'line_window_bytes': dict(windows), 'capacity_bytes': limit,
                                        'fits': sum(windows.values()) <= limit}
    evidence['grid_memory_service_ticks'] = dict(service)
    return max([local_ticks, *service.values()]), evidence


def fixed_case_memory_service(nodes, blocks, visits, *, measure=None, min_paths=False):
    """Apply reachable visit counts to symbolic per-access channel work.

    Regions that share a source op may use different packet shapes. Take
    their maximum per visit before applying the launch-wide count. Work
    without a source identity keeps its original launch envelope.
    """
    channels = defaultdict(Counter)
    measure = measure or (lambda work: work.services)

    def collect(body):
        for uid, batch in groupby(body, key=lambda node: node.source_operation if isinstance(node, Work) else None):
            if uid in visits:
                amount = Counter()
                for work in batch:
                    amount.update({key: cost for key, cost in measure(work).items() if key.startswith('MEMORY_')})
                channels[uid] |= amount
                continue
            for node in batch:
                if isinstance(node, Loop) and node.count:
                    collect(node.body)
                elif isinstance(node, Flow):
                    for _, arm, _ in node.blocks:
                        collect(arm)

    collect(nodes)
    service = Counter({
        port: amount * blocks
        for port, amount in work_totals(nodes, include=lambda work: work.source_operation not in visits,
                                        measure=measure, min_paths=min_paths).items()
        if port.startswith('MEMORY_')
    })
    for uid, amounts in channels.items():
        for port, amount in amounts.items():
            service[port] += amount * visits[uid]
    return dict(service)


def resident_capacity(calibration):
    plateaus = calibration.cache_knees.get('platform_ends', ())
    return min(calibration.contract.l2_bytes, plateaus[1]) if len(plateaus) > 1 else 0
