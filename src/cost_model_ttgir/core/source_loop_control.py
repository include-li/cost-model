"""Issue-order boundaries for source-proved, retained single-wave loops."""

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


def synchronous_tensor_recurrence(hw, op, count, body):
    """A surviving plain SCF loop with no explicit cross-latch pipeline."""
    return (op.opcode == 'scf.for' and count > 1 and hw.p.target == 'hip:gfx936'
            and any(arg.typ.shape and arg.typ.element in ('f16', 'bf16', 'f32', 'f64')
                    for arg in op.loop_arguments)
            and not any('unroll' in key or 'pipeline' in key for key in op.attrs)
            and not any(item.regions and item.opcode != 'tt.reduce' or
                        item.opcode.startswith(('cf.', 'tt.call', 'func.call', 'ttg.warp_specialize'))
                        or 'async' in item.opcode for item in body.operations))


def retained_for_control(hw, op, count, body, replay_work):
    """Recognize a bounded replay of a *runtime* HCU scalar backedge.

    Binding a launch scalar gives the analysis an iteration count, not a
    compiler specialization. Ordinary W1 code with an i32 ABI upper bound
    and no async pipeline still visits a scalar PC each iteration. Charge
    its scalar control and order later issue after the branch, without
    inserting a VMEM/LGKM drain or making it wait for carried writeback.
    Constant-unrolled, multi-wave and more complex control use old rules.
    """
    if (op.opcode!='scf.for' or count<2 or len(op.bounds)!=3 or hw.p.warps!=1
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
    compare=hw.primitive('s_cmp_lt_i32','salu',1,waves=1,
                         notes='i32 runtime induction bound in a retained HCU scf.for.')
    increment=hw.primitive('s_add_u32','salu',1,waves=1,
                           notes='Per-iteration scalar index increment for a retained HCU loop.')
    branch=hw.primitive('s_branch','control',1,waves=1,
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
