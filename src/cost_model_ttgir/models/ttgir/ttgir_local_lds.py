"""Reconstruct HCU register-to-LDS copy packets from the shared address map.

A vector in a tensor is not necessarily a vector in LDS. LowerLocalLdSt
composes the register layout with the *inverse shared layout* and divides
out a contiguous low-offset tile after permuting register columns.
"""
from dataclasses import dataclass
from functools import lru_cache
import math

from .geometry import Expr
from .safety import InputError
from .ttgir_ir import MemDesc
from .ttgir_lds_requests import BankBurst, append_packet, issue_bursts, packet_profiles
from .ttgir_shared_liveness import shared_analysis
from .ttgir_lds_dual import qualified_stores


def ds_opcode(store, width):
    if width in (4, 8, 16):
        suffix = f'b{width * 8}'
    else:
        suffix = f'{"b" if store else "u"}{width * 8}'
    return f'ds_{"write" if store else "read"}_{suffix}'


@dataclass(frozen=True)
class SharedMap:
    order: tuple
    strides: tuple
    vec: int
    per_phase: int
    max_phase: int

    def offset(self, coord):
        offset = sum(c * s for c, s in zip(coord, self.strides))
        if self.max_phase == 1:
            return offset
        col, row = self.order[:2]
        phase = coord[row] // self.per_phase % self.max_phase
        base = coord[col]
        swizzled = ((base // self.vec) ^ phase) * self.vec + base % self.vec
        return offset + (swizzled - base) * self.strides[col]


def address_map(registry, shape, encoding):
    if 'swizzled_shared' not in registry.raw(encoding):
        raise InputError('No pinned register-to-LDS address map for ' + registry.raw(encoding)[:100])
    f = registry.fields(encoding)
    order = list(f.get('order', reversed(range(len(shape)))))
    order.extend(i for i in reversed(range(len(shape))) if i not in order)
    if sorted(order) != list(range(len(shape))):
        raise InputError('Invalid shared layout order')
    strides = [0] * len(shape)
    size = 1
    for dim in order:
        strides[dim] = size
        size *= shape[dim]
    return SharedMap(tuple(order), tuple(strides), int(f.get('vec', 1)),
                     int(f.get('perPhase', 1)), int(f.get('maxPhase', 1)) if len(shape) >= 2 else 1)


@dataclass(frozen=True)
class PacketLayout:
    width: int
    registers: tuple
    invariant_bank_shape: bool
    vector_mask: int = 0


@lru_cache(maxsize=1024)
def packet_layout(ll, mapping, shape, element_bytes, alignment):
    is_binary = all(n > 0 and not n & (n - 1) for n in shape) and all(
        n > 0 and not n & (n - 1) for n in (mapping.vec, mapping.per_phase, mapping.max_phase))
    columns = tuple(mapping.offset(v) for v in ll.bases[0])
    # ActionRemoveBroadcastedRegs removes zero columns, not every lane/warp
    # zero coordinate. All remaining non-vector register bits emit a packet.
    register_bits = [i for i, v in enumerate(ll.bases[0]) if any(v)]
    vector_bits = []
    if is_binary:
        external = tuple(mapping.offset(v) for axis in ll.bases[1:] for v in axis)
        while (element_bytes << (len(vector_bits) + 1)) <= min(16, alignment):
            b = 1 << len(vector_bits)
            exact = [i for i in register_bits if columns[i] == b]
            if len(exact) != 1:
                break
            tile_bits = set(vector_bits + exact)
            if any(v & (2 * b - 1) for v in external) or any(
                    v & (2 * b - 1) for i, v in enumerate(columns) if i not in tile_bits):
                break
            vector_bits += exact
    regs = [0]
    for bit in register_bits:
        if bit not in vector_bits:
            regs.extend(r | (1 << bit) for r in tuple(regs))
    # With power-of-two strides/swizzles, register/warp components XOR
    # translate the lane map. For aligned packets this permutes bank/word
    # names without changing the conflict degree or a read broadcast.
    invariant = (is_binary and shape == ll.shape and alignment % 4 == 0 and
                 all(all(0 <= x < n for x, n in zip(v, shape)) for axis in ll.bases for v in axis))
    return PacketLayout(element_bytes << len(vector_bits), tuple(regs), invariant, sum(1 << b for b in vector_bits))



@dataclass(frozen=True)
class ReadPacketStream:
    registers: tuple
    vector_mask: int
    burst: BankBurst


def _additive_order(columns, outside, vector_mask):
    used = 0
    for address in outside:
        used |= address
    front, back = [], []
    for bit, address in enumerate(columns):
        if address and not vector_mask & (1 << bit):
            (front if not address & used or address in outside else back).append(bit)
    registers = [0]
    for bit in front + back:
        registers.extend(reg | (1 << bit) for reg in tuple(registers))
    return tuple(registers)


def stream_order(layout, mapping, packets):
    """Project LowerLocalLdSt's vector and additive-stride column actions.

    Called only for full tiles with no affine offset touching their low bits.
    Zero register columns are already removed; the vector columns form the
    inner identity tile. Remaining additive columns precede the XOR suffix.
    """
    outside = tuple(mapping.offset(b) for axis in layout.bases[1:] for b in axis)
    columns = tuple(mapping.offset(b) for b in layout.bases[0])
    return _additive_order(columns, outside, packets.vector_mask)


def conversion_read_stream(layout, exchange, element_bytes, bursts):
    """Match one full-tile final LDS load burst of a wave-local conversion."""
    if (exchange.repetition_count != 1 or len(bursts) != 1 or layout.free_bits('register') or
            any(n <= 0 or n & (n - 1) for n in layout.shape)):
        return None
    burst, count = bursts[0]
    if burst.owners != (0,) or burst.width < element_bytes or count <= 1:
        return None
    columns = tuple(exchange.address(layout, coord)[0] for coord in layout.bases[0])
    outside = tuple(exchange.address(layout, coord)[0] for dim in layout.bases[1:] for coord in dim)
    if not all(columns) or any(address % burst.width for address in outside):
        return None
    vector_bits = {col: i for i, col in enumerate(columns) if 0 < col < burst.width}
    if (set(vector_bits) != {1 << b for b in range(element_bytes.bit_length()-1, burst.width.bit_length()-1)} or
            any(address % burst.width for address in columns if address not in vector_bits) or
            len(vector_bits) != sum(address < burst.width for address in columns)):
        return None
    vector_mask = sum(1 << i for i in vector_bits.values())
    registers = _additive_order(columns, outside, vector_mask)
    if len(registers) != count or count * (1 << vector_mask.bit_count()) != layout.extent('register'):
        return None
    return ReadPacketStream(registers, vector_mask, burst)


def local_transfer(hw, op):
    from .ttgir_hardware import Plan
    store = op.opcode in ('ttg.local_alloc', 'ttg.local_store')
    if op.opcode == 'ttg.local_alloc' and not op.operands:
        return Plan()
    value = op.operands[0] if store else op.results[0]
    descriptor = (op.results[0] if op.opcode == 'ttg.local_alloc' else
                  op.operands[1] if store else op.operands[0])
    desc = hw.eval.evaluate(descriptor)
    dtype = descriptor.typ
    typ = value.typ
    kind = 'lds_store' if store else 'lds_load'
    if dtype.shape != typ.shape or typ.bytes not in (1, 2, 4, 8, 16):
        return Plan(unknown={'unsupported_local_transfer_shape_or_width': 1.})
    try:
        mapping = address_map(hw.p.layouts, dtype.shape, dtype.layout)
    except InputError as exc:
        return Plan(unknown={'unmodeled_local_transfer_address_map': 1.}, reason=str(exc))
    # A memdesc base is suitably aligned for ordinary whole shared tiles.
    # A subview must also prove alignment of its dynamic offset. An opaque
    # view preserves the tile shape, not its byte/vector alignment.
    fact = shared_analysis(hw.p).descriptors.get(descriptor.uid)
    if isinstance(desc, MemDesc):
        offset = desc.offset
        base_align = fact.alignment if fact is not None else 1
        alignment = math.gcd(base_align, offset.const, *(coef for _, coef in offset.terms))
        base = desc.base
    else:
        # Loop-carried or joined stages can have a data-dependent selector
        # while their low address bits and single allocation are invariant.
        # The affine atom never fixes a particular stage or proves disjoint
        # offsets against another access through the same allocation.
        alignment = fact.alignment if fact is not None else 1
        offset = Expr.symbol('shared-view:' + str(descriptor.uid)).times(alignment)
        base = fact.base if fact is not None else 'shared:?'
    ll = hw.layout(typ)
    packets = packet_layout(ll, mapping, dtype.shape, typ.bytes, alignment)
    opcode = ds_opcode(store, packets.width)
    bursts = []
    geometry = []
    paired = Plan()

    def lane_rows(register, wave):
        rows = []
        for lane in range(hw.p.wave_size):
            coord = ll.apply(register, lane, wave)
            rows.append(dict(active=all(0 <= c < d for c, d in zip(coord, dtype.shape)),
                             unknown=False, constant=mapping.offset(coord) * typ.bytes + offset.const,
                             bank_terms=offset.terms, symbol_group=''))
        return rows

    if packets.invariant_bank_shape:
        first = {'lds_lane_offsets': lane_rows(0, 0), 'width': packets.width}
        proof = hw.cal.phase_conflict(opcode, first)
        profile = proof.get('phase_degrees_per_wave', ((),))[0]
        burst = BankBurst(opcode, packets.width, proof['factor'], tuple(range(hw.p.warps)), profile)
        num_packets = len(packets.registers)
        if store and packets.width==8 and alignment>=16 and profile and set(profile)=={1}:
            paired,num_packets = qualified_stores(hw,ll,mapping,packets.registers,typ.bytes)
        append_packet(bursts, burst, num_packets)
        geometry.append({'lds_phase': proof, 'wave_and_register_xor_invariant': True})
    else:
        for register in packets.registers:
            sample = {'lds_lane_offsets': [r for w in range(hw.p.warps) for r in lane_rows(register, w)],
                      'width': packets.width}
            groups, proof = packet_profiles(hw, opcode, packets.width, sample)
            for group in groups:
                append_packet(bursts, group)
            geometry.append({'lds_phase': proof, 'register': register})
    uniform_read = (getattr(hw, 'source_operand_frontiers', False) and not store
                    and packets.invariant_bank_shape and dtype.allocation_shape[-len(dtype.shape):] == dtype.shape
                    and len(bursts) == 1 and bursts[0][0].owners == tuple(range(hw.p.warps))
                    and bursts[0][1] == len(packets.registers))
    out = issue_bursts(hw, kind, bursts, measure_short_read=uniform_read)
    out.add(paired,serial=False)
    out.geometry.extend(geometry)
    out.geometry.append({'shared_access': {'shape': list(typ.shape), 'width': packets.width,
                                          'vector_elements': packets.width // typ.bytes,
                                          'register_packets': len(packets.registers),
                                          'alignment_bytes': alignment,
                                          'allocation': base,
                                          'address_map': 'composed shared offset GF(2) tile'},
                         'width': packets.width, 'kind': kind})
    out.local_load_wave_read = uniform_read
    if (uniform_read and bursts[0][1] > 1 and typ.element in ('bf16', 'f16')
            and 'dot_op<' in hw.p.layouts.raw(typ.layout)):
        # SharedMemoryObject::getMaskSpanOffsets returns zero when only the
        # leading stage dimension can differ. This proof concerns lowering
        # of a tile, not the absolute LDS address or resolution of aliasing.
        out.lds_packet_stream = ReadPacketStream(stream_order(ll, mapping, packets), packets.vector_mask, bursts[0][0])
    out.memory_base = base
    out.reads = not store
    out.writes = store
    if isinstance(desc, MemDesc):
        out.geometry.append({'lds_region_span': (offset.terms, offset.const,
                                                 offset.const + math.prod(desc.shape) * typ.bytes)})
    return out
