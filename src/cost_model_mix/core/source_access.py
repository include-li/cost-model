"""Bind optional VMEM proofs to one live SSA operation after cached lowering."""
from dataclasses import replace
from math import gcd

from ..models.memory_service import attach
from ..models.ttgir.abstract_addresses import evaluate as address_value
from ..models.ttgir.geometry import Expr
from ..models.ttgir.memory_access import AccessPackets, default_cache
from ..models.ttgir.ttgir_ir import Pointer, known
from ..models.ttgir.vmem_line_burst import paired_line_fill


def wire_kind(op, primitive):
    if not default_cache(op):
        return ''
    if op.opcode == 'hcug.buffer_load' and primitive == 'buffer_load_dword':
        return 'buffer_load'
    if op.opcode == 'hcug.buffer_store' and primitive == 'buffer_store_dwordx4':
        return 'buffer_store'
    if op.opcode == 'tt.load' and primitive in ('global_load_dword', 'global_load_dwordx2', 'global_load_dwordx4'):
        return 'global_load'
    return ''


def bind_packets(hw, op, plan, kind):
    """Rebind all addresses and EXEC predicates in the current evaluator.

    The template supplies the proven vector width/ownership, but no absolute
    offsets or runtime value identities escape to another stage or CTA.
    """
    typ, (pointer, offset), mask, store, _ = hw._memory_spec(op)
    if not plan.memory_base or not typ.shape or not plan.issue_packets:
        return None
    layout = hw.layout(typ)
    from ..models.ttgir.memory_owners import owner_coordinates, owner_properties
    coordinates = owner_coordinates(layout, hw.p.warps) if hw.p.wave_size == 64 else None
    owners = owner_properties(layout, hw.p.warps, typ.shape) if coordinates is not None else None
    frame = getattr(hw, 'memory_frame', None)
    if frame is None or frame['operation'] is not op or frame['evaluator'] is not hw.eval:
        frame = {}
    exact_addresses = frame.get('direct_addresses', {})
    packet_masks = frame.get('packet_masks', {})
    offsets = {}
    predicates = {}
    base = plan.memory_base
    backing = hw.instance.get('provenance', {}).get('compiler_buffer_bindings', {}).get(base.lstrip('%'), {})
    delta = backing.get('offset', 0) * typ.bytes
    alignment = gcd(64, getattr(hw.arguments.get(base), 'alignment', 1), delta)
    packets = []
    for packet in plan.issue_packets:
        reg = packet['register_group']
        addresses = []
        for wave in range(hw.p.warps):
            for lane in range(hw.p.wave_size):
                if owners is None:
                    coord = layout.apply(reg, lane, wave)
                    if any(i >= n for i, n in zip(coord, typ.shape)) or (store and not layout.canonical_owner(reg, lane, wave)):
                        continue
                else:
                    slot = wave * 64 + lane
                    if not owners[0][reg][slot] or (store and not owners[1][reg][slot]):
                        continue
                    coord = coordinates[reg][slot]
                if coord not in predicates:
                    value = (packet_masks[coord] if coord in packet_masks else
                             hw.eval.evaluate(mask, coord) if mask is not None else True)
                    literal = known(value)
                    predicates[coord] = (literal != 0, True if literal == 1 else value
                                         if isinstance(value, Expr) and value.terms else None)
                active, predicate = predicates[coord]
                if not active:
                    continue
                if coord not in offsets:
                    direct = coord in exact_addresses
                    pointer_value = exact_addresses[coord] if direct else address_value(hw.eval, pointer, coord)
                    if (not isinstance(pointer_value, Pointer) or pointer_value.base != base or
                            pointer_value.address_space != 1):
                        return None
                    address = pointer_value.offset
                    if offset is not None and not direct:
                        address = address.plus(address_value(hw.eval, offset, coord))
                    address = address.times(typ.bytes)
                    if type(address.const) is not int or any(type(v) is not int for _, v in address.terms):
                        return None
                    offsets[coord] = address.terms, address.const + delta
                addresses.append((wave, *offsets[coord], predicate))
        if not addresses:
            return None
        packets.append((packet['width'], tuple(addresses)))
    return AccessPackets(kind, alignment, tuple(packets))


def bound_packets(hw, op, plan, *, local_return, paired_reads, prime_stores, storage):
    primitives = {row['primitive'] for row in plan.lookups if row['kind'] in ('vmem_load', 'vmem_store')}
    if len(primitives) != 1:
        return None, None
    primitive, = primitives
    kind = wire_kind(op, primitive)
    paired = (paired_reads and kind == 'global_load' and primitive == 'global_load_dwordx4'
              and len(plan.issue_packets) == 4 and
              hw.layout(op.results[0].typ).extent('register') == 4 * plan.issue_packets[0]['vector_elements'])
    # paired_line_fill proves equality of the *actual predicate expressions*
    # within each pair. A symbolic-but-identical predicate is not a mask miss.
    needed = (paired or kind == 'buffer_load' and local_return or prime_stores is not None
              and (kind == 'buffer_store' or kind == 'global_load' and storage in prime_stores))
    witness = bind_packets(hw, op, plan, kind) if needed else None
    if witness is not None and kind == 'buffer_store' and prime_stores is not None:
        prime_stores.add(storage)
    return witness, primitive if paired else None


def price_paired_lines(hw, plan, primitive):
    """Route first fills and duplicate requests without re-pricing VMEM RAW."""
    witness = plan.access_packets
    if witness is None or witness.alignment < 16:
        return plan
    if any(c.port != 'MEMORY_HBM' or c.conditional for c in plan.backing_charges):
        return plan
    request = sum(c.bytes for c in plan.backing_charges)
    first = paired_line_fill(witness.packets, witness.alignment)
    if first is None or not 0 < first < request:
        return plan
    # Replace rather than accumulate the old HBM charge. Keep the actual
    # instruction, issue scopes, dependencies and completion unchanged.
    plan = replace(plan, backing_charges=(),
                   demand={k: v for k, v in plan.demand.items() if not k.startswith('MEMORY_')},
                   conditional_demand=dict(plan.conditional_demand),
                   eliminable_demand={k: v for k, v in plan.eliminable_demand.items() if not k.startswith('MEMORY_')},
                   geometry=[row for row in plan.geometry if 'memory_service_contract' not in row])
    repeated = int(request - first)
    attach(plan, hw.cal, first, 'load', 'HBM', hw.active_cus, primitive)
    attach(plan, hw.cal, repeated, 'load', 'L2', hw.active_cus, primitive)
    plan.geometry.append({'read_line_burst': {'line_bytes': 64, 'issued_packets': 4, 'waves': 1,
        'packet_request_bytes': int(request), 'first_fill_bytes': first, 'repeated_request_bytes': repeated,
        'worst_phase_alignment_bytes': witness.alignment,
        'contract': 'measured paired-line burst; no shorter VMEM RAW'}})
    return plan
