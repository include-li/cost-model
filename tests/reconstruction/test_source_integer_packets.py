"""One GFX9 packet costs one issue, but not if the high word escapes."""
from types import SimpleNamespace as NS
import unittest

from cost_model_ttgir.core.source_integer_packets import low_word_users, prove_integer_packets
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader, Evaluator
from cost_model_ttgir.models.ttgir.ttgir_demand import ElementDemand


_IR = '''
#b = #ttg.blocked<{sizePerThread = [1], threadsPerWarp = [64], warpsPerCTA = [1], order = [0]}>
module attributes {"ttg.num-warps" = 1 : i32, "ttg.threads-per-warp" = 64 : i32} {
  tt.func public @k(%wide: i64, %wide2: i64) {
    %row = tt.make_range {end = 64 : i32, start = 0 : i32} : tensor<64xi32, #b>
    %lane = arith.extui %row : tensor<64xi32, #b> to tensor<64xi64, #b>
    %bias = tt.splat %wide : i64 -> tensor<64xi64, #b>
    %t = arith.addi %bias, %lane : tensor<64xi64, #b>
    %ans = arith.addi %t, %lane : tensor<64xi64, #b>
    %low = arith.trunci %ans : tensor<64xi64, #b> to tensor<64xi32, #b>
    PLACEHOLDER
    tt.return
  }
}
'''


def hardware(extra=''):
    p = Reader(_IR.replace('PLACEHOLDER', extra)).read()
    symbolic = Evaluator(p, symbolic_runtime=True)
    def primitive(key, kind, count, waves, notes=''):
        return Plan(latency=4., demand={'VALU': 4.}, issue_demand={'VALU': 4.}, wave_demand={('VALU',0):4.},
                    lookups=[{'issued_waves': waves, 'inferred_instructions_per_wave': count, 'primitive': key}])
    return NS(p=p, symbolic=symbolic, demand=ElementDemand(p, symbolic), primitive=primitive,
              layout=lambda t:p.layouts.linear(t.shape,t.layout), plan=lambda op:primitive('v_add_u32','valu',1,1))


def outputs(hw):
    return {v.name.lstrip('%'):op.uid for op in hw.p.operations for v in op.results}


class SourceIntegerPacketsTests(unittest.TestCase):
    def test_lowering_keeps_all_data_operands_and_pays_a_single_add3(self):
        hw = hardware()
        result = prove_integer_packets(hw)
        sites = outputs(hw)
        self.assertEqual(result.absorbed, {sites['t']})
        self.assertEqual(result.selected[sites['ans']].lookups[0]['primitive'], 'v_add3_u32')
        t, = (op for op in hw.p.operations if op.uid == sites['t'])
        self.assertEqual(len(t.operands), 2)
        self.assertFalse(result.plan(t, hw.plan(t)).demand)

    def test_wide_comparison_prevents_narrowing(self):
        hw = hardware('%bad = arith.cmpi sge, %ans, %lane : tensor<64xi64, #b>')
        self.assertFalse(prove_integer_packets(hw).selected)
        names = {v.name.lstrip('%') for op in hw.p.operations for v in op.results
                 if v.uid in low_word_users(hw.p, hw.demand.users)}
        self.assertNotIn('ans', names)
        self.assertNotIn('t', names)

    def test_second_uniform_noninline_operand_keeps_two_issues(self):
        hw = hardware()
        s = _IR.replace('%ans = arith.addi %t, %lane',
                        '%bias2 = tt.splat %wide2 : i64 -> tensor<64xi64, #b>\n    %ans = arith.addi %t, %bias2')
        hw.p = Reader(s.replace('PLACEHOLDER','')).read()
        hw.symbolic = Evaluator(hw.p, symbolic_runtime=True)
        hw.demand = ElementDemand(hw.p, hw.symbolic)
        hw.layout = lambda t:hw.p.layouts.linear(t.shape,t.layout)
        self.assertFalse(prove_integer_packets(hw).selected)

    def test_integer_cast_is_subregister_only_when_its_high_word_is_unobservable(self):
        for extra in ('', '%bad = arith.cmpi sge, %ans, %lane : tensor<64xi64, #b>'):
            with self.subTest(high_comparison=bool(extra)):
                hw = hardware(extra)
                result = prove_integer_packets(hw)
                op = {op.results[0].name.lstrip('%'): op for op in hw.p.operations if op.results}
                for key, eliminates in (('lane', not extra), ('low', True)):
                    cast = op[key]
                    plan = result.plan(cast, hw.plan(cast))
                    if eliminates:
                        self.assertEqual(plan.integer_alias, cast.operands[0].uid)
                        self.assertFalse(plan.demand)
                    else:
                        self.assertIsNone(plan.integer_alias)
                        self.assertTrue(plan.demand)
