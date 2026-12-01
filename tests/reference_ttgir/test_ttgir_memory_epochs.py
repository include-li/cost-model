import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler,Schedule
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class SharedVisibilityEpochTests(unittest.TestCase):
    def run_example(self,second_write=False):
        layouts=blocked(1,4)+'''\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        body='''    %alloc = ttg.local_alloc : () -> !ttg.memdesc<16xi32, #s, #smem, mutable>
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %p0 = "tle.local_pointers"(%alloc, %zero) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %p1 = "tle.local_pointers"(%alloc, %one) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    tt.store %p0, %one : !tt.ptr<i32, 3>
    %a = tt.load %p0 : !tt.ptr<i32, 3>
'''
        if second_write:body+='    tt.store %p1, %one : !tt.ptr<i32, 3>\n'
        body+='''    %b0 = tt.load %p1 : !tt.ptr<i32, 3>
    tt.return'''
        p=Reader(ir(body,layouts,warps=4)).read();h=HardwareInference(p,PrimitiveFixture())
        return IRDependencyScheduler(h).schedule(p.root)
    def test_one_epoch_is_published_once_for_multiple_reads(self):
        s=self.run_example(False);barriers=[row for row in s.lookups if row.get('primitive')=='s_barrier']
        self.assertEqual(len(barriers),1)
        self.assertEqual(len(s.memory_visible),1)
    def test_new_write_requires_new_publication(self):
        s=self.run_example(True);barriers=[row for row in s.lookups if row.get('primitive')=='s_barrier']
        self.assertEqual(len(barriers),2)
    def test_visibility_is_intersection_at_unknown_branch_join(self):
        a=Schedule(memory_visible={'x':1,'y':2});b=Schedule(memory_visible={'x':1,'y':3,'z':4})
        joined=IRDependencyScheduler.merge_states([a,b])
        self.assertEqual(joined.memory_visible,{'x':1})
    def test_unpublished_path_prevents_cancelling_fence(self):
        joined=IRDependencyScheduler.merge_states([Schedule(memory_visible={'x':1}),Schedule()])
        self.assertEqual(joined.memory_visible,{})
if __name__=='__main__':unittest.main()

class AtomicInitializationPublicationTests(unittest.TestCase):
    def test_independent_atomics_do_not_add_cta_fence_per_rmw(self):
        layouts=blocked(1,4)+'''\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        body='''    %alloc = ttg.local_alloc : () -> !ttg.memdesc<16xi32, #s, #smem, mutable>
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %ptr = "tle.local_pointers"(%alloc, %zero) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    tt.store %ptr, %zero : !tt.ptr<i32, 3>
    %a = tt.atomic_rmw add, relaxed, cta, %ptr, %one : (!tt.ptr<i32, 3>, i32) -> i32
    %b0 = tt.atomic_rmw add, relaxed, cta, %ptr, %one : (!tt.ptr<i32, 3>, i32) -> i32
    %x = tt.load %ptr : !tt.ptr<i32, 3>
    tt.return'''
        p=Reader(ir(body,layouts,warps=4)).read();h=HardwareInference(p,PrimitiveFixture());s=IRDependencyScheduler(h).schedule(p.root)
        barriers=[row for row in s.lookups if row.get('primitive')=='s_barrier']
        # Publish initialization once and publish final atomic writes once;
        # do not fence between independent atomic RMWs.
        self.assertEqual(len(barriers),2)
        self.assertTrue(s.memory_fence_ready)
    def test_visibility_join_retains_latest_fence_completion(self):
        a=Schedule(memory_visible={'x':2},memory_fence_ready={'x':12.})
        b=Schedule(memory_visible={'x':2},memory_fence_ready={'x':20.})
        s=IRDependencyScheduler.merge_states([a,b])
        self.assertEqual(s.memory_fence_ready,{'x':20.})

class StructuredMemoryEffectTests(unittest.TestCase):
    def example(self,count=2,conditional=False):
        layouts=blocked(1,4)+'''\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        body='''    %alloc = ttg.local_alloc : () -> !ttg.memdesc<16xi32, #s, #smem, mutable>
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %count = arith.constant '''+str(count)+''' : i32
    %ptr = "tle.local_pointers"(%alloc, %zero) : (!ttg.memdesc<16xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
'''
        if conditional:
            body+='''    %true = arith.constant true : i1
    scf.if %true {
      tt.store %ptr, %one : !tt.ptr<i32, 3>
    }
'''
        else:
            body+='''    scf.for %i = %zero to %count step %one : i32 {
      tt.store %ptr, %one : !tt.ptr<i32, 3>
      scf.yield
    }
'''
        body+='''    %x = tt.load %ptr : !tt.ptr<i32, 3>
    tt.return'''
        p=Reader(ir(body,layouts,warps=4)).read();h=HardwareInference(p,PrimitiveFixture())
        return IRDependencyScheduler(h).schedule(p.root)
    def test_loop_writes_are_visible_to_later_read_dependency(self):
        s=self.example();self.assertTrue(s.memory_store)
        barriers=[row for row in s.lookups if row.get('primitive')=='s_barrier']
        self.assertEqual(len(barriers),1)
    def test_zero_iteration_loop_has_no_memory_write_epoch(self):
        s=self.example(0);self.assertEqual(s.memory_store,{})
        self.assertFalse(any(row.get('primitive')=='s_barrier' for row in s.lookups))
    def test_selected_if_write_is_not_lost_at_region_boundary(self):
        s=self.example(conditional=True);self.assertTrue(s.memory_store)
        self.assertTrue(any(row.get('primitive')=='s_barrier' for row in s.lookups))
