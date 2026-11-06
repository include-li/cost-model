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
    # Preserve the original boundary/interior scene count and weighting.
    import math
    grid=max(1,math.prod(domain))
    points=[(0,1.)] if grid==1 else [(0,1./grid),(grid-1,1./grid)]+([(grid//2,(grid-2.)/grid)] if grid>2 else [])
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
        dims=tuple(domain)+(1,)*(3-len(domain));flat=point
        pid=(flat%dims[0],flat//dims[0]%dims[1],flat//(dims[0]*dims[1]))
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
                    bindings={op.induction.uid:lower+(max(count-1,0)//2)*step}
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
                        rows.append(dict(geometry,llvm_debug_location=source,ttgir_geometry_guidance={
                            'source':'finalized TTGIR ownership + bound caller + compiler debug location',
                            'memory_kind_width_checked':True,'loop_frame':'representative inferred scene'}))
                elif op.opcode=='scf.while':return False
        if walk(program.root,hw) is False:return None
        index=MemoryGeometryIndex(rows)
        for inst in kernel.instructions:
            if inst.kind not in ('vmem_load','vmem_store','lds_load','lds_store','atomic','lds_atomic'):continue
            row,proof=index.match(inst)
            if row is None or proof['method']!='compiler_source_location_kind_width':return None
        scenes.append((rows,weight))
    if not scenes:return None
    if len({len(rows) for rows,_ in scenes})!=1:return None
    combined=[]
    for index in range(len(scenes[0][0])):
        row=dict(scenes[0][0][index]);waves=[]
        for wave in range(len(row['waves'])):
            value=dict(row['waves'][wave])
            for name in ('active_lanes','lines','phase32_lines','groups','unknown_lanes'):
                value[name]=sum(scene[index]['waves'][wave].get(name,0)*weight for scene,weight in scenes)
            waves.append(value)
        row['waves']=waves;combined.append(row)
    return combined
