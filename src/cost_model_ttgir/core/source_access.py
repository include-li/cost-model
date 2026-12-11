"""Bind optional VMEM proofs to one live SSA operation after cached lowering."""
from dataclasses import replace
from math import gcd

from ..models.memory_service import attach
from ..models.ttgir.abstract_addresses import evaluate as address_value
from ..models.ttgir.geometry import Expr
from ..models.ttgir.memory_access import AccessPackets, default_cache
from ..models.ttgir.ttgir_ir import Pointer, known
from ..models.ttgir.vmem_line_burst import paired_line_fill
from .memory import storage_byte_offset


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
    affine = frame.get('affine_memory')
    offsets = {}
    predicates = {}
    base = plan.memory_base
    delta = storage_byte_offset(hw.instance, base, typ.bytes)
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
                    value = (affine.masks[affine.mask_slot(coord)] if affine is not None else
                             packet_masks[coord] if coord in packet_masks else
                             hw.eval.evaluate(mask, coord) if mask is not None else True)
                    literal = known(value)
                    predicates[coord] = (literal != 0, True if literal == 1 else value
                                         if isinstance(value, Expr) and value.terms else None)
                active, predicate = predicates[coord]
                if not active:
                    continue
                if coord not in offsets:
                    direct = affine is not None or coord in exact_addresses
                    pointer_value = (affine.pointer_at(coord) if affine is not None else
                                     exact_addresses[coord] if direct else address_value(hw.eval, pointer, coord))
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


def _replace_backing(hw, plan, charges, primitive):
    """Replace transport, not the packet issue, return, or alias clocks."""
    plan = replace(plan, backing_charges=(), packet_quota=None,
                   demand={k: v for k, v in plan.demand.items() if not k.startswith('MEMORY_')},
                   conditional_demand=dict(plan.conditional_demand),
                   eliminable_demand={k: v for k, v in plan.eliminable_demand.items() if not k.startswith('MEMORY_')},
                   geometry=[row for row in plan.geometry if 'memory_service_contract' not in row])
    for level, count in charges:
        if count:
            attach(plan, hw.cal, count, 'load', level, hw.active_cus, primitive)
    return plan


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
    repeated = int(request - first)
    plan = _replace_backing(hw, plan, (('HBM', first), ('L2', repeated)), primitive)
    plan.geometry.append({'read_line_burst': {'line_bytes': 64, 'issued_packets': 4, 'waves': 1,
        'packet_request_bytes': int(request), 'first_fill_bytes': first, 'repeated_request_bytes': repeated,
        'worst_phase_alignment_bytes': witness.alignment,
        'contract': 'measured paired-line burst; no shorter VMEM RAW'}})
    return plan


def _line_union(spans, alignment):
    """Bound the line union at every base phase, separately per affine family."""
    from collections import defaultdict
    by_terms = defaultdict(list)
    for terms, lo, hi in spans:
        if type(lo) is not int or type(hi) is not int or hi <= lo or any(type(n) is not int for _, n in terms):
            return None
        by_terms[tuple(terms)].append((lo, hi))
    count = 0
    for terms, bounds in by_terms.items():
        step = gcd(64, alignment, *(n for _, n in terms))
        bounds.sort()
        maximum = 0
        for residue in range(0, 64, step):
            end, size = None, 0
            for lo, hi in bounds:
                first, last = (lo + residue) // 64, (hi - 1 + residue) // 64
                size += max(0, last + 1 - (first if end is None else max(first, end)))
                end = last + 1 if end is None else max(end, last + 1)
            maximum = max(maximum, size)
        count += maximum
    return 64 * count



def mixed_register_cohort(plan, packet_bytes, first, alignment, delta):
    """Assign HBM first touches and L2 repeats of a bounded register cohort.

    Work on one affine translation at a time. Choose a *common* maximum
    footprint phase for the byte bill, while retaining potential shared
    lines of every supported ABI phase for dependency safety.
    """
    packets = plan.issue_packets
    if len(packets) < 2 or alignment < 8:
        return None
    rows = {row['register_group']:row for row in plan.geometry if 'register_group' in row and 'waves' in row}
    supports, upper, terms = [], [], None
    for packet in packets:
        reg = packet['register_group']
        row = rows.get(reg, {})
        conditional = packet.get('conditional_line_spans')
        if (row.get('unknown_control') and not conditional or not row.get('address_ranges_complete')
                or not row.get('address_ranges') or not packet_bytes.get(reg) or packet.get('retained_oob')):
            return None
        support = []
        spans = conditional or ((tuple(tuple(i) for i in span['terms']), span['lower'], span['upper'], None)
                                for span in row['address_ranges'])
        for translation, lo, hi, bit in spans:
            if terms is not None and translation != terms:
                return None
            terms = translation
            support.append((lo + delta, hi + delta, bit))
        supports.append(support)
        upper.append(packet_bytes[reg])
    # The ABI alignment is only the base's phase set. An affine launch
    # translation can reach more phases (e.g. 64B base + PID*16B).
    step = gcd(64, alignment, *(scale for _, scale in terms))
    # Bound line visits, not the number of registers: row-strided dword
    # packets can touch the same few lines despite a long register burst.
    # Count an upper bound per span before walking or building line maps.
    visits = (64 // step) * sum((hi - lo + 126) // 64 for group in supports for lo, hi, _ in group)
    if visits > 16384:
        return None
    maximum, owned = 0, None
    dependencies = [set() for group in supports]
    needs_fill = set()
    for phase in range(0, 64, step):
        map_ = {}
        assigned = [0] * len(supports)
        for group, regions in enumerate(supports):
            for lo, hi, bit in regions:
                for line in range((lo + phase)//64, (hi - 1 + phase)//64 + 1):
                    owner = map_.get(line)
                    if owner is None:
                        map_[line] = group, bit
                        assigned[group] += 64
                        needs_fill.add(group)
                    elif owner[1] != bit:
                        # A masked earlier packet cannot supply a later
                        # request controlled by another runtime bit.
                        return None
                    elif owner[0] != group:
                        dependencies[group].add(owner[0])
        total = 64 * len(map_)
        if total > maximum:
            maximum, owned = total, assigned
    if maximum != first or owned is None:
        return None
    repeated = [n - billed for n, billed in zip(upper, owned)]
    if any(n < 0 or n and not d for n,d in zip(repeated, dependencies)):
        return None
    return tuple((cold, hot, tuple(sorted(deps)), i not in needs_fill)
                 for i, (cold, hot, deps) in enumerate(zip(owned, repeated, dependencies)))

def price_buffer_cohort(hw, op, plan, region, width):
    """Default raw VMEM: separate wave requests from lower-cache fills.

    Only the source calendar's one-CTA-per-CU scenario is eligible. A
    register-packet group uses the same shared cache and its feasible affine
    lines must fit the independent L1 plateau. Full launch windows prove
    bounded, immutable backing at L2. We keep every address setup, VMEM
    instruction and the cold RAW tail, even when line transfers are shared.
    This is a capacity-bounded cache-cohort model, not a measured hit rate;
    an unresolved mask is budgeted as all feasible lanes, never assumed true.
    """
    local_capacity = hw.buffer_cohort_capacity
    if (not local_capacity or op.opcode != 'hcug.buffer_load'
            or not default_cache(op) or not region.complete or not region.spans
            or any(c.port != 'MEMORY_HBM' or c.conditional for c in plan.backing_charges)):
        return plan
    requests = {row['primitive'] for row in plan.lookups if row['kind'] == 'vmem_load'}
    if len(requests) != 1 or plan.oob_buffer_report:
        return plan
    primitive, = requests
    narrow = primitive in ('buffer_load_ubyte', 'buffer_load_sbyte', 'buffer_load_ushort', 'buffer_load_sshort')
    # ABI views can shift the aligned formal pointer relative to the storage
    # in the complete Region. Model both bounds in their respective frames.
    base = plan.memory_base
    bound = hw.instance['provenance']['compiler_buffer_bindings'].get(base.lstrip('%'), {})
    if not bound.get('storage'):
        return plan
    argument = hw.arguments[base]
    formal_alignment = argument.alignment
    delta = storage_byte_offset(hw.instance, base, width)
    request = sum(c.bytes for c in plan.backing_charges)
    if request <= 0:
        return plan
    packet_bytes = {}
    for row in plan.geometry:
        if 'waves' not in row or not any(w['active_lanes'] for w in row['waves']):
            continue
        if narrow and (not row.get('address_ranges_complete') or
                       row.get('unknown_control') and 'runtime_mask_bound' not in row):
            return plan
        spans = ((tuple(tuple(part) for part in s['terms']), s['lower'], s['upper']) for s in row['address_ranges'])
        footprint = _line_union(spans, formal_alignment)
        if not footprint or footprint > local_capacity:
            return plan
        packet_bytes[row['register_group']] = footprint
    intake = sum(packet_bytes.values())
    if not 0 < intake <= request:
        return plan
    correlated = narrow and all(packet.get('conditional_line_spans') for packet in plan.issue_packets)
    if narrow and not correlated:
        if intake == request or any(packet.get('retained_oob') for packet in plan.issue_packets):
            return plan
        # Each narrow register packet pays its own worst-phase line union.
        # Different packets may have independent runtime masks and can
        # need the same line, so leave their cold traffic separate.
        first, mixed = intake, None
    else:
        alignment = gcd(formal_alignment, delta)
        first = _line_union(region.spans, alignment)
        if not first or first > intake:
            return plan
        mixed = mixed_register_cohort(plan, packet_bytes, first, alignment, delta) if first < intake else None
        if correlated and mixed is None:
            first = intake
    # If there is no inter-wave duplication to remove, only pay fewer
    # cold bytes after proving which register packets provide the earlier
    # fills. A fitting but unordered union is not by itself a reuse proof.
    if intake == request and mixed is None:
        return plan
    old = plan
    plan = _replace_backing(hw, plan, (('HBM', first), ('L2', intake - first)), primitive)
    plan.mixed_cohort_quota = mixed
    if first == intake and (narrow or old.packet_quota is not None):
        from ..models.ttgir.memory_access import PacketQuota
        quotas = tuple(packet_bytes.get(row['register_group'], 0) for row in plan.issue_packets)
        plan.packet_quota = PacketQuota.certify(first, quotas, plan.issue_packets, plan.geometry,
                                                feasible_masks=narrow)
    if narrow and plan.packet_quota is not None and any(p.get('feasible_wave_lines') for p in plan.issue_packets):
        # Feasible spans have meaning only in the same joint line-union
        # scenario. Retain explicit identities only for known enabled lanes.
        plan.issue_packets = [
            dict(packet, wave_line_spans=packet['feasible_wave_lines']) if packet.get('feasible_wave_lines') else packet
            for packet in plan.issue_packets
        ]
    plan.geometry.append({'buffer_cohort_fill': {'wave_request_bytes': int(request), 'first_fill_bytes': first,
        'cohort_intake_bytes': intake, 'max_cohort_bytes': max(packet_bytes.values()), 'L1_capacity_bytes': local_capacity,
        'contract': ('one CTA per CU, equivalent runtime predicates on shared lines' if correlated and mixed
                     else 'one CTA per CU, intra-packet wave line union, preserved cold RAW' if narrow
                     else 'one CTA per CU, all-feasible affine packet union, preserved cold RAW'),
        'register_fill_order_proved': mixed is not None}})
    return plan
