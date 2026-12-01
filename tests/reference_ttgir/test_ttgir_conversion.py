import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class ConversionMechanismTests(unittest.TestCase):
    def conversion(self,source,target,op):
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256x'''+source+''', #b>
    %y = '''+op+''' %x : tensor<256x'''+source+''', #b> -> tensor<256x'''+target+''', #b>
    hcug.buffer_store %y, %out[%r] : tensor<256x'''+target+''', #b>
    tt.return''',blocked(2),args='%p: !tt.ptr<'+source+'> {tt.divisibility = 16 : i32}, %out: !tt.ptr<'+target+'> {tt.divisibility = 16 : i32}')
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture())
        return h.plan(next(o for o in p.operations if o.opcode==op))
    def test_bf16_widen_is_bit_shift_not_fp16_cvt(self):
        p=self.conversion('bf16','f32','arith.extf')
        self.assertEqual([r['primitive'] for r in p.lookups],['v_lshlrev_b32'])
    def test_fp16_widen_uses_native_float_convert(self):
        p=self.conversion('f16','f32','arith.extf')
        self.assertEqual([r['primitive'] for r in p.lookups],['v_cvt_f32_f16'])
    def test_bf16_rounding_contains_nan_and_tie_even_bits(self):
        p=self.conversion('f32','bf16','arith.truncf');keys=[r['primitive'] for r in p.lookups]
        self.assertIn('v_cmp_class_f32',keys);self.assertIn('v_bfe_u32',keys)
        self.assertIn('v_add3_u32',keys);self.assertIn('v_cndmask_b32',keys)
        self.assertNotIn('v_cvt_f16_f32',keys)
    def test_fp16_narrow_is_not_bf16_integer_rounding(self):
        p=self.conversion('f32','f16','arith.truncf')
        self.assertEqual([r['primitive'] for r in p.lookups],['v_cvt_f16_f32'])
if __name__=='__main__':unittest.main()
