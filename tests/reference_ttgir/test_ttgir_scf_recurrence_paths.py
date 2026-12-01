"""Structured SSA RAW paths, not any measured operator's winner."""
import unittest

from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference, Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import PrimitiveFixture, blocked, ir


class ScopePathHardware(HardwareInference):
    def plan(self, op):
        if op.opcode == 'math.exp2':
            return Plan(latency=40., demand={'SFU': float(self.p.warps)},
                        lookups=[{'issued_waves': self.p.warps, 'price': {'resource': 'SFU'}}])
        if op.opcode == 'arith.addf':
            return Plan(latency=3., demand={'VALU': float(self.p.warps)},
                        lookups=[{'issued_waves': self.p.warps, 'price': {'resource': 'VALU'}}])
        return super().plan(op)


class StructuredRecurrencePathTests(unittest.TestCase):
    def schedule(self, body, component=False, hardware=ScopePathHardware, warps=1):
        p = Reader(ir(body, blocked(w=warps), warps=warps,
                      args='%a: f32, %b0: f32, %flag: i1')).read()
        s = IRDependencyScheduler(hardware(p, PrimitiveFixture()),
                                  component_scheduling=component).schedule(p.root)
        return p, s

    def loop(self, body, n=3):
        return '''    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %end = arith.constant ''' + str(n) + ''' : i32
    %true = arith.constant true : i1
    %result = scf.for %i = %zero to %end step %one iter_args(%acc = %a) -> (f32) : i32 {
''' + body + '''
    }
    tt.return'''

    def test_if_must_not_erase_carried_raw_path(self):
        body = '''      %x = scf.if %true -> (f32) {
        %next = math.exp2 %acc : f32
        scf.yield %next : f32
      } else {
        scf.yield %acc : f32
      }
      scf.yield %x : f32'''
        for component in (False, True):
            for warps in (1, 4):
                with self.subTest(component=component, warps=warps):
                    _, s = self.schedule(self.loop(body), component=component, warps=warps)
                    self.assertEqual(s.loops[-1]['carried_recurrence'], 40.)
                    self.assertEqual(s.critical, 120.)

    def test_pre_if_raw_depth_survives_component_region(self):
        body = '''      %before = arith.addf %acc, %b0 : f32
      %x = scf.if %true -> (f32) {
        %next = math.exp2 %before : f32
        scf.yield %next : f32
      } else {
        scf.yield %acc : f32
      }
      scf.yield %x : f32'''
        for component in (False, True):
            _, s = self.schedule(self.loop(body), component=component)
            self.assertEqual(s.loops[-1]['carried_recurrence'], 43.)
            self.assertEqual(s.critical, 129.)

    def test_multi_result_if_uses_each_yield_not_whole_branch_tail(self):
        body = '''      %x:2 = scf.if %true -> (f32, f32) {
        %other = math.exp2 %b0 : f32
        scf.yield %acc, %other : f32, f32
      } else {
        scf.yield %acc, %b0 : f32, f32
      }
      %next = arith.addf %x#0, %b0 : f32
      scf.yield %next : f32'''
        _, s = self.schedule(self.loop(body))
        self.assertEqual(s.loops[-1]['carried_recurrence'], 3.)
        self.assertEqual(s.critical, 46.)  # independent SFU issues once per iteration

    def test_inner_loop_has_its_own_recurrence_origin(self):
        body = '''      %x = scf.for %j = %zero to %end step %one iter_args(%inner = %acc) -> (f32) : i32 {
        %next = math.exp2 %acc : f32
        scf.yield %next : f32
      }
      scf.yield %x : f32'''
        _, s = self.schedule(self.loop(body, n=3))
        self.assertEqual(s.loops[0]['carried_recurrence'], 0.)
        self.assertEqual(s.loops[-1]['carried_recurrence'], 42.)
        self.assertEqual(s.critical, 126.)

    def test_nested_true_carried_path_is_not_lost(self):
        body = '''      %x = scf.for %j = %zero to %end step %one iter_args(%inner = %acc) -> (f32) : i32 {
        %next = math.exp2 %inner : f32
        scf.yield %next : f32
      }
      scf.yield %x : f32'''
        for component in (False, True):
            _, s = self.schedule(self.loop(body, n=3), component=component)
            self.assertEqual(s.loops[0]['carried_recurrence'], 40.)
            self.assertEqual(s.loops[-1]['carried_recurrence'], 120.)
            self.assertEqual(s.critical, 360.)

    def test_unknown_if_preserves_the_carried_path_in_either_arm(self):
        body = '''      %x = scf.if %flag -> (f32) {
        %next = math.exp2 %acc : f32
        scf.yield %next : f32
      } else {
        scf.yield %acc : f32
      }
      scf.yield %x : f32'''
        for component in (False, True):
            _, state = self.schedule(self.loop(body), component=component)
            self.assertEqual(state.loops[-1]['carried_recurrence'], 40.)
            self.assertEqual(state.critical, 120.)

    def test_branch_condition_is_a_real_dependency_not_free_control(self):
        body = '''      %take = arith.cmpf ogt, %acc, %b0 : f32
      %x = scf.if %take -> (f32) {
        %next = math.exp2 %acc : f32
        scf.yield %next : f32
      } else {
        scf.yield %acc : f32
      }
      scf.yield %x : f32'''
        _, state = self.schedule(self.loop(body))
        self.assertEqual(state.loops[-1]['carried_recurrence'], 44.)
        self.assertEqual(state.critical, 132.)

    def test_zero_trip_does_not_plan_unexecuted_body(self):
        class NoUnexecutedPlan(ScopePathHardware):
            def plan(self, op):
                if op.opcode == 'math.exp2':
                    raise AssertionError('zero-trip body is unreachable')
                return super().plan(op)
        p, s = self.schedule(self.loop('''      %next = math.exp2 %acc : f32
      scf.yield %next : f32''', n=0), hardware=NoUnexecutedPlan)
        result = next(op for op in p.operations if op.opcode == 'scf.for').results[0]
        self.assertEqual(s.ready[result.uid], 0.)
        self.assertEqual(s.critical, 0.)
        self.assertFalse(s.demand)
        self.assertFalse(s.unknown)
        self.assertEqual(s.loops[-1]['trip_count'], 0)


if __name__ == '__main__':
    unittest.main()
