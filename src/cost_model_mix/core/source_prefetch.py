"""Retiming witnesses for loop-carried layout payloads.

A TTGIR conversion is a pure ownership change. The lowering may need LDS
scratch and a barrier, but that private scratch does not make unrelated
current-iteration compute wait for next iteration's load. Retiming the whole
conversion (not hoisting the barrier independently) exposes the legal overlap.
"""
from types import SimpleNamespace


READS = frozenset(('tt.load', 'hcug.buffer_load'))


def _fenced(op):
    return ('barrier' in op.opcode or 'async' in op.opcode or 'wait' in op.opcode
            or op.opcode in ('tt.call', 'ttg.warp_specialize')
            or any(_fenced(inner) for region in op.regions for inner in region.operations))


def layout_prefetch_body(hw, loop, body, terminal):
    """Sink a load's direct, latch-only layout conversion inside scf.for.

    The VMEM load stays at its original point and is not moved across any
    writer. Dependencies use the already-loaded SSA value. No conversion
    crosses a nested yield, an explicit scheduling/fence/async boundary or
    a loop scope. Keep the packed source no larger than the old payload.
    """
    if loop.opcode != 'scf.for' or terminal is None or len(body.blocks) > 1:
        return body, ()
    carried = {v.uid for v in terminal.operands}
    candidates = []
    available = set()
    operations = body.operations
    last_boundary = max((i for i, op in enumerate(operations) if _fenced(op)), default=-1)
    for i, op in enumerate(operations):
        if (i > last_boundary and op.opcode == 'ttg.convert_layout' and len(op.results) == len(op.operands) == 1
                and op.results[0].uid in carried and hw.uses[op.results[0].uid] == 1
                and op.operands[0].uid in available):
            src, dest = hw.layout(op.operands[0].typ), hw.layout(op.results[0].typ)
            if src.unique_extent('register') <= dest.unique_extent('register'):
                candidates.append(op)
        if op.opcode in READS:
            available.update(v.uid for v in op.results)
    if not candidates:
        return body, ()
    moved = {op.uid for op in candidates}
    reordered = [op for op in operations if op.uid not in moved and op is not terminal]
    reordered.extend(candidates)
    reordered.append(terminal)
    if [op.uid for op in reordered] == [op.uid for op in operations]:
        return body, ()
    return SimpleNamespace(uid=body.uid, blocks={}, operations=reordered), tuple(op.source_line for op in candidates)


def retime_loop_entries(hw, operations):
    """Place a pure conversion of a loaded entry value at its first use.

    A pipeline prologue can prefetch several unrelated tile inputs before it
    needs any of their carried layouts. An inferred LDS publication belongs
    to the conversion, not to the earlier global load. Moving the entire
    conversion within its basic block permits this use-frontier schedule
    without moving any loads, stores, allocations or explicit waits.
    """
    operations = tuple(operations)
    if not any(op.opcode == 'scf.for' for op in operations):
        return operations, ()
    positions = {op.uid: index for index, op in enumerate(operations)}
    late, moved, evidence = {}, set(), []
    boundary = -1
    for end, loop in enumerate(operations):
        if loop.opcode == 'scf.for':
            entries = []
            for arg in loop.loop_arguments:
                value = arg.initial
                cvt = value.producer if value is not None else None
                if (cvt is None or cvt.opcode != 'ttg.convert_layout' or hw.uses[value.uid] != 1 or
                        len(cvt.operands) != 1 or len(cvt.results) != 1):
                    continue
                index = positions.get(cvt.uid, -1)
                loaded, = cvt.operands
                load = loaded.producer
                if (not boundary < index < end or load is None or load.opcode not in READS or
                        positions.get(load.uid, -1) >= index or cvt.block != loop.block or
                        loaded.typ.shape != value.typ.shape or loaded.typ.bits != value.typ.bits):
                    continue
                if not any(op.opcode in READS for op in operations[index + 1:end]):
                    continue
                if hw.layout(loaded.typ).unique_extent('register') > hw.layout(value.typ).unique_extent('register'):
                    continue
                entries.append((index, cvt))
            if entries:
                order = tuple(cvt for _, cvt in sorted(entries, key=lambda row: row[0]))
                late[loop.uid] = order
                moved.update(cvt.uid for cvt in order)
                evidence.append({'loop_line': loop.source_line, 'conversion_lines': [cvt.source_line for cvt in order]})
        # Don't move an exchange across allocation-lifetime changes,
        # explicit scheduling fences, or nested/control-flow regions.
        if (loop.regions or loop.opcode.startswith(('cf.', 'scf.')) or
                loop.opcode in ('ttg.local_alloc', 'ttg.local_dealloc') or _fenced(loop)):
            boundary = end
    if not moved:
        return operations, ()
    result = []
    for op in operations:
        if op.uid not in moved:
            result.extend(late.get(op.uid, ()))
            result.append(op)
    return tuple(result), tuple(evidence)
