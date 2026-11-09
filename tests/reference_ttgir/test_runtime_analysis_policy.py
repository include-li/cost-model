import unittest
from unittest import mock
from cost_model_mix.analysis_policy import DEFAULT_POLICY,validate_policy
from cost_model_mix.models.ttgir.ttgir_ir import Reader,Evaluator
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_mix.models.ttgir.ttgir_model import IRDependencyScheduler
from cost_model_mix.models.ttgir.runtime_facts import RuntimeFacts
from cost_model_mix.models.ttgir.mask_templates import support
from test_ttgir_hardware import ir,blocked,PrimitiveFixture
from test_ttgir_finite_loops import example


class RuntimeEstimateTests(unittest.TestCase):
    def program(self,body,args='%p: !tt.ptr<i32>, %n: i32'):
        p=Reader(ir(body,blocked(),args=args)).read();p.analysis_policy=dict(DEFAULT_POLICY)
        return p

    def test_runtime_loop_scale_uses_explicit_cap(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %cap = arith.constant 64 : i32
    %loaded = tt.load %p : !tt.ptr<i32>
    %end = arith.minsi %loaded, %cap : i32
    scf.for %iv = %zero to %end step %one : i32 {
      scf.yield
    }
    tt.return''')
        e=Evaluator(p,{'n':1024});loop=next(o for o in p.operations if o.opcode=='scf.for')
        self.assertIsNone(e.loop_count(loop)[0])
        p.iteration_permissions={loop.uid:{'both_layers_unknown':True,'ttgir_iteration_count_known':False,'isa_iteration_count_known':False}}
        count,proof=e.loop_count(loop)
        self.assertEqual(count,32);self.assertEqual(proof['bound_interval'],[0,64]);self.assertTrue(proof['runtime_estimate'])

    def test_missing_entry_scalar_is_not_runtime_payload(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %iv = %zero to %n step %one : i32 {
      scf.yield
    }
    tt.return''')
        e=Evaluator(p,{'other':1024});loop=next(o for o in p.operations if o.opcode=='scf.for')
        self.assertIsNone(e.loop_count(loop)[0])
        self.assertEqual(Evaluator(p,{'n':73}).loop_count(loop)[0],73)

    def test_runtime_remainder_does_not_expand_to_whole_input_extent(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %chunk = arith.constant 64 : i32
    %loaded = tt.load %p : !tt.ptr<i32>
    %full = arith.divsi %loaded, %chunk : i32
    %used = arith.muli %full, %chunk : i32
    %end = arith.subi %loaded, %used : i32
    scf.for %iv = %zero to %end step %one : i32 {
      scf.yield
    }
    tt.return''')
        loop=next(o for o in p.operations if o.opcode=='scf.for')
        p.iteration_permissions={loop.uid:{'both_layers_unknown':True,'ttgir_iteration_count_known':False,'isa_iteration_count_known':False}}
        _,proof=Evaluator(p,{'n':65536}).loop_count(loop)
        self.assertEqual(proof['bound_interval'],[0,63])

    def test_alignment_padding_keeps_signed_tail_within_one_chunk(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %padding = arith.constant 3 : i32
    %chunk = arith.constant 64 : i32
    %loaded = tt.load %p : !tt.ptr<i32>
    %length = arith.subi %loaded, %padding : i32
    %full = arith.divsi %length, %chunk : i32
    %used = arith.muli %full, %chunk : i32
    %end = arith.subi %length, %used : i32
    scf.for %iv = %zero to %end step %one : i32 {
      scf.yield
    }
    tt.return''')
        loop=next(op for op in p.operations if op.opcode=='scf.for')
        p.iteration_permissions={loop.uid:{'both_layers_unknown':True,'ttgir_iteration_count_known':False,'isa_iteration_count_known':False}}
        count,proof=Evaluator(p,{'n':65536}).loop_count(loop)
        self.assertEqual(proof['bound_interval'],[0,63]);self.assertLessEqual(count,63)

    def test_large_boundary_change_declines_stationary_summary(self):
        p=example(count=16,limit=8);p.analysis_policy=dict(DEFAULT_POLICY)
        s=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        self.assertEqual(s.demand['VMEM'],8)
        self.assertFalse(s.loops[-1]['exact_values_and_epochs_replayed'])
        self.assertEqual(sum(row['class_cardinality'] for row in s.loops[-1]['finite_iteration_profiles']),16)

    def test_uniform_long_loop_keeps_trip_count_with_summary_evidence(self):
        p=example(count=64,limit=128);p.analysis_policy=dict(DEFAULT_POLICY)
        s=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        self.assertEqual(s.demand['VMEM'],64)
        self.assertEqual(s.loops[-1]['trip_count'],64)
        self.assertFalse(s.loops[-1]['exact_values_and_epochs_replayed'])
        self.assertEqual(len(s.loops[-1]['finite_iteration_profiles']),3)

    def test_policy_rejects_empirical_probability_and_sampling_tolerances(self):
        for field,value in [('unknown_predicate_probability',0.5),('loop_cost_tolerance',0.02),('loop_exact_iterations',3)]:
            with self.assertRaises(ValueError):validate_policy({field:value})

    def test_structured_tensor_if_does_not_build_an_unused_alu_plan(self):
        p=self.program('''    %result = scf.if %flag -> (tensor<64xi32, #b>) {
      %a = arith.constant dense<1> : tensor<64xi32, #b>
      scf.yield %a : tensor<64xi32, #b>
    } else {
      %b = arith.constant dense<0> : tensor<64xi32, #b>
      scf.yield %b : tensor<64xi32, #b>
    }
    tt.return''',args='%flag: i1')
        h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'flag':0}})
        with mock.patch.object(h,'arithmetic',side_effect=AssertionError('Structured control is not an ALU')):
            s=IRDependencyScheduler(h).schedule(p.root)
        self.assertFalse(s.unknown)


class RuntimeMaskTests(unittest.TestCase):
    def test_broadcast_data_mask_retains_correlation_and_known_exclusions(self):
        p=Reader(ir('''    %zero = arith.constant 0 : i32
    %limit = arith.constant dense<32> : tensor<64xi32, #b>
    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %gate = tt.load %flag : !tt.ptr<i32>
    %on = arith.cmpi ne, %gate, %zero : i32
    %broadcast = tt.splat %on : i1 -> tensor<64xi1, #b>
    %valid = arith.cmpi slt, %r, %limit : tensor<64xi32, #b>
    %mask = arith.andi %broadcast, %valid : tensor<64xi1, #b>
    %x = hcug.buffer_load %p[%r], %mask : tensor<64xbf16, #b>
    tt.return''',blocked(),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %flag: !tt.ptr<i32>')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture());h.runtime_facts=RuntimeFacts()
        mask=next(v for v in p.values.values() if v.name=='%mask')
        self.assertEqual(support(h,mask,(4,)),1.)
        self.assertEqual(support(h,mask,(40,)),0.)
        plan=h.plan(next(o for o in p.operations if o.opcode=='hcug.buffer_load'))
        geometry=plan.geometry[0]
        self.assertEqual(geometry['waves'][0]['active_lanes'],32.)
        self.assertEqual(geometry['waves'][0]['lines'],1.)
        self.assertTrue(geometry['runtime_mask_bound']['SSA_equality_and_complements_retained'])
        self.assertFalse(geometry['runtime_mask_bound']['probability_assumed'])

    def test_unknown_formal_predicate_does_not_receive_a_data_prior(self):
        p=Reader(ir('''    %x = tt.load %p, %flag : !tt.ptr<bf16>
    tt.return''',blocked(),args='%p: !tt.ptr<bf16>, %flag: i1')).read()
        p.analysis_policy=dict(DEFAULT_POLICY);h=HardwareInference(p,PrimitiveFixture())
        flag=next(v for v in p.values.values() if v.name=='%flag')
        self.assertIsNone(support(h,flag,()))
