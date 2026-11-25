"""A runtime-empty raw-buffer read still has a wave instruction."""

from .memory_access import default_cache


def retained_oob_load(hw, op, geometry, opcode, width):
    """Return an issue-only price and its OOB offset setup, or no proof.

    BufferLoadOpConversion emits one intrinsic per compiled vector group.
    BufferEmitter::fillCommonArgs selects an out-of-bounds byte offset; it
    does not turn off EXEC. A launch-bound false mask is not compiler DCE.
    This proof is only for a whole, single gfx936 wave of a raw load with
    the default zero result. No measured OOB RAW or backing service is
    asserted. Keep the known enqueue work of the same opcode.
    """
    p = hw.p
    if (p.target != 'hip:gfx936' or p.wave_size != 64 or p.warps != 1 or
            op.opcode != 'hcug.buffer_load' or len(op.operands) != 3 or
            width not in (4, 8, 16) or not default_cache(op)):
        return None
    mask = geometry['mask_evidence']
    if (mask['bound_context_counts']['known_false'] != p.wave_size or
            mask['compile_counts']['unresolved'] != p.wave_size):
        return None
    raw = hw.primitive(opcode, 'vmem_load', width=width, waves=1, cache='HBM',
                       memory_condition=('default', 'offen'),
                       notes='Runtime-empty raw-buffer packet: enqueue interval only, not HBM RAW.')
    setup = hw.primitive('v_cndmask_b32', 'valu', waves=1,
                         notes='HCU raw-buffer offset select to the OOB sentinel; no EXEC suppression.')
    if raw.unknown or setup.unknown or (issue := raw.issue_demand.get('VMEM', 0.)) <= 0.:
        return None
    raw.latency = issue
    return raw, setup
