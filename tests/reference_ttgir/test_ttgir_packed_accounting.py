import unittest
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class PackedArithmeticAccountingTests(unittest.TestCase):
    def plan(self,opcode):
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %a0 = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
    %a = arith.extf %a0 : tensor<256xbf16, #b> -> tensor<256xf32, #b>
    %b0 = arith.constant dense<2.0> : tensor<256xf32, #b>
    %x = '''+opcode+''' %a, %b0 : tensor<256xf32, #b>
    hcug.buffer_store %x, %out[%r] : tensor<256xf32, #b>
    tt.return''',blocked(2),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<f32> {tt.divisibility = 16 : i32}')
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture())
        return h.plan(next(op for op in p.operations if op.opcode==opcode)).lookups[0]
    def test_measured_packed_add_counts_two_elements_per_instruction(self):
        row=self.plan('arith.addf')
        self.assertEqual(row['primitive'],'v_pk_add_f32')
        self.assertEqual(row['inferred_instructions_per_wave'],2)
    def test_scalar_mul_count_is_not_halved_by_narrow_input(self):
        row=self.plan('arith.mulf')
        self.assertEqual(row['primitive'],'v_mul_f32')
        self.assertEqual(row['inferred_instructions_per_wave'],4)
    def test_scalar_min_max_counts_are_not_packed_add_counts(self):
        for op,key in (('arith.maxnumf','v_max_f32'),('arith.minnumf','v_min_f32')):
            row=self.plan(op);self.assertEqual(row['primitive'],key)
            self.assertEqual(row['inferred_instructions_per_wave'],4)
if __name__=='__main__':unittest.main()
