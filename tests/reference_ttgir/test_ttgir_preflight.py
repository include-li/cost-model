import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.preflight import unbound_root_loop
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

BODY='''    %zero = arith.constant 0 : i32
    %step = arith.constant 1 : i32
    scf.for %iv = %zero to %n step %step : i32 {
      scf.yield
    }
    tt.return'''

class ApplicabilityPreflightTests(unittest.TestCase):
    def test_unbound_root_loop_is_a_source_gap_not_an_execution_budget(self):
        p=Reader(ir(BODY,blocked(),args='%n: i32')).read()
        gap=unbound_root_loop(p,{},(1,))
        self.assertIsNotNone(gap);self.assertTrue(gap['no_iteration_cost_or_timeout_used'])
        scheduled=IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
        self.assertTrue(any(k.startswith('uninstantiated_loop:') for k in scheduled.unknown))

    def test_bound_and_zero_launch_remain_scorable(self):
        p=Reader(ir(BODY,blocked(),args='%n: i32')).read()
        self.assertIsNone(unbound_root_loop(p,{'sizes':{'n':3}},(1,)))
        self.assertIsNone(unbound_root_loop(p,{},(0,)))

    def test_nested_unknown_branch_is_model_unknown_but_known_false_is_skipped(self):
        body=BODY.replace('    scf.for','    scf.if %flag {\n    scf.for').replace('    tt.return','    }\n    tt.return')
        p=Reader(ir(body,blocked(),args='%n: i32, %flag: i1')).read()
        self.assertIsNotNone(unbound_root_loop(p,{},(1,)))
        self.assertIsNone(unbound_root_loop(p,{'sizes':{'flag':0}},(1,)))

class CFGApplicabilityTests(unittest.TestCase):
    def test_only_model_reachable_cycles_reject(self):
        text=ir('''    cf.br ^loop
  ^loop:
    cf.cond_br %flag, ^loop, ^done
  ^done:
    tt.return''',blocked(),args='%flag: i1')
        p=Reader(text).read()
        self.assertEqual(unbound_root_loop(p,{},(1,))['kind'],'unmodeled_reachable_ttgir_cfg_cycle')
        self.assertIsNone(unbound_root_loop(p,{'sizes':{'flag':0}},(1,)))

    def test_tiny_boundary_unknown_cannot_be_dropped_by_a_weight_threshold(self):
        text=ir('''    %pid = tt.get_program_id x : i32
    %zero = arith.constant 0 : i32
    %step = arith.constant 1 : i32
    %at_start = arith.cmpi eq, %pid, %zero : i32
    scf.if %at_start {
      scf.for %iv = %zero to %n step %step : i32 {
        scf.yield
      }
    }
    tt.return''',blocked(),args='%n: i32')
        p=Reader(text).read()
        self.assertIsNotNone(unbound_root_loop(p,{},(4,)))
        proof=unbound_root_loop(p,{},(10**12,))
        self.assertIsNotNone(proof)
        self.assertEqual(proof['domain_weight'],1e-12)


class FirstIterationPreflightTests(unittest.TestCase):
    def program(self, body):
        return Reader(ir(body, blocked(), args='%n: i32, %flag: i1')).read()

    def test_nested_iv_bound_instantiates_before_the_inner_gap(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    scf.for %outer = %zero to %two step %one : i32 {
      %end = arith.addi %n, %outer : i32
      scf.for %inner = %zero to %end step %one : i32 {
        scf.yield
      }
      scf.yield
    }
    tt.return''')
        gap=unbound_root_loop(p,{},(1,))
        self.assertIsNotNone(gap)
        self.assertEqual(gap['exact_first_iteration_frames'][0]['induction'],0)
        self.assertIsNone(unbound_root_loop(p,{'sizes':{'n':3}},(1,)))

    def test_first_frame_zero_trip_and_false_branch_not_rejected(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    scf.for %outer = %zero to %one step %one : i32 {
      %take = arith.cmpi ne, %outer, %zero : i32
      scf.if %take {
        scf.for %inner = %zero to %n step %one : i32 {
          scf.yield
        }
      }
      scf.yield
    }
    tt.return''')
        self.assertIsNone(unbound_root_loop(p,{},(1,)))
        self.assertIsNone(unbound_root_loop(p,{},(0,)))

    def test_finite_loop_results_must_not_be_mistaken_for_initial_values(self):
        p=self.program('''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %two = arith.constant 2 : i32
    %result = scf.for %iv = %zero to %two step %one iter_args(%value = %one) -> (i32) {
      %next = arith.addi %value, %one : i32
      scf.yield %next : i32
    }
    scf.for %outer = %zero to %result step %one : i32 {
      scf.for %inner = %zero to %n step %one : i32 {
        scf.yield
      }
      scf.yield
    }
    tt.return''')
        self.assertIsNone(unbound_root_loop(p,{},(1,)))
