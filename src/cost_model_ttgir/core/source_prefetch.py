"""Retiming of pure layout conversions to a loop's consuming SSA frontier.

Both entry and latch stay in their original basic block. Move the complete
layout exchange, not an individual LDS store, read, or publication barrier.
"""
from types import SimpleNamespace

from ..models.ttgir.ttgir_shared_liveness import shared_analysis


OPAQUE = frozenset(('tt.call', 'ttg.warp_specialize', 'tt.extern_elementwise',
                    'tt.elementwise_inline_asm'))
LIFETIME = frozenset(('ttg.local_alloc', 'ttg.local_dealloc'))


def motion_boundary(op):
    code = op.opcode
    return (bool(op.regions) or code.startswith(('scf.', 'cf.')) or code in OPAQUE
            or any(effect in code for effect in ('barrier', 'async', 'wait')))


def preserves_scratch_lifetime(hw, conversion, target, crossed):
    """An allocation is not a fence, but it must not add scratch interference.

    A register-to-register convert neither aliases a descriptor nor moves
    the allocation or its users. A newly live allocation at the destination
    could change the scratch/occupancy contract: require a subset of the
    original interfering allocations, proved by alias-extended last use.
    """
    lifetimes = [op for op in crossed if op.opcode in LIFETIME]
    if not lifetimes:
        return True
    if getattr(hw, 'p', None) is None or any(v.typ.storage != 'register' or v.typ.pointer
                                            for v in (*conversion.operands, *conversion.results)):
        return False
    facts = shared_analysis(hw.p)
    for op in lifetimes:
        values = op.results if op.opcode == 'ttg.local_alloc' else op.operands
        if not values:
            return False
        for value in values:
            desc = facts.descriptors.get(value.uid)
            if desc is None or not desc.origins or None in desc.origins:
                return False
    start, end = facts.live_at(conversion.uid), facts.live_at(target.uid)
    return start is not None and end is not None and end <= start


def global_load(op):
    if op.opcode == 'hcug.buffer_load':
        return True  # dialect contract: scalar global base and vector offsets
    if op.opcode == 'tt.load' and op.operands:
        return op.operands[0].typ.address_space == 1
    return False


def movable_conversion(hw, value):
    conversion = value.producer if value is not None else None
    if (conversion is None or conversion.opcode != 'ttg.convert_layout' or hw.uses[value.uid] != 1
            or len(conversion.results) != 1 or len(conversion.operands) != 1):
        return None
    loaded, = conversion.operands
    load = loaded.producer
    if (load is None or not global_load(load) or loaded.typ.shape != value.typ.shape or loaded.typ.bits != value.typ.bits
            or hw.layout(loaded.typ).unique_extent('register') > hw.layout(value.typ).unique_extent('register')):
        return None
    return conversion, load


def _sink_conversions(hw, operations, targets, *, expose_prefetch):
    """Same use, scope, pressure, and fence proof for every sink destination."""
    positions = {op.uid: i for i, op in enumerate(operations)}
    late = {}
    moved = set()
    for target, values in targets:
        end = positions[target.uid]
        transfers = []
        for value in values:
            pair = movable_conversion(hw, value)
            if pair is None:
                continue
            conversion, load = pair
            old = positions.get(conversion.uid, -1)
            if (not 0 <= positions.get(load.uid, -1) < old < end or
                    load.block != conversion.block or conversion.block != target.block):
                continue
            crossed = operations[old + 1:end]
            if any(motion_boundary(op) for op in crossed) or not preserves_scratch_lifetime(hw, conversion, target, crossed):
                continue
            if expose_prefetch and not any(global_load(op) for op in crossed):
                continue
            transfers.append((old, conversion))
        if transfers:
            ordered = tuple(op for _, op in sorted(transfers, key=lambda pair: pair[0]))
            late[target.uid] = ordered
            moved.update(op.uid for op in ordered)

    if not moved:
        return operations, {}
    result = tuple(item for op in operations if op.uid not in moved for item in (*late.get(op.uid, ()), op))
    if tuple(op.uid for op in result) == tuple(op.uid for op in operations):
        return operations, {}
    return result, late


def layout_prefetch_body(hw, loop, body, terminal):
    """Sink the current iteration's latch-only layout to scf.yield."""
    if loop.opcode != 'scf.for' or terminal is None or len(body.blocks) > 1:
        return body, ()
    operations, late = _sink_conversions(hw, tuple(body.operations), ((terminal, terminal.operands),),
                                        expose_prefetch=False)
    if not late:
        return body, ()
    return SimpleNamespace(uid=body.uid, blocks={}, operations=operations), tuple(op.source_line for op in late[terminal.uid])


def retime_loop_entries(hw, operations):
    """Sink entry payloads only where that exposes another independent load."""
    operations = tuple(operations)
    targets = [(op, [arg.initial for arg in op.loop_arguments]) for op in operations if op.opcode == 'scf.for']
    operations, late = _sink_conversions(hw, operations, targets, expose_prefetch=True)
    return operations, tuple({'loop_line': op.source_line, 'conversion_lines': [cvt.source_line for cvt in late[op.uid]]}
                             for op, _ in targets if op.uid in late)


_ADDRESS_ARITHMETIC = frozenset((
    'arith.addi', 'arith.subi', 'arith.muli', 'arith.andi', 'arith.ori', 'arith.xori',
    'arith.cmpi', 'arith.shli', 'arith.shrui', 'arith.shrsi', 'arith.extui', 'arith.extsi',
    'arith.trunci', 'arith.index_cast', 'tt.splat', 'tt.make_range', 'tt.broadcast',
    'tt.expand_dims', 'tt.reshape', 'tt.trans',
))


def _address_value(op):
    return (op.opcode in _ADDRESS_ARITHMETIC and len(op.results) == 1
            and op.results[0].typ.element.startswith('i') and not op.results[0].typ.pointer)


def _address_operand(op, number):
    if global_load(op):
        return number < (3 if op.opcode == 'hcug.buffer_load' else 2)
    if op.opcode == 'hcug.buffer_store':
        return number in (1, 2, 3)
    return (op.opcode == 'tt.store' and number in (0, 2) and op.operands
            and op.operands[0].typ.address_space == 1)


def _entry_read_gap(operations, first, fence):
    """Slot after independent global reads issue, before consuming a report."""
    loaded = set()
    for i in range(first, min(fence + 1, len(operations))):
        op = operations[i]
        if any(v.uid in loaded for v in op.operands):
            # Even if this consumer is itself a dependent load or a scratch
            # conversion, the earlier, independent reads can already issue.
            return i
        if i == fence:
            break
        if global_load(op):
            loaded.update(v.uid for v in op.results)
        elif not _address_value(op) and op.opcode != 'arith.constant':
            # Unknown/opportunistic scheduling beyond a non-address
            # instruction is not proof of an exposed entry read window.
            break
    return None


def _entry_address_placement(operations, uses, visible, first, fence, end, gap, arguments):
    """Pure address ordering: preserve load issue, then use the RAW window."""
    typed, stores = set(), set()
    moved = {}
    for i in range(end - 1, -1, -1):
        op = operations[i]
        if not _address_value(op):
            continue
        value, = op.results
        consumers = uses[value.uid]
        if (not consumers or value.uid not in visible
                or any(j <= i or (j not in typed and not _address_operand(operations[j], number))
                       for j, number in consumers)):
            continue
        typed.add(i)
        if all(j in stores or (operations[j].opcode in ('tt.store', 'hcug.buffer_store')
                               and _address_operand(operations[j], number))
               for j, number in consumers):
            stores.add(i)
        if i < first and value.typ.shape:
            destination = min(fence, min(moved.get(j, j) for j, _ in consumers))
            if i in stores and gap is not None:
                # This chain was already available at entry. Keep it out
                # of the input issue prefix, but don't sink it through the
                # consumer of the input (and lose the load-return overlap).
                destination = min(destination, gap)
            if destination > first:
                moved[i] = destination

    if gap is not None:
        available = {v.uid for v in arguments}
        for i, op in enumerate(operations[:gap]):
            # An issued global read has NOT produced its register value.
            # Only the pure prefix rooted in live-ins is available for
            # the independent work placed into this issue window.
            pure = (_address_value(op) or op.opcode.startswith('arith.')
                    or op.opcode in ('tt.get_program_id', 'tt.get_num_programs', 'tt.addptr'))
            if (pure and moved.get(i, i) <= gap
                    and all(v.uid in available for v in op.operands)):
                available.update(v.uid for v in op.results)
        for i in range(gap + 1, fence):
            op = operations[i]
            if op.opcode in ('tt.store', 'hcug.buffer_store'):
                break
            if i not in stores or not all(v.uid in available for v in op.operands):
                continue
            moved[i] = gap
            available.update(v.uid for v in op.results)
    return moved


def _address_motion_pressure(hw, operations, uses, values, moved):
    """Retain the conservative VGPR/lifetime budget for the chosen schedule."""
    from collections import defaultdict
    from ..models.ttgir.ttgir_hardware import register_words

    # Use original coordinates for untouched ops and an ordered sub-slot
    # for ops before their target. Count the entire moved range and temps,
    # not only the interval outside the old range. The baseline bound is
    # left intact, so none of these changes assumes freed register space.
    stride = len(operations) + 1
    def at(i):
        return moved[i] * stride + i if i in moved else (i + 1) * stride - 1

    pressure = defaultdict(int)
    def add_range(lo, hi, words):
        pressure[lo] += words
        pressure[hi + 1] -= words

    moved_values = set()
    outer_values = set()
    definitions = {v.uid:i for i, op in enumerate(operations) for v in op.results}
    for i in moved:
        op = operations[i]
        value, = op.results
        moved_values.add(value.uid)
        start = at(i)
        last = max(at(j) for j, _ in uses[value.uid])
        if (any(at(j) < start for j, _ in uses[value.uid])
                or any(v.uid in definitions and at(definitions[v.uid]) >= start for v in op.operands)):
            return None  # no SSA use may move ahead of its producer
        add_range(start, last, max(1, register_words(hw.p, value.typ)))
        temps = hw.plan(op).temporary_registers
        if temps and temps[-1]:
            add_range(start, start, temps[-1])
        outer_values.update(v.uid for v in op.operands)
    for uid in outer_values - moved_values:
        original_end = (max(j for j, _ in uses[uid]) + 1) * stride - 1
        new_end = max(at(j) for j, _ in uses[uid])
        if new_end > original_end:
            # Use the last visible original consumer even if there is an
            # unobserved later one: this can only increase the bound.
            add_range(original_end, new_end, max(1, register_words(hw.p, values[uid].typ)))
    current = extra = 0
    for _, change in sorted(pressure.items()):
        current += change
        extra = max(extra, current)
    return extra


def retime_entry_addresses(hw, operations, estimate, resident):
    """Schedule independent integer address work while entry VMEM is pending.

    Late-only operands must not hold up earlier reads. Once those reads
    have issued, output address and predicate work need not wait for data
    return. The original memory/effect order, active wave costs and
    lifetimes at control or scratch fences are not rewritten.
    """
    from collections import defaultdict
    from .hardware_contract import GFX936_PACKED_VGPR_ADDRESSABLE

    if not operations:
        return operations, (), 0
    block = operations[0].block
    end = next((i for i, op in enumerate(operations) if op.block != block or motion_boundary(op)
                or op.opcode in LIFETIME or op.opcode.startswith(('ttg.local_', 'tle.'))
                or 'atomic' in op.opcode), len(operations))
    # A convert can introduce a publication not yet explicit in TTGIR.
    # We may prove later uses in the block but never hoist over such a fence.
    fence = next((i for i in range(end) if operations[i].opcode == 'ttg.convert_layout'), end)
    first = next((i for i in range(fence) if global_load(operations[i])), fence)
    if first == fence:
        return operations, (), 0
    gap = _entry_read_gap(operations, first, fence)
    if gap is None and not any(_address_value(op) and op.results[0].typ.shape for op in operations[:first]):
        return operations, (), 0
    uses = defaultdict(list)
    values = {}
    for i, op in enumerate(operations[:end]):
        values.update((v.uid, v) for v in op.results)
        for number, value in enumerate(op.operands):
            uses[value.uid].append((i, number))
            values[value.uid] = value
    visible = {uid for uid, consumers in uses.items() if len(consumers) == hw.uses[uid]}
    arguments = getattr(hw.p, 'arguments', ())
    for slot in ((gap, None) if gap is not None else (None,)):
        moved = _entry_address_placement(operations, uses, visible, first, fence, end, slot, arguments)
        if not moved:
            return operations, (), 0
        extra = _address_motion_pressure(hw, operations, uses, values, moved)
        if extra is None:
            continue
        vgpr = max(estimate['vgpr'], estimate.get('vgpr_upper', estimate['vgpr'])) + extra
        if (vgpr <= GFX936_PACKED_VGPR_ADDRESSABLE
                and hw.cal.contract.balanced_occupancy(dict(estimate, vgpr=vgpr)) >= resident):
            break
    else:
        return operations, (), 0

    slots = defaultdict(list)
    for i, destination in sorted(moved.items()):
        slots[destination].append(operations[i])
    result = tuple(item for i, op in enumerate(operations) if i not in moved for item in (*slots[i], op))
    return result, tuple(operations[i].source_line for i in sorted(moved)), extra


def retime_entry_scalar_read(hw, operations, estimate, resident, reserved=0):
    """Expose a launch-scalar read and its address before independent VMEM.

    Model the pinned scalar/global scheduling pattern only within a
    straight-line, read-only entry. No read can cross a write, local
    exchange or other side effect here. The scalar address is not derived
    from the tensor payload. Materializing it early must preserve the
    original resident window even if the new lifetime fully overlaps.
    """
    from ..models.ttgir.memory_access import default_cache
    from ..models.ttgir.scalar_memory import plain_load
    from ..models.ttgir.ttgir_hardware import register_words
    from .hardware_contract import GFX936_PACKED_VGPR_ADDRESSABLE

    scopes = getattr(hw, 'immutable_read_scopes', ())
    if not operations or not scopes:
        return operations, ()
    first = read = None
    index = {}
    block = operations[0].block
    roots = ('tt.get_program_id', 'tt.get_num_programs', 'arith.constant')
    for i, op in enumerate(operations):
        if op.block != block or motion_boundary(op):
            break
        if global_load(op):
            if not default_cache(op) or op.attrs.get('is_volatile') or op.attrs.get('volatile'):
                break
            if first is None:
                if not op.results or not op.results[0].typ.shape:
                    break  # scalar already leads this read prefix
                first = i
            elif (op.uid in scopes and plain_load(op) and not op.operands[0].typ.shape
                    and hw.scalar_uniform(op.operands[0])):
                read = i
                break
        elif not (op.opcode in roots or op.opcode in _ADDRESS_ARITHMETIC or op.opcode == 'tt.addptr'
                  or op.opcode.startswith(('arith.', 'math.'))):
            break
        index[op.uid] = i
    if read is None:
        return operations, ()

    pending = list(operations[read].operands)
    anchor = 0
    address = set()
    while pending:
        value = pending.pop()
        producer = value.producer
        if producer is None or producer.uid not in index:
            continue  # block arguments / dominating registers
        j = index[producer.uid]
        if j in address:
            continue
        if (producer.opcode not in roots and
                (_address_value(producer) or producer.opcode == 'tt.addptr') and not value.typ.shape):
            address.add(j)
            pending.extend(producer.operands)
        elif j < first:
            anchor = max(anchor, j + 1)
        else:
            return operations, ()  # a tensor read or unmatched address computation
    if anchor > first:
        return operations, ()
    moved = (*sorted(j for j in address if j >= anchor), read)
    extra = 0
    for j in moved:
        op = operations[j]
        extra += sum(max(1, register_words(hw.p, v.typ)) for v in op.results)
        if j != read:
            temps = hw.plan(op).temporary_registers
            extra += temps[-1] if temps else 0
    vgpr = max(estimate['vgpr'], estimate.get('vgpr_upper', estimate['vgpr'])) + reserved + extra
    if (vgpr > GFX936_PACKED_VGPR_ADDRESSABLE
            or hw.cal.contract.balanced_occupancy(dict(estimate, vgpr=vgpr)) < resident):
        return operations, ()
    insert = tuple(operations[j] for j in moved)
    skip = set(moved)
    result = (*operations[:anchor], *insert, *(op for j, op in enumerate(operations[anchor:], anchor) if j not in skip))
    return result, tuple(op.source_line for op in insert)
