"""LLVM atomic address/EXEC semantics, independent of operator outcomes."""
import unittest
from cost_model_mix.models.isa_reference.geometry import LaneAnalyzer,analyze_memory,Expr

class AtomicLaneGeometryTests(unittest.TestCase):
 def test_known_mask_and_full_wave_contention_are_static_facts(self):
  ir='''define void @k(ptr addrspace(3) %hist) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %live = icmp ult i32 %tid, 64
 br i1 %live, label %update, label %exit
update:
 %bin = and i32 %tid, 15
 %ptr = getelementptr i32, ptr addrspace(3) %hist, i32 %bin
 %old = atomicrmw add ptr addrspace(3) %ptr, i32 1 monotonic
 %used = add i32 %old, 1
 br label %exit
exit:
 ret void
}'''
  rows=analyze_memory(ir,2);self.assertEqual(len(rows),1);row=rows[0]
  self.assertEqual(row['kind'],'lds_atomic');self.assertEqual(row['width'],4);self.assertTrue(row['returns_value'])
  self.assertEqual([w['active_lanes'] for w in row['waves']],[64,0]);self.assertEqual(row['issued_waves'],1)
  self.assertEqual(row['known_atomic_unique_addresses_per_wave'],[16,None])
 def test_atomic_old_values_are_not_a_pure_broadcast(self):
  ir='''define void @k(ptr addrspace(3) %p) {
entry:
 %old = atomicrmw add ptr addrspace(3) %p, i32 1 monotonic
 %used = add i32 %old, 1
 ret void
}'''
  analyzer=LaneAnalyzer(ir,1);analyzer.run()
  self.assertEqual(len({v.key() for v in analyzer.values['%old']}),64)
  self.assertTrue(all(v.known() is None for v in analyzer.values['%old']))
 def test_unused_return_and_global_space_are_not_local_return_scene(self):
  ir='''define void @k(ptr addrspace(1) %p) {
entry:
 %dead = atomicrmw volatile add ptr addrspace(1) %p, i32 1 monotonic
 ret void
}'''
  rows=analyze_memory(ir,1);self.assertEqual(rows[0]['kind'],'atomic');self.assertFalse(rows[0]['returns_value'])
 def test_loaded_addresses_do_not_prove_uniform_or_distinct_buckets(self):
  ir='''define void @k(ptr %indices, ptr addrspace(3) %hist) {
entry:
 %tid = call i32 @llvm.amdgcn.workitem.id.x()
 %input = getelementptr i32, ptr %indices, i32 %tid
 %bin = load i32, ptr %input
 %ptr = getelementptr i32, ptr addrspace(3) %hist, i32 %bin
 %old = atomicrmw add ptr addrspace(3) %ptr, i32 1 monotonic
 ret void
}'''
  row=analyze_memory(ir,1)[-1]
  self.assertEqual(row['known_atomic_unique_addresses_per_wave'],[None])
 def test_rmw_invalidates_a_cached_pre_update_constant(self):
  ir='''define void @k(ptr addrspace(3) %p) {
entry:
 store i32 0, ptr addrspace(3) %p
 %old = atomicrmw add ptr addrspace(3) %p, i32 1 monotonic
 %after = load i32, ptr addrspace(3) %p
 ret void
}'''
  analyzer=LaneAnalyzer(ir,1);analyzer.run();self.assertTrue(all(v.known() is None for v in analyzer.values['%after']))
 def test_dead_atomic_statement_still_has_a_write_access(self):
  ir='''define void @k(ptr addrspace(3) %p) {
entry:
 atomicrmw add ptr addrspace(3) %p, i32 1 monotonic
 ret void
}'''
  row=analyze_memory(ir,1)[0];self.assertEqual(row['atomic_operation'],'add');self.assertFalse(row['returns_value'])

class ConstantSharedPointerTests(unittest.TestCase):
 def test_atomic_constant_gep_is_an_actual_known_shared_address(self):
  ir='''define void @k() {
entry:
 %old = atomicrmw add ptr addrspace(3) getelementptr (i8, ptr addrspace(3) @global_smem, i32 24880), i32 1 syncscope("workgroup") monotonic, align 4
 %used = add i32 %old, 1
 ret void
}'''
  row=analyze_memory(ir,1)[0]
  self.assertEqual(row['base'],'@global_smem');self.assertEqual(row['kind'],'lds_atomic');self.assertEqual(row['known_atomic_unique_addresses_per_wave'],[1]);self.assertTrue(row['returns_value'])
 def test_constant_gep_load_store_have_the_same_real_address_identity(self):
  ir='''define void @k() {
entry:
 store i32 7, ptr addrspace(3) getelementptr (i8, ptr addrspace(3) @global_smem, i32 16), align 4
 %got = load i32, ptr addrspace(3) getelementptr (i8, ptr addrspace(3) @global_smem, i32 16), align 4
 ret void
}'''
  analyzer=LaneAnalyzer(ir,1);rows=analyzer.run();self.assertEqual(len(rows),2);self.assertEqual(rows[0].base,rows[1].base)
  self.assertTrue(all(v.known()==7 for v in analyzer.values['%got']))
