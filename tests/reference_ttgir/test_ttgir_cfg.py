import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import PrimitiveFixture,ir,blocked


class TTGIRCFGTests(unittest.TestCase):
    def run_ir(self,body,sizes=None):
        p=Reader(ir(body,blocked(),args='%p: !tt.ptr<bf16>, %out: !tt.ptr<bf16>, %n: i32')).read()
        hw=HardwareInference(p,PrimitiveFixture(),{'sizes':sizes or {}})
        return IRDependencyScheduler(hw).schedule(p.root)

    def test_known_branch_does_not_execute_early_return_block(self):
        body='''    %zero = arith.constant 0 : i32
    %pred = arith.cmpi sgt, %n, %zero : i32
    cf.cond_br %pred, ^bb1, ^bb2
  ^bb1:
    %c = arith.constant 1.0 : f32
    %x = math.exp2 %c : f32
    tt.return
  ^bb2:
    tt.return'''
        quiet=self.run_ir(body,{'n':0}); active=self.run_ir(body,{'n':1})
        self.assertNotIn('SFU',quiet.demand)
        self.assertIn('SFU',active.demand)
        self.assertEqual(quiet.geometry[-1]['discarded_unreachable_blocks'],['^bb1'])

    def test_unknown_alternatives_use_max_not_sum(self):
        body='''    %zero = arith.constant 0 : i32
    %c = arith.constant 1.0 : f32
    %pred = arith.cmpi sgt, %n, %zero : i32
    cf.cond_br %pred, ^bb1, ^bb2
  ^bb1:
    %x = math.exp2 %c : f32
    tt.return
  ^bb2:
    %y = math.exp2 %c : f32
    tt.return'''
        result=self.run_ir(body)
        self.assertEqual(result.demand['SFU'],1.)

    def test_ssa_ready_crosses_basic_block_boundary(self):
        body='''    %x = tt.load %p : !tt.ptr<bf16>
    cf.br ^bb1
  ^bb1:
    %y = arith.extf %x : bf16 -> f32
    %z = math.exp2 %y : f32
    tt.return'''
        result=self.run_ir(body)
        # Dependent conversion/SFU cannot start before the incoming load.
        self.assertGreaterEqual(result.critical,108.)

    def test_reachable_unstructured_cycle_is_not_counted_once(self):
        body='''    cf.br ^bb1
  ^bb1:
    cf.br ^bb1'''
        result=self.run_ir(body)
        self.assertIn('unmodeled_reachable_ttgir_cfg_cycle',result.unknown)

    def test_dead_cycle_does_not_block_live_exit(self):
        body='''    %false = arith.constant false : i1
    cf.cond_br %false, ^bb1, ^bb2
  ^bb1:
    cf.br ^bb1
  ^bb2:
    tt.return'''
        result=self.run_ir(body)
        self.assertEqual(result.unknown,{})

if __name__=='__main__':unittest.main()

class ResourceClockBoundTests(unittest.TestCase):
    def scheduled(self,waves):
        from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
        from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
        from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
        from test_ttgir_hardware import PrimitiveFixture,ir,blocked
        # Independent loads share an issue engine; a final load must wait for
        # prior wave requests to issue even though no SSA RAW edge exists.
        body='''    %c0 = arith.constant 0 : i32
    %c1 = arith.constant 1 : i32
    %a = hcug.buffer_load %p[%c0] : i32
    %b0 = hcug.buffer_load %p[%c1] : i32
    tt.return'''
        p=Reader(ir(body,blocked(1,waves),warps=waves,args='%p: !tt.ptr<i32> {tt.divisibility = 16 : i32}')).read()
        return IRDependencyScheduler(HardwareInference(p,PrimitiveFixture())).schedule(p.root)
    def test_eight_waves_are_not_eight_issue_engines(self):
        four=self.scheduled(4);eight=self.scheduled(8)
        self.assertGreater(eight.critical,four.critical)
        self.assertGreaterEqual(eight.issue_clock['VMEM'],eight.demand['VMEM']/4)
    def test_single_wave_preserves_dependent_latency(self):
        one=self.scheduled(1)
        self.assertGreaterEqual(one.critical,100.)
