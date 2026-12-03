import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_model import IRDependencyScheduler
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

class OCPFP8SoftwareMechanismTests(unittest.TestCase):
    def hardware(self,source='f32',destination='f8E4M3FN',rounding='rtne',s=1):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256x'''+source+''', #b>
    %q = tt.fp_to_fp %x'''+(', rounding = '+rounding if rounding else '')+''' : tensor<256x'''+source+''', #b> -> tensor<256x'''+destination+''', #b>
    hcug.buffer_store %q, %out[%r] : tensor<256x'''+destination+''', #b>
    tt.return'''
        return HardwareInference(Reader(ir(body,blocked(s),args='%p: !tt.ptr<'+source+'>, %out: !tt.ptr<'+destination+'>')).read(),PrimitiveFixture())
    def conversion(self,h):return next(op for op in h.p.operations if op.opcode=='tt.fp_to_fp')
    def test_narrow_uses_a_software_circuit_with_fused_integer_rounding(self):
        h=self.hardware();p=h.plan(self.conversion(h));g=p.geometry[-1]
        opcodes = {row['primitive'] for row in p.lookups}
        self.assertEqual(g['scalar_primitive_nodes'],30)
        self.assertTrue({'v_bfe_u32', 'v_add3_u32'} <= opcodes)
        self.assertFalse(any(opcode.startswith('v_cvt_') for opcode in opcodes))
        self.assertEqual(sum('LUT select' in node['role'] for node in g['circuit']),8)
        self.assertTrue(any('preserve NaN' in node['role'] for node in g['circuit']))
    def test_widen_includes_software_fp16_intermediate_before_native_widen(self):
        h=self.hardware('f8E4M3FN','f32',None);p=h.plan(self.conversion(h));g=p.geometry[-1]
        self.assertEqual(g['scalar_primitive_nodes'],26)
        self.assertEqual(p.lookups[-1]['primitive'],'v_cvt_f32_f16')
        self.assertEqual(sum('LUT select' in node['role'] for node in g['circuit']),8)
    def test_widen_to_f16_is_not_one_native_cvt(self):
        h=self.hardware('f8E4M3FN','f16',None);p=h.plan(self.conversion(h))
        self.assertEqual(p.geometry[-1]['scalar_primitive_nodes'],25)
        self.assertFalse(any(row['primitive'].startswith('v_cvt_') for row in p.lookups))
    def test_unsupported_rounding_is_a_model_gap_not_mispriced_half_conversion(self):
        h=self.hardware(rounding='rtz');p=h.plan(self.conversion(h))
        self.assertTrue(p.unknown);self.assertFalse(p.lookups)
    def test_unknown_other_fp8_format_is_not_silently_assumed_equivalent(self):
        h=self.hardware(destination='f8E4M3FNUZ');p=h.plan(self.conversion(h))
        self.assertTrue(p.unknown)
    def test_component_dependency_latency_and_resource_work_are_separate(self):
        h=self.hardware();p=h.plan(self.conversion(h));self.assertIsNotNone(p.component_latency)
        self.assertLess(p.component_latency,p.latency)
        self.assertEqual(p.demand['VALU'],30*4)
        schedule=IRDependencyScheduler(h).schedule(h.p.root)
        self.assertGreater(schedule.critical,p.component_latency)
    def test_software_circuit_accounts_equal_logical_work_for_layout_pair(self):
        for size in (1,4):
            h=self.hardware(s=size);p=h.plan(self.conversion(h))
            self.assertEqual(p.geometry[-1]['scalar_primitive_nodes'],30)
            self.assertEqual(p.demand['VALU'],30*4)
