"""Borrow finalized TTGIR ownership when every native memory access matches.

Exact artifact binding remains the Predictor's responsibility. Actual compiler
debug location, kind, width and return semantics are required, just as in the
LLVM/native geometry matcher. Incomplete coverage retains LLVM analysis.
"""
from pathlib import Path
import re
from .extract import debug_locations
from .memory_alignment import MemoryGeometryIndex


def geometry_from_ttgir(native,kernel,instance,context):
    typed=getattr(native,'ttgir_model',None)
    path=kernel.paths.get('ttgir')
    if typed is None or not path:return None
    from ..ttgir.ttgir_hardware import HardwareInference
    from ..ttgir.ttgir_ir import known
    program=typed.program({'ttgir':path})
    if program.warps!=kernel.resources['num_waves']:return None
    locations=debug_locations(Path(path).read_text())
    domain=context.grid_shape if context and context.grid_shape else (1,)
    import math
    grid=max(1,math.prod(domain))
    from ..grid_domain import domain_points,coordinates
    points=domain_points(domain,program,instance)
    scenes=[]
    memory_ops={'tt.load','tt.store','tt.atomic_rmw','hcug.buffer_load','hcug.buffer_store','hcug.buffer_atomic_rmw',
                'ttg.local_load','ttg.local_store','ttg.local_alloc'}
    available=set()
    for op in program.operations:
        if op.opcode in memory_ops:
            location=re.findall(r'loc\((#loc[\w]*)\)',op.text)
            if location and locations.get(location[-1]):available.add(locations[location[-1]])
    for inst in kernel.instructions:
        if inst.kind in ('vmem_load','vmem_store','lds_load','lds_store','atomic','lds_atomic') and tuple(inst.source_location) not in available:
            return None
    for point,weight in points:
        pid=coordinates(point,domain)
        hw=HardwareInference(program,typed.cal,instance,pid,domain)
        hw.eval.tensor_shapes=instance.get('tensor_shapes',{})
        rows=[]
        def walk(region,hardware):
            for op in region.operations:
                if op.opcode=='scf.if':
                    condition=known(hardware.eval.evaluate(op.operands[0])) if op.operands else None
                    children=op.regions if condition is None else op.regions[0:1] if condition else op.regions[1:2]
                    for child in children:
                        if walk(child,hardware) is False:return False
                elif op.opcode=='scf.for' and op.regions:
                    count,evidence=hardware.eval.loop_count(op)
                    if count==0:continue
                    if count is None:return False
                    lower,upper,step=evidence.get('bounds',[None,None,None])
                    if any(v is None for v in (lower,upper,step)):return False
                    from types import SimpleNamespace
                    from ..ttgir.ttgir_finite_loops import classify_loop
                    if count>1 and classify_loop(SimpleNamespace(hw=hardware),op)['needs_transfer']:
                        return False
                    # A single frame is valid only after the shared SSA proof
                    # establishes geometry/control invariance. Otherwise retain
                    # LLVM's symbolic bound; no midpoint iteration is guessed.
                    bindings={op.induction.uid:lower}
                    for arg in op.loop_arguments:
                        if arg.initial is not None:bindings[arg.uid]=hardware.eval.snapshot_binding(arg.initial)
                    child_hw=hardware.runtime_context(bindings,hardware.eval.evaluation_epoch+((op.uid,'native-guidance'),))
                    if walk(op.regions[0],child_hw) is False:return False
                elif op.opcode in memory_ops:
                    location=re.findall(r'loc\((#loc[\w]*)\)',op.text)
                    source=locations.get(location[-1]) if location else None
                    if not source:continue
                    plan=hardware.plan(op)
                    if plan.unknown:return False
                    for geometry in plan.geometry:
                        if geometry.get('kind') not in ('vmem_load','vmem_store','lds_load','lds_store','atomic','lds_atomic'):continue
                        rows.append(dict(geometry,static_access_id=('ttgir',op.uid,geometry.get('register_group',0)),llvm_debug_location=source,ttgir_geometry_guidance={
                            'source':'finalized TTGIR ownership + bound caller + compiler debug location',
                            'memory_kind_width_checked':True,'loop_frame':'single iteration or SSA-proven geometry invariant'}))
                elif op.opcode=='scf.while':return False
        if walk(program.root,hw) is False:return None
        index=MemoryGeometryIndex(rows)
        for inst in kernel.instructions:
            if inst.kind not in ('vmem_load','vmem_store','lds_load','lds_store','atomic','lds_atomic'):continue
            row,proof=index.match(inst)
            if row is None or proof['method']!='compiler_source_location_kind_width':return None
        scenes.append((rows,weight,point))
    if not scenes:return None
    from ..memory_geometry import merge_domain_geometry
    return merge_domain_geometry(scenes)
