"""Borrow finalized TTGIR ownership when every native memory access matches.

Exact artifact binding remains the Predictor's responsibility. Actual compiler
debug location, kind, width and return semantics are required, just as in the
LLVM/native geometry matcher. Incomplete coverage retains LLVM analysis.
"""
from pathlib import Path
from collections import Counter,defaultdict
import re
from .extract import debug_locations
from .memory_alignment import MemoryGeometryIndex


def geometry_from_ttgir(native,kernel,instance,context,*,global_only=False):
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
    from ..grid_domain import domain_points,coordinates,iteration_classes,DomainError
    from ..memory_geometry import merge_domain_geometry
    from ...core.control import loop_bindings,flow,condition
    points=domain_points(domain,program,instance)
    scenes=[]
    memory_ops={'tt.load','tt.store','tt.atomic_rmw','hcug.buffer_load','hcug.buffer_store','hcug.buffer_atomic_rmw',
                'ttg.local_load','ttg.local_store','ttg.local_alloc'}
    if global_only:memory_ops.difference_update(('ttg.local_load','ttg.local_store','ttg.local_alloc'))
    kinds={'vmem_load','vmem_store','atomic'} if global_only else {'vmem_load','vmem_store','atomic','lds_load','lds_store','lds_atomic'}
    native_proofs=getattr(kernel,'proved_loop_counts',None)
    native_counts=Counter((tuple(row['source_location']),row['count']) for row in native_proofs or [] if row['count']>0)
    available=set()
    for op in program.operations:
        if op.opcode in memory_ops:
            location=re.findall(r'loc\((#loc[\w]*)\)',op.text)
            if location and locations.get(location[-1]):available.add(locations[location[-1]])
    for inst in kernel.instructions:
        if inst.kind in kinds and tuple(inst.source_location) not in available:
            return None
    for point,weight in points:
        pid=coordinates(point,domain)
        hw=HardwareInference(program,typed.cal,instance,pid,domain)
        from ..static_memory import bind
        hw.eval.static_memory=bind(instance)
        hw.eval.tensor_shapes=instance.get('tensor_shapes',{})
        events=defaultdict(list);source_loops={};changing=set();source_scopes=defaultdict(set)
        def walk(region,hardware,multiplicity=1,scope=()):
            operations=region.operations
            if len(region.blocks)>1:
                _,edges,_,_,ordered,remaining=flow(region,hardware.eval)
                if remaining or any(len(edges[block])>1 for block in ordered):return False
                operations=[op for block in ordered for op in region.blocks[block]]
            for op in operations:
                if op.opcode=='scf.if':
                    predicate=condition(op.operands[0],hardware.eval) if op.operands else None
                    if predicate is None:return False
                    children=op.regions[0:1] if predicate else op.regions[1:2]
                    for child in children:
                        if walk(child,hardware,multiplicity,scope) is False:return False
                elif op.opcode=='scf.for' and op.regions:
                    count,evidence=hardware.eval.loop_count(op)
                    if count==0:continue
                    if count is None:return False
                    lower,upper,step=evidence.get('bounds',[None,None,None])
                    if any(v is None for v in (lower,upper,step)):return False
                    from types import SimpleNamespace
                    from ..ttgir.ttgir_finite_loops import classify_loop
                    varying=count>1 and classify_loop(SimpleNamespace(hw=hardware),op)['needs_transfer']
                    location=locations.get(op.location_ref)
                    if not location and varying:return False
                    source_loops[op.uid]=(tuple(location or ()),count)
                    classes=[{'first':0,'cardinality':count}]
                    if varying:
                        changing.add(op.uid)
                        if native_proofs is None or not native_counts[(tuple(location),count)]:return False
                        _,_,steps=loop_bindings(program,op,hardware.eval,count,evidence)
                        if any(steps.get(arg.uid) is None for arg in op.loop_arguments
                               if arg.typ.pointer or arg.typ.element.startswith('i')):return False
                        try:classes=iteration_classes(hardware,op,evidence['bounds'],count,{uid:step for uid,step in steps.items() if step is not None})
                        except DomainError:return False
                        if len(classes)>64:return False
                    for frame in classes:
                        bindings,bounds,_=loop_bindings(program,op,hardware.eval,count,evidence,frame['first'])
                        child_hw=hardware.runtime_context(bindings,hardware.eval.evaluation_epoch+((op.uid,'native-guidance',frame['first']),))
                        child_hw.eval.symbol_bounds=bounds
                        if walk(op.regions[0],child_hw,multiplicity*frame['cardinality'],scope+(op.uid,)) is False:return False
                elif op.opcode in memory_ops:
                    location=re.findall(r'loc\((#loc[\w]*)\)',op.text)
                    source=locations.get(location[-1]) if location else None
                    if not source:continue
                    plan=hardware.plan(op)
                    geometries=[]
                    for index,geometry in enumerate(plan.geometry):
                        if geometry.get('kind') not in kinds:continue
                        geometries.append(dict(geometry,static_access_id=('ttgir',op.uid,geometry.get('register_group',index)),llvm_debug_location=source,ttgir_geometry_guidance={
                            'source':'finalized TTGIR ownership + bound caller + compiler debug location',
                            'memory_kind_width_checked':True,'loop_frame':'SSA invariant or complete finite iteration classes; native recurrence matched'}))
                    events[op.uid].append((geometries,multiplicity))
                    source_scopes[tuple(source)].add(scope)
                elif op.opcode=='scf.while':return False
        if walk(program.root,hw) is False:return None
        if native_proofs is not None:
            source_counts=Counter(source_loops.values())
            if any(number>source_counts[key] for key,number in native_counts.items()):return None
            for uid in changing:
                location,_=source_loops[uid]
                if {k:v for k,v in source_counts.items() if k[0]==location}!={k:v for k,v in native_counts.items() if k[0]==location}:return None
        rows=[]
        for occurrences in events.values():
            total=sum(count for _,count in occurrences)
            rows.extend(merge_domain_geometry([(geometry,count/total,index) for index,(geometry,count) in enumerate(occurrences)]))
        if global_only and (changing or grid>1):
            # Traffic classes certify transactions, not the union of absolute
            # byte addresses over translated iterations/CTAs. Retain a
            # conservative alias region until a full symbolic range exists.
            for row in rows:row['address_ranges_complete']=False
        index=MemoryGeometryIndex(rows)
        for inst in kernel.instructions:
            if inst.kind not in kinds:continue
            row,proof=index.match(inst)
            if row is None or proof['method'] not in ('compiler_source_location_kind_width','compiler_source_compatible_geometry_bound'):return None
            scopes=source_scopes[tuple(inst.source_location)]
            if any(set(scope)&changing for scope in scopes):
                if len(scopes)!=1:return None
                expected={source_loops[uid] for uid in next(iter(scopes))}
                actual={(tuple(item['source_location']),item['count']) for item in native_proofs
                        if inst.index in item['instructions']}
                if expected!=actual:return None
        scenes.append((rows,weight,point))
    if not scenes:return None
    return merge_domain_geometry(scenes)
