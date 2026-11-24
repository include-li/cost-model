"""Register packet readiness through proved register-only TTGIR views."""

from dataclasses import dataclass, replace
from functools import lru_cache
import math

from .algebra import Flow, Loop, Work, proved_expansion
from .source_frontiers import register_packet_frontier


_REGISTER_BUDGET = 64
_VIEWS = frozenset(('tt.reshape', 'tt.split'))


@lru_cache(maxsize=512)
def reshape_slots(source, dest):
    """Physical tuple positions of a cheap, finalized HCU reshape.

    ReshapeOpConversion rejects isExpensiveView, then unpacks and repacks
    exactly the same LLVM values in order. Its test is identical free-variable
    masks and equal per-thread extent, not numerical coordinate identity.
    In particular, allow_reorder can change logical lane labels without
    moving a physical value. This proof is *not* an address/layout equality.
    """
    if (not source.shape or not dest.shape or math.prod(source.shape) != math.prod(dest.shape)
            or source.extent('block') != 1 or dest.extent('block') != 1
            or source.extent('register') != dest.extent('register')
            or source.extent('register') > _REGISTER_BUDGET
            or any(source.extent(axis) != dest.extent(axis) or source.free_bits(axis) != dest.free_bits(axis)
                   for axis in ('register', 'lane', 'warp', 'block'))):
        return None
    return tuple(range(source.extent('register')))


def _row_bits(shape, coord):
    pos = 0
    for dim, value in zip(shape, coord):
        pos = pos * dim + value
    return pos


@lru_cache(maxsize=512)
def view_registers(source, dest, part):
    """Return destination-register -> source-register, for all lanes/waves.

    All dimensions are powers of two. Row-major reshape and last-axis split
    are then bit-linear (plus the split's constant low bit). Checking each
    lane/wave basis plus the origin for each register proves the entire map.
    """
    if (not source.shape or not dest.shape or any(n & (n - 1) for n in (*source.shape, *dest.shape))
            or source.extent('block') != 1 or dest.extent('block') != 1
            or max(source.extent('register'), dest.extent('register')) > _REGISTER_BUDGET):
        return None
    if any(not 0 <= value < dim for layout in (source, dest) for axis in layout.bases
           for basis in axis for value, dim in zip(basis, layout.shape)):
        return None
    if part is None:
        if math.prod(source.shape) != math.prod(dest.shape):
            return None
    elif part not in (0, 1) or source.shape != dest.shape + (2,):
        return None

    scale, low = (1, 0) if part is None else (2, part)
    for a in ('lane', 'warp'):
        for bit in range(max(source.extent(a), dest.extent(a)).bit_length() - 1):
            ids = {'lane': 0, 'warp': 0}
            ids[a] = 1 << bit
            if _row_bits(source.shape, source.apply(**ids)) != scale * _row_bits(dest.shape, dest.apply(**ids)):
                return None

    origins = {_row_bits(source.shape, source.apply(register=r)): r for r in range(source.extent('register'))}
    if len(origins) != source.extent('register'):
        return None
    registers = tuple(origins.get(scale * _row_bits(dest.shape, dest.apply(register=r)) + low)
                      for r in range(dest.extent('register')))
    # Match ViewOpToLLVM: reshape preserves the unpacked register order;
    # split selects alternate contiguous groups at the last-dimension bit.
    if part is None:
        expected = tuple(range(dest.extent('register')))
    else:
        bit = next((b for b, basis in enumerate(source.bases[0]) if basis[-1] == 1), None)
        if bit is None:
            return None
        group = 1 << bit
        expected = tuple(2 * (r // group) * group + r % group + part * group
                         for r in range(dest.extent('register')))
    return registers if registers == expected else None


@dataclass(frozen=True)
class ViewRead:
    registers: tuple
    clocks: frozenset
    reader: int
    replacement: Work | None


def expose_register_views(hw, nodes, evidence, normalized):
    """Keep the whole reader and LDS publication; shorten only proved views."""
    operations = {op.uid: op for op in hw.p.operations if op.opcode in _VIEWS}
    if not operations:
        return nodes
    viewed = {value.uid for op in operations.values() for value in op.operands}

    def one_scope(body):
        reads = {}
        out = []
        for work in body:
            index = len(out)
            out.append(work)
            if isinstance(work, Loop):
                out[index] = replace(work, body=one_scope(work.body))
                reads.clear()
                continue
            if isinstance(work, Flow):
                out[index] = replace(work, blocks=tuple((name, one_scope(block), parents)
                                                         for name, block, parents in work.blocks))
                reads.clear()
                continue
            if work.gate or work.barrier or work.in_order or work.waits:
                reads.clear()
                continue
            op = operations.get(work.source_operation)
            if (op is not None and work.device_expansion is None and not work.latency
                    and not work.services and not work.memory and len(work.inputs) == 1
                    and work.outputs == tuple(v.uid for v in op.results)):
                got = reads.get(work.inputs[0])
                if got is None:
                    continue
                projections = []
                for i, dst in enumerate(op.results):
                    src, dest = hw.layout(op.operands[0].typ), hw.layout(dst.typ)
                    regs = view_registers(src, dest, None if op.opcode == 'tt.reshape' else i)
                    if (regs is None and op.opcode == 'tt.reshape' and getattr(hw.p, 'target', '') == 'hip:gfx936'
                            and op.operands[0].typ.element == dst.typ.element == 'f32'):
                        regs = reshape_slots(src, dest)
                    if regs is None:
                        break
                    projections.append(tuple(got.registers[r] for r in regs))
                if len(projections) != len(op.results):
                    continue
                parts = []
                frontiers = set()
                for dst, projection in zip(op.results, projections):
                    reads[dst.uid] = replace(got, registers=projection)
                    needed = tuple(dict.fromkeys(projection))
                    if set(needed) < got.clocks:
                        frontiers.update(needed)
                    else:
                        needed = work.inputs
                    parts.append(Work(0., inputs=needed, outputs=(dst.uid,), source=work.source))
                if frontiers:
                    proof = proved_expansion(work, parts, 'register_view', frontier_inputs=frontiers)
                    if proof is not None:
                        out[index] = replace(work, device_expansion=proof)
                        if got.replacement is not None:
                            out[got.reader] = got.replacement
                        evidence.append({'view_line': work.source, 'reader_line': out[got.reader].source,
                                         'used_frontiers': len(frontiers), 'reader_packets': len(got.clocks)})
                continue
            if (not work.source_lowering or work.writes or len(work.outputs) != 1
                    or work.outputs[0] not in viewed):
                continue
            producer, _ = work.source_lowering
            if producer.opcode not in ('hcug.buffer_load', 'tt.load', 'ttg.local_load', 'ttg.convert_layout'):
                continue
            cap = hw.layout(producer.results[0].typ).extent('register')
            if cap < 2 or cap > _REGISTER_BUDGET:
                continue
            frontier = register_packet_frontier(hw, work, normalized)
            if frontier is None:
                continue
            modified, groups = frontier
            if modified is not None:
                proof = proved_expansion(work, (modified,), 'lds_prefix')
                if proof is None:
                    continue
                modified = replace(work, device_expansion=proof)
            clocks = {reg: token for indices, token in groups for reg in indices}
            if sum(len(indices) for indices, _ in groups) != cap or clocks.keys() != set(range(cap)):
                continue
            all_clocks = frozenset(clocks.values())
            if len(all_clocks) > 1:
                reads[work.outputs[0]] = ViewRead(tuple(clocks[i] for i in range(cap)), all_clocks, index, modified)
        return out

    return one_scope(nodes)
