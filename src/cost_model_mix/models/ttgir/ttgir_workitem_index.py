"""Source-lowered rank-one range coordinates from the workitem-id live-in."""
from collections import defaultdict


# Match the common partial-permutation case of applyLinearLayoutVec. A mixed
# (GF2 XOR) basis still needs the original conservative fallback.
def bit_diagonals(lane, warp, warps):
    if len(lane) != 6 or warps < 1 or warps & (warps - 1) or len(warp) != warps.bit_length() - 1:
        return None
    diagonal = defaultdict(int)
    used = 0
    for axis, bit in enumerate((*lane, *warp)):
        if not bit:
            continue
        if bit < 0 or bit >= 1 << 31 or bit & (bit-1) or bit & used:
            return None
        used |= bit
        diagonal[bit.bit_length() - 1 - axis] |= 1 << axis
    return tuple(sorted(diagonal.items())), used


def _piece(mask, shift, declared):
    if mask == declared:
        return () if not shift else ('v_lshlrev_b32' if shift > 0 else 'v_lshrrev_b32',)
    # A contiguous right-shifted field is one unsigned bit extract. A
    # left shift must still preserve high bits outside the selected field.
    at = (mask & -mask).bit_length() - 1
    field = mask >> at
    if shift < 0 and at == -shift and (field & (field+1)) == 0:
        return ('v_bfe_u32',)
    return ('v_and_b32',) + (() if not shift else ('v_lshlrev_b32' if shift > 0 else 'v_lshrrev_b32',))


def _register_suffix(offsets, used, start):
    # applyLinearLayoutVec XORs a register constant after computing the
    # thread base. When its bits are disjoint, an immediate start can be
    # folded into that constant provided it cannot carry into the base.
    groups = defaultdict(int)
    for offset in offsets:
        if not used:
            continue  # all per-register coordinates are compile constants
        combined = start + offset
        if not offset & used and 0 <= combined < 1 << 31 and not combined & used:
            groups[('v_or_b32',) if combined else ()] += 1
            continue
        first = ('v_xor_b32' if offset & used else 'v_or_b32',) if offset else ()
        groups[first + (('v_add_u32',) if start else ())] += 1
    return groups


def workitem_range(hardware, op, count, waves):
    """A bounded estimate of the pinned HCU range materialization.

    HCU forms lane/warp from workitem.id.x and concatenates them again
    before the diagonal bit mapping. LLVM can fold the source mask for
    the exact workgroup size. No mbcnt is required merely to name a lane;
    permutations, masks and real register constants still require work.
    For unproved shapes/maps, the caller retains its existing estimator.
    """
    from .ttgir_hardware import Plan

    program = hardware.p
    value = op.results[0]
    if (program.target != 'hip:gfx936' or program.wave_size != 64 or getattr(program, 'num_ctas', None) != 1
            or len(value.typ.shape) != 1 or value.typ.element != 'i32' or waves != program.warps):
        return None
    layout = hardware.layout(value.typ)
    if any(any(b) for b in layout.bases[3]) or layout.extent('register') > 32:
        return None
    register, lane, warp, _ = (tuple(v[0] for v in axis) for axis in layout.bases)
    diagonals = bit_diagonals(lane, warp, program.warps)
    start = op.attrs.get('start')
    if diagonals is None or type(start) is not int:
        return None
    # Complete source register groups only. A clipped group needs an
    # exact component mask rather than a guess about which output is live.
    offsets = {layout.apply(reg)[0] for reg in range(1 << len(register))}
    if count != len(offsets):
        return None
    pieces, used = diagonals
    active = 64 * program.warps - 1
    def primitive(key, multiplicity=1):
        return hardware.primitive(key, 'valu', multiplicity, waves=waves,
                                  notes='HCU workitem-id bit projection / immediate range coordinate')

    total = bit_projection_plan(primitive, pieces, active, waves)
    base_tail = total.latency
    suffix = Plan()
    modifier_tail = 0.
    for steps, number in sorted(_register_suffix(offsets, used, start).items()):
        modifier_tail = max(modifier_tail, sum(primitive(key).latency for key in steps))
        for key in steps:
            suffix.add(primitive(key, number), serial=False)
    total.add(suffix, serial=False)
    total.latency = base_tail + max(modifier_tail, suffix.latency)
    total.reason = 'HCU MakeRangeOp / applyLinearLayoutVec over ABI workitem.id.x; no runtime payloads.'
    if total.unknown:
        return None
    total.geometry.append({'index_bit_projection': {'diagonals': pieces, 'register_coordinates': len(offsets),
                                                     'range_start': start}})
    return total


def bit_projection_plan(primitive, pieces, declared, waves, *, lane_or3=False):
    """Price independent bit extraction arms and the disjoint OR tree."""
    from .ttgir_hardware import Plan
    plans = {}
    def get(key, count=1):
        k = key, count
        if k not in plans:
            plans[k] = primitive(key, count)
        return plans[k]

    total = Plan()
    critical = 0.
    for shift, mask in pieces:
        arm = 0.
        for key in _piece(mask, shift, declared):
            inst = get(key)
            arm += inst.latency
            total.add(inst, serial=False)
        critical = max(critical, arm)
    if lane_or3 and len(pieces) == 3 and not get('v_or3_b32').unknown:
        # These are three single-result, lane-varying arms in one
        # applyLinearLayout expression, with no external use or SGPR
        # operand. LLVM ThreeOp_i32_Pats<or, or, V_OR3_B32_e64> selects
        # their join as one VOP3, before the DS byte scaling.
        join = get('v_or3_b32')
        total.add(join, serial=False)
        critical += join.latency
    elif len(pieces) > 1:
        total.add(get('v_or_b32', len(pieces)-1), serial=False)
        critical += (len(pieces)-1).bit_length() * get('v_or_b32').latency
    total.latency = max(critical, total.issue_demand.get('VALU', 0.) / max(1., waves))
    return total


def shuffle_lane_byte_setup(hw, decomposition):
    """One index shared by all packed words of a pure lane permutation.

    HCU transferWithinWarp computes pLaneInv(laneId) before shuffleIdx.
    gfx936 shuffleIdx lowers to ds_bpermute with that lane scaled by four
    bytes. Mixed register/lane transpositions have word-specific XORs and
    are not covered by this pure-index proof.
    """
    p = hw.p
    lanes = decomposition['lane_permutation']
    if (p.target != 'hip:gfx936' or p.wave_size != 64 or getattr(p, 'num_ctas', None) != 1
            or decomposition['mixed_transpositions'] or decomposition['lane_permutation_identity']
            or len(lanes) != 6 or sorted(lanes) != list(range(6))):
        return None
    # HCU applyLinearLayout returns a lane index; shuffleCommon converts
    # that index to bytes only after the bits have been combined. Pricing
    # each arm already scaled hides e.g. an extract-to-bit-zero that needs
    # only BFE, not an AND and right shift.
    mapping = tuple(1 << lanes.index(i) for i in range(6))
    proof = bit_diagonals(mapping, (), 1)
    if proof is None:
        return None
    pieces, _ = proof
    setup = bit_projection_plan(lambda key, n: hw.primitive(key, 'valu', n,
                                notes='HCU applyLinearLayout lane-index permutation'),
                                pieces, p.warps * p.wave_size - 1, p.warps, lane_or3=True)
    setup.add(hw.primitive('v_lshlrev_b32', 'valu', 1, waves=p.warps,
                           notes='HCU shuffleIdx converts lane index to a DS byte offset'))
    if not setup.demand or setup.unknown:
        return None
    setup.geometry.append({'shuffle_index_bit_projection': tuple((shift + 2, mask) for shift, mask in pieces),
                           'shuffle_lane_index_projection': pieces, 'shuffle_byte_scale': 4})
    return setup
