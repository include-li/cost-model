"""Raw HCU buffer offset predicates do not change EXEC."""

from .memory_access import default_cache


def masked_vaddr_diverges(offsets, active, states):
    """One wave supplies both a valid byte offset and the OOB sentinel.

    Test the *emitted* byte offset of BufferEmitter, not just addresses
    contributing physical cache-line work. Excluded ownership/shape and
    unresolved masks are not proof that a lane selects the sentinel.
    """
    for start in range(0, len(states), 64):
        stop = start + 64
        if 'known_false' not in states[start:stop]:
            continue
        if any(on and state == 'known_true' and offset is not None and not offset.terms
               and type(offset.const) is int and 0 <= offset.const < 1 << 31
               for offset, on, state in zip(offsets[start:stop], active[start:stop], states[start:stop])):
            return True
    return False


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


def store_issue_waves(hw, op, layout, register, geometry):
    """Return extra issue-only waves and whether HCU needs an offset select.

    BufferStoreOpConversion removes a redundant *register* group at compile
    time, but lane/warp ownership predicates feed BufferEmitter's OOB select.
    No transfer is attributable to such lanes. Expose extra wave admissions
    only for an emitted group with at least one proved feasible write; a
    wholly dead group requires a separate compiler-liveness proof.
    """
    p = hw.p
    if (p.target != 'hip:gfx936' or p.wave_size != 64 or op.opcode != 'hcug.buffer_store'
            or not default_cache(op) or not layout.canonical_owner(register)):
        return (), False
    waves = geometry['waves']
    if len(waves) != p.warps or not any(w['active_lanes'] for w in waves):
        return (), False
    redundant = bool(layout.free_bits('lane') or layout.free_bits('warp'))
    return tuple(w for w, row in enumerate(waves) if not row['active_lanes']), redundant


def masked_load_issue_waves(hw, op, width, bound_states, compile_states):
    """A launch-only false predicate still emits a zero-result raw request."""
    p = hw.p
    if (p.target != 'hip:gfx936' or p.wave_size != 64 or p.warps <= 1
            or op.opcode != 'hcug.buffer_load' or len(op.operands) != 3
            or width not in (2, 4, 8, 16) or not default_cache(op)
            or len(bound_states) != p.warps*64 or len(compile_states) != p.warps*64):
        return ()
    return tuple(w for w in range(p.warps)
                 if all(bound_states[i] == 'known_false' and compile_states[i] == 'unresolved'
                        for i in range(w*64, (w+1)*64)))
