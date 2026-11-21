"""Retiming witness for a loop latch's unused-until-next-iteration payload.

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
