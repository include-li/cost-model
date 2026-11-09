"""Source circuit and arithmetic-permission invariants; no timing labels."""
from collections import Counter
import unittest

from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_lowering import ieee_fdiv32
from test_ttgir_hardware import PrimitiveFixture,blocked,ir


class IEEEDivisionContract(unittest.TestCase):
    def hardware(self):
        return HardwareInference(Reader(ir('    tt.return',blocked())).read(),PrimitiveFixture())

    def test_strict_division_retains_scaling_and_exception_fixup(self):
        plan=ieee_fdiv32(self.hardware(),1,1)
        keys=Counter(r['primitive'] for r in plan.lookups)
        self.assertEqual(keys['v_div_scale_f32'],2)
        self.assertEqual(keys['v_div_fixup_f32'],1)
        self.assertEqual(keys['v_div_fmas_f32'],1)
        self.assertEqual(keys['v_fma_f32'],5)
        self.assertGreater(plan.component_latency,0)
        self.assertGreater(plan.temporary_registers[0],0)
        nodes=plan.geometry[0]['circuit']
        for node in nodes:
            self.assertTrue(all(parent<node['node'] for parent in node['depends_on']))

    def test_independent_numerators_pay_their_own_scaled_division_work(self):
        hw=self.hardware();one=ieee_fdiv32(hw,1,2);many=ieee_fdiv32(hw,8,2)
        for family,work in one.demand.items():self.assertAlmostEqual(many.demand[family],8*work)
        self.assertEqual(one.component_latency,many.component_latency)
        self.assertLess(many.latency,8*one.latency)

    def test_reciprocal_permission_is_parsed_and_not_assumed(self):
        for flags,strict in [('',True),(' fastmath<afn>',True),(' fastmath<arcp>',False)]:
            p=Reader(ir('''    %y = arith.divf %a, %b0'''+flags+''' : f32
    tt.store %out, %y : !tt.ptr<f32>
    tt.return''',blocked(),args='%a: f32, %b0: f32, %out: !tt.ptr<f32>')).read()
            hw=HardwareInference(p,PrimitiveFixture());plan=hw.plan(next(o for o in p.operations if o.opcode=='arith.divf'))
            self.assertEqual(any(r['primitive']=='v_div_fixup_f32' for r in plan.lookups),strict)
