"""Keep Boolean and SGPR rewrites within source-proved use chains."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.source_scalar_controls import prove_scalar_controls
from cost_model_ttgir.models.ttgir.ttgir_demand import ElementDemand
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, Reader


PRELUDE = '''#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory
module attributes {"ttg.num-warps" = 4 : i32, ttg.target = "hip:gfx936"} {
  tt.func public @kernel(%out: !tt.ptr<i32>) {
    %smem = ttg.local_alloc : () -> !ttg.memdesc<8xi32, #s, #smem, mutable>
    %zero = arith.constant 0 : i32
    %one = arith.constant 1 : i32
    %a = arith.constant 5 : i32
    %b = arith.constant 13 : i32
    %p = "tle.local_pointers"(%smem, %zero) : (!ttg.memdesc<8xi32, #s, #smem, mutable>, i32) -> !tt.ptr<i32, 3>
    %value = tt.load %p : !tt.ptr<i32, 3>
    %cond = arith.cmpi sge, %value, %a : i32
'''


class ScalarControls(unittest.TestCase):
    def prove(self, body):
        program = Reader(PRELUDE + body + '\n    tt.return\n  }\n}\n').read()
        symbolic = Evaluator(program, {}, symbolic_runtime=True)
        hw = SimpleNamespace(p=program, symbolic=symbolic, demand=ElementDemand(program, symbolic),
                             scalar_uniform=lambda v: False)
        ops = {result.name.lstrip('%'): op for op in program.operations for result in op.results}
        return hw, ops, prove_scalar_controls(hw)

    def test_zero_one_chain_needs_no_integer_payload_until_it_escapes(self):
        body = '''    %bit = arith.extui %cond : i1 to i32
    %carry = arith.select %cond, %one, %bit : i32
    %test = arith.cmpi eq, %carry, %zero : i32
'''
        _, ops, control = self.prove(body)
        self.assertEqual(control.masks[ops['bit'].uid], '')
        self.assertEqual(control.masks[ops['carry'].uid], 's_or_b64')
        self.assertEqual(control.masks[ops['test'].uid], 's_not_b64')
        _, _, escaped = self.prove(body + '    tt.store %out, %carry : !tt.ptr<i32>\n')
        self.assertEqual(escaped.masks, {})

    def test_only_uniform_predicate_select_with_proved_scalar_data_arms(self):
        body = '''    %x = arith.select %cond, %a, %b : i32
    %y = arith.select %cond, %x, %b : i32
    tt.store %out, %y : !tt.ptr<i32>
    %from_load = arith.select %cond, %value, %b : i32
'''
        hw, ops, control = self.prove(body)
        self.assertEqual(control.selects, {ops['x'].uid: False, ops['y'].uid: True})
        hw.primitive = lambda key, kind, **_: Plan(latency=1., demand={kind.upper(): 1.}, lookups=[{'primitive': key}])
        source = Plan(latency=4., demand={'VALU': 4.})
        self.assertEqual(control.plan(hw, ops['x'], source).demand, {'SALU': 2.})
        self.assertEqual([p.demand for p in control.plan(hw, ops['y'], source).ordered_phases],
                         [{'SALU': 2.}, {'VALU': 1.}])
        self.assertIs(control.plan(hw, ops['from_load'], source), source)
