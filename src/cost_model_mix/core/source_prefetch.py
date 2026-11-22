"""Retiming of pure layout conversions to a loop's consuming SSA frontier.

Both entry and latch stay in their original basic block. Move the complete
layout exchange, not an individual LDS store, read, or publication barrier.
"""
from types import SimpleNamespace


OPAQUE = frozenset(('tt.call', 'ttg.warp_specialize', 'tt.extern_elementwise',
                    'tt.elementwise_inline_asm'))


def motion_boundary(op):
    code = op.opcode
    return (bool(op.regions) or code.startswith(('scf.', 'cf.')) or code in OPAQUE
            or code in ('ttg.local_alloc', 'ttg.local_dealloc')
            or any(effect in code for effect in ('barrier', 'async', 'wait')))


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
            if any(motion_boundary(op) for op in crossed):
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
