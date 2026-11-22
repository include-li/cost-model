"""Match an isolated sustained VMEM feed to a TTGIR-only launch.

This is narrower than a bandwidth correction by opcode or wave count: prove
one raw-buffer read stream, rectangular lane/packet ownership, separable
bounded addresses, and the measured adjacent-column launch traversal. Keep
ordinary service when any domain, including a masked edge, cannot match.
"""
from dataclasses import dataclass, replace
import math
import re
from itertools import product

from ..models.ttgir.geometry import Expr
from ..models.ttgir.ttgir_ir import Evaluator
from ..models.ttgir.vmem_strided_feed import ROWS, ROW_BYTES, PROBE_CTAS, PITCHES, PHASES, WAVES, WIDTHS
from .algebra import Work
from .source_device_packets import device_stream, packet_proof
from .source_grid import AccessWindow


HBM = 'MEMORY_HBM'
BYPASS = re.compile(r'\b(?:volatile|isVolatile|cacheModifier|evictionPolicy|glc|slc|dlc|cv|cg|cs|wt|wb)\b')


@dataclass(frozen=True)
class Rectangle:
    uid: int
    pitch: int
    alignment: int
    waves: int
    columns: int
    element_bytes: int


def separable(window, value, memo):
    """An affine tile offset plus a scalar CTA origin, no wrap/case mixing."""
    if value.uid not in memo:
        p = value.producer
        code = p.opcode if p else ''
        args = p.operands if p else ()
        bounds = window.interval(window.eval, value)
        if bounds is None:
            valid = False
        elif not value.typ.shape or code in ('arith.constant', 'tt.make_range'):
            valid = True
        elif code in AccessWindow.forwards or code in ('arith.extsi', 'arith.extui', 'arith.trunci', 'arith.index_cast', 'arith.addi', 'arith.subi'):
            valid = all(separable(window, v, memo) for v in args)
        elif code == 'arith.muli' and len(args) == 2:
            a, b = (window.interval(window.eval, v) for v in args)
            valid = (a is not None and a[0] == a[1] and separable(window, args[1], memo) or
                     b is not None and b[0] == b[1] and separable(window, args[0], memo))
        else:
            valid = False
        memo[value.uid] = valid
    return memo[value.uid]


def affine(value):
    if type(value) is int:
        return (), value
    if isinstance(value, Expr):
        return value.terms, value.const
    return None


def rectangle_for_launch(cal, program, instance, grid):
    if (not getattr(cal, 'vmem_strided_feed', None) or program.target != 'hip:gfx936' or
            program.wave_size != 64 or program.warps not in WAVES or len(grid) != 3 or math.prod(grid) < PROBE_CTAS):
        return None
    gx, gy, gz = grid
    pitch = gx * gz * ROW_BYTES
    if pitch not in PITCHES or gx != (1 if pitch == ROW_BYTES else 2):
        return None
    # Keep the measured feed independent of other read streams, asynchronous
    # DMA, and loop-carried warm state. A disjoint output still pays its own
    # store service in replay.
    ops = program.operations
    reads = [op for op in ops if op.opcode == 'hcug.buffer_load']
    if len(reads) != 1 or any(op.opcode.startswith(('scf.', 'cf.', 'ttg.warp_specialize')) or
        op.opcode in ('tt.load', 'tt.store', 'tt.call', 'tt.extern_elementwise', 'tt.elementwise_inline_asm') or
        any(x in op.opcode for x in ('atomic', 'async', 'load_to_local')) for op in ops):
        return None
    op, = reads
    if len(op.operands) < 2 or len(op.results) != 1 or BYPASS.search(op.text):
        return None
    base, offset = op.operands[:2]
    typ = op.results[0].typ
    if not base.argument or not base.typ.pointer or base.typ.loaded().bytes != typ.bytes:
        return None
    columns = ROW_BYTES // typ.bytes
    if tuple(typ.shape) != (ROWS, columns) or columns * typ.bytes != ROW_BYTES:
        return None
    window = AccessWindow(program, instance, grid)
    binding = window.bindings.get(base.name.lstrip('%'))
    if not binding or not binding.get('storage') or binding.get('offset', 0) != 0:
        return None
    alignment = math.gcd(64, base.alignment)
    if alignment < 16 or not separable(window, offset, {}):
        return None
    if not window.record(window.eval, op):
        return None
    volume = gy * ROWS * pitch
    if window.spans.get((binding['storage'], 'load')) != (0, volume):
        return None
    for store in (node for node in ops if node.opcode == 'hcug.buffer_store'):
        if not window.record(window.eval, store):
            return None
    if (binding['storage'], 'store') in window.spans:
        return None
    # Per-row/lane contribution is invariant by separability. Prove the CTA
    # origin for every x/z stripe with an exact affine y (not sampled grid
    # corners used as a general proof for indirect indices).
    y = Expr.symbol('program_id:1') if gy > 1 else 0
    terms = (('program_id:1', ROWS * pitch // typ.bytes),) if gy > 1 else ()
    for z in range(gz):
        for x in range(gx):
            evaluator = Evaluator(program, instance.get('sizes', {}), (x, y, z), grid)
            if affine(evaluator.evaluate(offset, (0, 0))) != (terms, (z * gx + x) * ROW_BYTES // typ.bytes):
                return None
    return Rectangle(op.uid, pitch, alignment, program.warps, columns, typ.bytes)


def matched_read(hw, shape, op, plan):
    if op.uid != shape.uid or not plan.reads or plan.writes or set(k for k in plan.demand if k.startswith('MEMORY_')) != {HBM}:
        return None
    primitive = {row['primitive'] for row in plan.lookups if row['kind'] == 'vmem_load'}
    if primitive not in ({'buffer_load_dwordx2'}, {'buffer_load_dwordx4'}):
        return None
    width = 8 if primitive == {'buffer_load_dwordx2'} else 16
    ncol, vec = ROW_BYTES // width, width // shape.element_bytes
    nrow = 64 // ncol
    expected_len = ROWS // (shape.waves * nrow)
    if packet_proof(plan) is None or len(plan.issue_packets) != expected_len:
        return None
    masks = [row['mask_evidence']['bound_context_counts'] for row in plan.geometry if 'register_group' in row and 'mask_evidence' in row]
    if len(masks) != expected_len or any(row.get('known_true') != shape.waves * 64 for row in masks):
        return None
    layout = hw.layout(op.results[0].typ)
    offset = op.operands[1]
    origin = affine(hw.eval.evaluate(offset, (0, 0)))
    if origin is None:
        return None
    terms, base = origin
    # Buffer lowering emits these packets in register order. Check both
    # ownership and byte addresses for every vector start. The existing
    # contiguous-vector proof covers the remaining elements of each packet.
    for step, packet in enumerate(plan.issue_packets):
        reg = packet['register_group']
        if packet['vector_elements'] != vec:
            return None
        for warp in range(shape.waves):
            for lane in range(64):
                row = (step * shape.waves + warp) * nrow + lane // ncol
                col = lane % ncol * vec
                if layout.apply(reg, lane, warp) != (row, col):
                    return None
                target = base + row * shape.pitch // shape.element_bytes + col
                if affine(hw.eval.evaluate(offset, (row, col))) != (terms, target):
                    return None
    samples = hw.cal.vmem_strided_feed
    phases = [p for p in PHASES if p % shape.alignment == 0]
    ns, phase = max((samples[shape.pitch, p, shape.waves, width], p) for p in phases)
    tick = hw.cal.memory_service_contract.ticks_per_ns
    if not tick or not math.isfinite(ns * tick) or ns <= 0.:
        return None
    modes = [(w,b) for w,b in product(WAVES,WIDTHS) if all(
        samples[shape.pitch,p,w,b] == samples[shape.pitch,p,shape.waves,width] for p in PHASES)]
    return dict(ticks=ns*tick, calibrated_ns_per_cta=ns, pitch_bytes=shape.pitch, possible_base_phases=phases,
                worst_measured_phase=phase, waves=shape.waves, width_bytes=width, row_bytes=ROW_BYTES,
                rows_per_cta=ROWS, rate_class_waves_widths=modes, source='independent gfx936 default-buffer strided feed',
                contract='Effective isolated feed; explicit issue, RAW tail and write service unchanged')


def _adjust(work, ratio):
    def scale(mapping):
        return ({k: value * ratio if k == HBM else value for k, value in mapping.items()}
                if mapping is not None else None)
    return replace(work, services=scale(work.services), issue=scale(work.issue),
                   device_packets=tuple(_adjust(p, ratio) for p in work.device_packets))


def apply_feed(domains):
    """Require a common matched feed in *every* nonempty launch class."""
    sites = []
    for nodes, weight in domains:
        if not all(isinstance(n, Work) for n in nodes):
            return domains, None
        reads = [n for n in nodes if n.reads and any(k.startswith('MEMORY_') for k in n.services)]
        if len(reads) != 1 or reads[0].stream_feed is None or HBM not in reads[0].services:
            return domains, None
        sites.append(reads[0])
    if not sites or any(n.stream_feed != sites[0].stream_feed for n in sites):
        return domains, None
    proof = sites[0].stream_feed
    old = [n.services[HBM] for n in sites]
    if any(value <= 0. for value in old):
        return domains, None
    updated = [([_adjust(n, proof['ticks']/amount) if n is read else n for n in nodes], weight)
               for (nodes, weight), read, amount in zip(domains, sites, old)]
    return updated, dict(proof, original_ticks_per_cta_range=[min(old),max(old)])


def replay_feed(domains, blocks, units, resident):
    """Do not mix a calibrated read with a bare max(load,compute) floor.

    The old channel-dominance shortcut is inappropriate after substituting
    a measured feed. Re-run *both* CU and backing traffic in one calendar,
    even if local work now dominates. If the full graph cannot be replayed,
    leave the complete original costs alone rather than favouring it.
    """
    updated, proof = apply_feed(domains)
    if proof is None:
        return domains, None, None
    duration, schedule = device_stream(updated, blocks, units, resident)
    if duration is None:
        return domains, None, None
    return updated, proof, (duration, schedule)
