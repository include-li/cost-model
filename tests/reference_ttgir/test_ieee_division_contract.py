"""Source circuit and arithmetic-permission invariants; no timing labels."""
from collections import Counter
from types import SimpleNamespace
import unittest

from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_lowering import ieee_fdiv32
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

    def test_single_component_exposes_only_priced_family_transitions(self):
        class CalibratedPorts(PrimitiveFixture):
            contract = SimpleNamespace(simd_per_cu=4)

            def price(self, inst, **kwargs):
                port = 'SFU' if inst.opcode == 'v_rcp_f32' else 'VALU'
                return Price(12 if port == 'SFU' else 4, 4, port, 'test phase')

        hw = HardwareInference(Reader(ir('    tt.return', blocked(w=8), warps=8)).read(), CalibratedPorts())
        plan = ieee_fdiv32(hw, 1, 8)
        self.assertTrue(plan.fixed_wave_math)
        self.assertIsNone(plan.component_circuit)
        self.assertEqual(tuple(port for _, port, _ in plan.wave_steps), ('VALU', 'SFU', 'VALU', 'VALU'))
        self.assertEqual(plan.wave_state_release_step, 2)
        self.assertEqual(plan.wave_private_circuit.state_release, plan.wave_private_circuit.result - 1)
        self.assertEqual(sum(t for _, port, t in plan.wave_steps if port == 'VALU') * 8,
                         plan.demand['VALU'])
        self.assertEqual(sum(t for _, port, t in plan.wave_steps if port == 'SFU') * 8,
                         plan.demand['SFU'])
        self.assertGreaterEqual(sum(latency for latency, _, _ in plan.wave_steps), plan.component_latency)
        self.assertFalse(ieee_fdiv32(hw, 2, 8).wave_steps)
        self.assertFalse(ieee_fdiv32(hw, 1, 4).wave_steps)

    def test_reciprocal_permission_is_parsed_and_not_assumed(self):
        for flags,strict in [('',True),(' fastmath<afn>',True),(' fastmath<arcp>',False)]:
            p=Reader(ir('''    %y = arith.divf %a, %b0'''+flags+''' : f32
    tt.store %out, %y : !tt.ptr<f32>
    tt.return''',blocked(),args='%a: f32, %b0: f32, %out: !tt.ptr<f32>')).read()
            hw=HardwareInference(p,PrimitiveFixture());plan=hw.plan(next(o for o in p.operations if o.opcode=='arith.divf'))
            self.assertEqual(any(r['primitive']=='v_div_fixup_f32' for r in plan.lookups),strict)
