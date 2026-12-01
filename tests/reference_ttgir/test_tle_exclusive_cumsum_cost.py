import unittest
from unittest import mock
from dataclasses import asdict
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import ir,blocked,PrimitiveFixture
from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.execution import execution_scope


class TLEExclusiveCumsumCost(unittest.TestCase):
    def test_cumsum_type_reuse_preserves_reverse_path_and_barriers(self):
        text=ir('''    %input = arith.constant dense<1> : tensor<64xi32, #b>
    %first, %t0 = tle.exclusive_cumsum %input {axis = 0 : i32, reverse = false} : tensor<64xi32, #b> -> tensor<64xi32, #b>, i32
    %second, %t1 = tle.exclusive_cumsum %input {axis = 0 : i32, reverse = false} : tensor<64xi32, #b> -> tensor<64xi32, #b>, i32
    %reverse, %t2 = tle.exclusive_cumsum %input {axis = 0 : i32, reverse = true} : tensor<64xi32, #b> -> tensor<64xi32, #b>, i32
    tt.return''',blocked())
        p=Reader(text).read();p.analysis_policy=dict(DEFAULT_POLICY)
        h=HardwareInference(p,PrimitiveFixture());h.mechanism_facts={}
        operations=[op for op in p.operations if op.opcode=='tle.exclusive_cumsum']
        with execution_scope('fast'):
            first=h.plan(operations[0])
            with mock.patch('cost_model_ttgir.models.ttgir.ttgir_cumsum.exclusive_cumsum',side_effect=AssertionError('same cumsum mechanism rebuilt')):
                second=h.plan(operations[1])
            reverse=h.plan(operations[2])
        self.assertEqual(asdict(first),asdict(second))
        self.assertEqual(first.barriers,2);self.assertEqual(reverse.barriers,4)
        self.assertNotEqual(first.geometry[-1]['lowering_path'],reverse.geometry[-1]['lowering_path'])

    def plan(self,n,warps=1,reverse=False):
        text=ir('''    %input = arith.constant dense<1> : tensor<'''+str(n)+'''xi32, #b>
    %prefix, %total = tle.exclusive_cumsum %input {axis = 0 : i32, reverse = '''+str(reverse).lower()+'''} : tensor<'''+str(n)+'''xi32, #b> -> tensor<'''+str(n)+'''xi32, #b>, i32
    tt.return''',blocked(1,warps),warps)
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture())
        return h.plan(next(op for op in p.operations if op.opcode=='tle.exclusive_cumsum'))

    def test_distinguishes_full_ordered_and_serial_source_paths(self):
        for n,warps,path,barriers in [(64,1,'full-CTA register input',2),(32,1,'ordered-CTA shared input',4),(512,16,'ordered-CTA shared input',4),(128,1,'thread-0 serial shared scan',2)]:
            p=self.plan(n,warps)
            self.assertFalse(p.unknown)
            self.assertEqual(p.geometry[-1]['lowering_path'],path)
            self.assertEqual(p.barriers,barriers)
            self.assertEqual(p.scratch_bytes,(n+warps+1)*4)
            self.assertGreater(p.demand['LGKM'],0)
            self.assertGreater(p.latency,0)

    def test_reverse_uses_logical_index_scratch_path(self):
        p=self.plan(64,reverse=True)
        self.assertEqual(p.geometry[-1]['lowering_path'],'ordered-CTA shared input')
        self.assertEqual(p.barriers,4)
        self.assertTrue(any('reverse logical index' in row.get('notes','') for row in p.lookups))

    def test_explicit_shared_barrier_publishes_without_duplicate_implicit_barrier(self):
        layouts=blocked(1,2)+'\n#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>\n#smem = #ttg.shared_memory'
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %value = arith.constant 1 : i32
    %allocation = ttg.local_alloc : () -> !ttg.memdesc<1xi32, #s, #smem, mutable>
    %pointer = "tle.local_pointers"(%allocation, %zero) : (!ttg.memdesc<1xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    tt.store %pointer, %value : !tt.ptr<i32, 3>
    gpu.barrier
    %loaded = tt.load %pointer : !tt.ptr<i32, 3>
    tt.return''',layouts,2)).read()
        s=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        barriers=[row for row in s.lookups if row['primitive']=='s_barrier']
        self.assertEqual(len(barriers),1)
        self.assertGreaterEqual(s.critical,52)

    def test_barrier_only_implicit_yield_loop_keeps_every_publication(self):
        from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant 8 : i32
    scf.for %iv = %zero to %end step %one : i32 {
      gpu.barrier
    }
    tt.return''',blocked())).read()
        p.analysis_policy=dict(DEFAULT_POLICY)
        s=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        self.assertEqual(s.critical,8*12)
        self.assertFalse(s.loops[-1]['exact_values_and_epochs_replayed'])
