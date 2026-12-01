"""Source ISA-independent binding of the same-word wave packet contract."""
import json
import unittest

from cost_model_ttgir.analysis_policy import DEFAULT_POLICY
from cost_model_ttgir.models.ttgir.ttgir_atomic_contracts import AtomicContracts, DEFAULT_ASSET
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from test_ttgir_hardware import ir, blocked, PrimitiveFixture


class AtomicWaveBindingTests(unittest.TestCase):
    def test_direct_alloc_uniform_index_with_and_without_unavailable_mask(self):
        layouts = blocked(w=2) + '''
#s = #ttg.swizzled_shared<{vec = 1, perPhase = 1, maxPhase = 1, order = [0]}>
#smem = #ttg.shared_memory'''
        contracts = AtomicContracts(json.loads(DEFAULT_ASSET.read_text()), str(DEFAULT_ASSET))

        class Calibration(PrimitiveFixture):
            atomic_burst_contract = staticmethod(contracts.cohort)
            atomic_routing_anchor = staticmethod(contracts.routing_anchor)

        for dynamic in (False, True):
            mask_operand = ', %mask' if dynamic else ''
            mask_type = ', tensor<128xi1, #b>' if dynamic else ''
            body = f'''    %r = tt.make_range {{start = 0 : i32, end = 128 : i32}} : tensor<128xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<128xi32, #b>
    %one = arith.constant dense<1> : tensor<128xi32, #b>
    %zero = arith.constant dense<0> : tensor<128xi32, #b>
    %mask = arith.cmpi sge, %x, %one : tensor<128xi32, #b>
    %allocation = ttg.local_alloc : () -> !ttg.memdesc<1xi32, #s, #smem, mutable>
    %pointer = "tle.local_pointers"(%allocation, %zero) : (!ttg.memdesc<1xi32, #s, #smem, mutable>, tensor<128xi32, #b>) -> tensor<128x!tt.ptr<i32, 3>, #b>
    %old = tt.atomic_rmw add, relaxed, cta, %pointer, %one{mask_operand} : (tensor<128x!tt.ptr<i32, 3>, #b>, tensor<128xi32, #b>{mask_type}) -> tensor<128xi32, #b>
    hcug.buffer_store %old, %out[%r] : tensor<128xi32, #b>
    tt.return'''
            p = Reader(ir(body, layouts, warps=2, args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>')).read()
            p.analysis_policy = dict(DEFAULT_POLICY)
            hw = HardwareInference(p, Calibration())
            plan = hw.plan(next(op for op in p.operations if op.opcode == 'tt.atomic_rmw'))
            with self.subTest(dynamic=dynamic):
                self.assertFalse(plan.unknown)
                self.assertIsNotNone(plan.atomic_wave_release)
                self.assertEqual(plan.atomic_wave_release.waves, 2)
                self.assertEqual(plan.atomic_wave_release.registers, 1)
                self.assertEqual(plan.atomic_wave_release.service, 128.)
                self.assertEqual(any('runtime_atomic_summary' in row for row in plan.geometry), dynamic)
