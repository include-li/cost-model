"""Known LLVM i1/CFG wave participation, not operator-winner assertions."""
import unittest
from collections import defaultdict
from types import SimpleNamespace
from cost_model_mix.models.native.geometry import analyze_memory,LaneAnalyzer,Expr,predicate
from cost_model_mix.models.native.extract import Instruction
from cost_model_mix.models.native.memory_alignment import MemoryGeometryIndex
from cost_model_mix.models.native.calibration import Price
from cost_model_mix.models.native.model import NativeModel,Context
from cost_model_mix.models.native.cfg import build_cfg,schedule_paths

DEBUG='''
!1 = !DIFile(filename: "kernel.py", directory: "/synthetic")
!2 = distinct !DISubprogram(name: "k", file: !1, scope: !1, line: 1)
!3 = !DILocation(line: 30, column: 7, scope: !2)
'''

class KnownI1ExecutionTests(unittest.TestCase):
    def test_known_i1_and_masks_the_same_real_lanes_as_its_comparisons(self):
        ir='''define void @k(ptr %out) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %first = icmp ult i32 %tid, 64
 %zero = icmp eq i32 %tid, 0
 %both = and i1 %first, %zero
 br i1 %both, label %write, label %exit
write:
 %v = add i32 %tid, 1, !dbg !3
 store i32 %v, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''+DEBUG
        rows=analyze_memory(ir,2,include_execution=True)
        memory=[r for r in rows if r['kind']=='vmem_store'][0]
        self.assertEqual([w['active_lanes'] for w in memory['waves']],[1,0])
        scope=next(r for r in rows if r['kind']=='execution_scope' and r['llvm_debug_location']==['/synthetic/kernel.py',30,7])
        self.assertEqual(scope['issued_waves'],1);self.assertFalse(scope['unknown_control'])
    def test_known_zero_annihilates_an_unknown_i1_predicate_without_sampling(self):
        ir='''define void @k(ptr %out, i1 %unknown) {
entry:
 %never = and i1 false, %unknown
 br i1 %never, label %dead, label %exit
dead:
 store i32 1, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''+DEBUG
        rows=analyze_memory(ir,1,include_execution=True)
        self.assertEqual(next(r for r in rows if r['kind']=='execution_scope')['issued_waves'],0)
    def test_or_true_and_known_xor_are_not_unknown_control(self):
        analyzer=LaneAnalyzer('define void @k() { ret void }',1)
        self.assertEqual(analyzer.boolean('or',[True],[Expr.symbol('runtime')],'%x'),[True])
        self.assertEqual(analyzer.boolean('xor',[Expr(1)],[False],'%x'),[True])
        self.assertFalse(predicate(Expr(0)));self.assertIsNone(predicate(Expr.symbol('unknown')))
    def test_loaded_unknown_control_stays_possible_not_false(self):
        ir='''define void @k(ptr %out, i1 %unknown) {
entry:
 %maybe = and i1 true, %unknown
 br i1 %maybe, label %write, label %exit
write:
 store i32 1, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''+DEBUG
        scope=next(r for r in analyze_memory(ir,1,include_execution=True) if r['kind']=='execution_scope')
        self.assertEqual(scope['issued_waves'],1);self.assertTrue(scope['unknown_control'])
    def test_scalar_instructions_do_not_obey_vector_EXEC_scope(self):
        scope={'kind':'execution_scope','width':0,'llvm_debug_location':['/synthetic/kernel.py',30,7],'issued_waves':0,'waves':[{'active_lanes':0}]}
        index=MemoryGeometryIndex([scope])
        self.assertIsNone(index.match_execution(Instruction(0,'s_add_i32','s0,s1,s2','entry',kind='salu',source_location=('/synthetic/kernel.py',30,7))))
        self.assertIsNotNone(index.match_execution(Instruction(1,'v_add_u32','v0,v1,v2','entry',kind='valu',source_location=('/synthetic/kernel.py',30,7))))
    def test_same_source_location_union_does_not_claim_unconditional_mask(self):
        ir='''define void @k(ptr %out) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %first = icmp ult i32 %tid, 64
 %always = add i32 %tid, 1, !dbg !3
 br i1 %first, label %write, label %exit
write:
 store i32 1, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''+DEBUG
        scope=next(r for r in analyze_memory(ir,2,include_execution=True) if r['kind']=='execution_scope')
        self.assertEqual(scope['issued_waves'],2)

class VectorServiceMaskTests(unittest.TestCase):
    def test_vector_service_uses_proven_wave_subset_scalar_service_not_filtered(self):
        class Primitive:
            def price(self,inst,**kwargs):return Price(4.,2.,'VALU' if inst.kind=='valu' else 'SALU','synthetic measured primitive','measured')
        model=NativeModel(Primitive())
        ins=[Instruction(0,'v_add_u32','v0,v1,v2','entry',kind='valu',source_location=('/synthetic/kernel.py',30,7)),Instruction(1,'s_add_i32','s0,s1,s2','entry',kind='salu',source_location=('/synthetic/kernel.py',30,7))]
        scope={'kind':'execution_scope','width':0,'llvm_debug_location':['/synthetic/kernel.py',30,7],'issued_waves':1,'unknown_control':False,'waves':[{'active_lanes':64},{'active_lanes':0}]}
        model.memory_geometry=lambda *args,**kwargs:[scope]
        kernel=SimpleNamespace(paths={},hashes={},instructions=ins,warnings=[])
        region=model._regions(kernel,{'sizes':{}},Context(2,1,1.,2.,80,[]))[0]
        self.assertEqual(region.resource_demand['VALU'],2.);self.assertEqual(region.resource_demand['SALU'],4.)
    def test_static_inactive_vector_does_not_overwrite_register_readiness(self):
        ins=[Instruction(0,'v_add_u32','v0,v1,v2','entry',defs=('v0',),uses=('v1','v2'),kind='valu'),Instruction(1,'s_add_i32','s0,s1,s2','entry',defs=('s0',),uses=('s1','s2'),kind='salu')]
        cfg=build_cfg(ins);prices={0:Price(100.,100.,'VALU','synthetic'),1:Price(1.,1.,'SALU','synthetic')}
        cost,trace=schedule_paths(cfg,prices,{0:0,1:1})
        self.assertEqual(cost,1.);self.assertTrue(trace['instruction_times'][0]['skipped_static_inactive_vector'])

class ContributingWaveCapacityTests(unittest.TestCase):
    def test_inactive_compiled_waves_do_not_divide_active_operation_service(self):
        model=NativeModel(SimpleNamespace())
        compiled_four=Context(4,1,1.,4.,80,[])
        self.assertEqual(model._active_service_capacity('VALU',compiled_four,1),1.)
        self.assertEqual(model._active_service_capacity('VALU',compiled_four,4),4.)
    def test_other_active_ctas_can_still_supply_independent_issue_streams(self):
        model=NativeModel(SimpleNamespace())
        four_ctas=Context(4,4,4.,16.,320,[])
        self.assertEqual(model._active_service_capacity('VALU',four_ctas,1),4.)
        # The primitive SFU interval is measured for a wave, including its
        # quarter-rate execution. Other SIMD domains remain independent.
        self.assertEqual(model._active_service_capacity('SFU',four_ctas,1),4.)
        self.assertEqual(model._active_service_capacity('LDS_ATOMIC_SHARED',four_ctas,1),1.)
    def test_normalized_service_not_divided_again_by_idle_waves(self):
        from cost_model_mix.models.native.model import Region
        model=NativeModel(SimpleNamespace());ctx=Context(4,1,1.,4.,80,[])
        region=Region('synthetic',{}, {'VALU':8.},1.,0.,{},[],[],[],active_service_demand={'VALU':8.})
        value,details=model._envelope(region,ctx)
        self.assertEqual(value,8.);self.assertEqual(details['service']['VALU'],8.)
    def test_fractional_domain_frequency_not_interpreted_as_extra_resident_waves(self):
        model=NativeModel(SimpleNamespace());ctx=Context(4,1,1.,4.,80,[])
        self.assertEqual(model._active_service_capacity('VALU',ctx,.5),1.)

class TextOrderAndLoopControlSafetyTests(unittest.TestCase):
    def source_scope(self,body):
        return next(r for r in analyze_memory(body+DEBUG,1,include_execution=True) if r['kind']=='execution_scope')
    def test_later_true_predecessor_cannot_be_discarded_by_textual_block_order(self):
        ir='''define void @k(ptr %out) {
entry:
 %never = icmp eq i32 0, 1
 br i1 %never, label %left, label %right
left:
 br label %target
target:
 store i32 7, ptr %out, !dbg !3
 br label %exit
right:
 br label %target
exit:
 ret void
}'''
        scope=self.source_scope(ir);self.assertEqual(scope['issued_waves'],1)
    def test_loop_carried_phi_initial_value_not_an_all_iteration_fact(self):
        template='''define void @k(ptr %out) {
entry:
 br label %loop
loop:
 %iteration = phi i32 [ 0, %entry%s], [ %%next, %%latch%s]
 %second = icmp eq i32 %iteration, 1
 br i1 %second, label %body, label %latch
body:
 store i32 7, ptr %out, !dbg !3
 br label %latch
latch:
 %next = add i32 %iteration, 1
 %again = icmp ult i32 %next, 2
 br i1 %again, label %loop, label %exit
exit:
 ret void
}'''
        # f-string-like replacements avoid interpreting LLVM's % SSA syntax.
        for space in ['', ' ']:
            ir=template.replace('%entry%s','%entry'+space).replace('%%next','%next').replace('%%latch%s','%latch'+space)
            self.assertEqual(self.source_scope(ir)['issued_waves'],1)
    def test_known_branch_selects_phi_edge_instead_of_first_textual_operand(self):
        ir='''define void @k(ptr %out) {
entry:
 br i1 false, label %left, label %right
left:
 br label %join
right:
 br label %join
join:
 %v = phi i32 [ 0, %left ], [ 1, %right ]
 %yes = icmp eq i32 %v, 1
 br i1 %yes, label %write, label %exit
write:
 store i32 7, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''
        self.assertEqual(self.source_scope(ir)['issued_waves'],1)
    def test_cached_shared_memory_literal_cannot_prove_an_invariant_branch(self):
        ir='''define void @k(ptr addrspace(3) %shared, ptr %out) {
entry:
 store i32 0, ptr addrspace(3) %shared
 br label %loop
loop:
 %value = load i32, ptr addrspace(3) %shared
 %second = icmp eq i32 %value, 1
 br i1 %second, label %write, label %latch
write:
 store i32 7, ptr %out, !dbg !3
 br label %latch
latch:
 store i32 1, ptr addrspace(3) %shared
 br label %loop
}'''
        self.assertEqual(self.source_scope(ir)['issued_waves'],1)
    def test_unknown_memory_data_and_known_false_remain_false_without_sampling(self):
        ir='''define void @k(ptr %input, ptr %out) {
entry:
 %v = load i32, ptr %input
 %data = icmp ne i32 %v, 0
 %never = and i1 %data, false
 br i1 %never, label %write, label %exit
write:
 store i32 7, ptr %out, !dbg !3
 br label %exit
exit:
 ret void
}'''
        self.assertEqual(self.source_scope(ir)['issued_waves'],0)
