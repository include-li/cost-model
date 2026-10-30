"""Cheap, source-proven applicability gaps before expensive typed liveness.

No time/work budget and no observed performance is a rejection proof. A
single-block root for-loop whose bound cannot be instantiated, and cannot
receive an earlier SCF transfer binding, necessarily emits unknown work in the
existing scheduler. Its one-iteration diagnostic cannot become a score.
"""
import math
from .ttgir_ir import Evaluator


def unbound_root_loop(program, instance, grid=None):
    if len(program.root.blocks)>1 or grid is not None and math.prod(grid)==0:
        return None
    loops=[op for op in program.root.operations if op.opcode=='scf.for' and len(op.bounds)==3]
    if not loops:return None
    def stable(value, active=None):
        if value is None or value.initial is not None:return False
        active=set() if active is None else set(active)
        if value.uid in active:return False
        active.add(value.uid)
        op=value.producer
        if op is None:return True
        if op.opcode.startswith('scf.'):return False
        return all(stable(v,active) for v in op.operands)
    domain=tuple(grid or (1,));extent=max(1,int(math.prod(domain)))
    points=[0] if extent==1 else [0,extent-1]+([extent//2] if extent>2 else [])
    def coords(flat):
        dims=domain+(1,)*(3-len(domain));x=flat%dims[0];flat//=dims[0];y=flat%dims[1];flat//=dims[1]
        return x,y,flat%dims[2]
    for op in loops:
        if not all(stable(v) for v in op.bounds):continue
        for point in points:
            evaluator=Evaluator(program,instance.get('sizes',{}),coords(point),domain)
            count,evidence=evaluator.loop_count(op)
            if count is None:
                return {'kind':'uninstantiated_unconditional_source_loop','operation_uid':op.uid,
                    'ttgir_line':op.source_line,'representative_point':point,'bound_evidence':evidence,
                    'proof':'single-block root loop; bound graph contains no SCF results/carried bindings; existing scheduler necessarily adds uninstantiated_loop unknown work',
                    'artifact_hashes':program.hashes,'no_iteration_cost_or_timeout_used':True}
    return None
