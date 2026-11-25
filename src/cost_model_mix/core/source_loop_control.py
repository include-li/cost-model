"""Issue-order boundaries for source-proved retained runtime loops."""

from dataclasses import dataclass, replace

from .source_prefetch import global_load


@dataclass(frozen=True)
class RetainedFor:
    entry: tuple
    latch: tuple


def _constant_i32(value):
    op=value.producer
    return (value.typ.element=='i32' and not value.typ.shape and op is not None
            and op.opcode=='arith.constant')


def retained_for_control(hw, op, count, body, replay_work):
    """Recognize a bounded replay of a *runtime* HCU scalar backedge.

    Binding a launch scalar gives the analysis an iteration count, not a
    compiler specialization. Each executing wave visits a scalar PC with
    an i32 ABI upper bound and no software pipeline. The grouped replay
    joins the participating issue frontier before the next grouped body.
    This does not issue a CTA barrier, drain a memory counter or wait for
    the previous arithmetic's writeback. A compile-time unrolled loop and
    complex / explicitly pipelined loops do not use this estimate.
    """
    if (op.opcode!='scf.for' or count<2 or len(op.bounds)!=3
            or getattr(hw.p,'target',None)!='hip:gfx936' or hw.p.wave_size!=64):
        return None
    lower,upper,step=op.bounds
    if (not (_constant_i32(lower) and _constant_i32(step))
            or upper.typ.element!='i32' or upper.typ.shape or not upper.argument or upper.producer is not None
            or any('unroll' in key or 'pipeline' in key for key in op.attrs)):
        return None
    if (not any(global_load(item) for item in body.operations)
            or any(item.opcode!='scf.yield' and (item.opcode.startswith(('scf.','cf.','ttg.warp_specialize'))
                    or item.opcode in ('tt.call','func.call','tt.elementwise_inline_asm')
                    or any(s in item.opcode for s in ('async','barrier','wait'))) for item in body.operations)):
        return None
    waves = hw.p.warps
    compare=hw.primitive('s_cmp_lt_i32','salu',1,waves=waves,
                         notes='i32 runtime induction bound in a retained HCU scf.for.')
    increment=hw.primitive('s_add_u32','salu',1,waves=waves,
                           notes='Per-iteration scalar index increment for a retained HCU loop.')
    branch=hw.primitive('s_branch','control',1,waves=waves,
                        notes='Scalar loop PC transfer, with no implicit memory-counter wait.')
    if compare.unknown or increment.unknown or branch.unknown:
        return None

    def transfers(updated, dependencies, phase):
        flag=('retained-for-condition',op.uid,phase)
        predicate=replay_work(hw,op,updated,dependencies,(flag,))
        control=replace(replay_work(hw,op,branch,(flag,),()),in_order=True,gate=True)
        return predicate,control

    return RetainedFor(transfers(compare,(lower.uid,upper.uid),'entry'),
                       transfers(increment.add(compare),(upper.uid,step.uid),'latch'))
