import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class PackedArithmeticAccountingTests(unittest.TestCase):
    def full_plan(self,opcode,size=2):
        text=ir('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %a0 = hcug.buffer_load %p[%r] : tensor<256xbf16, #b>
    %a = arith.extf %a0 : tensor<256xbf16, #b> -> tensor<256xf32, #b>
    %b0 = arith.constant dense<2.0> : tensor<256xf32, #b>
    %x = '''+opcode+''' %a, %b0 : tensor<256xf32, #b>
    hcug.buffer_store %x, %out[%r] : tensor<256xf32, #b>
    tt.return''',blocked(size),args='%p: !tt.ptr<bf16> {tt.divisibility = 16 : i32}, %out: !tt.ptr<f32> {tt.divisibility = 16 : i32}')
        p=Reader(text).read();h=HardwareInference(p,PrimitiveFixture())
        return h.plan(next(op for op in p.operations if op.opcode==opcode))
    def test_packed_pair_keeps_separate_point_with_eliminable_packing(self):
        # Actual packing is a backend register-allocation decision that TTGIR
        # cannot prove: the point keeps separate scalar instructions and the
        # packed form is retained as an eliminable endpoint with its witness,
        # matching the single-use FMA fusion contract.
        for opcode,scalar,pk in (('arith.addf','v_add_f32','v_pk_add_f32'),
                                 ('arith.mulf','v_mul_f32','v_pk_mul_f32')):
            plan=self.full_plan(opcode)
            row=plan.lookups[0]
            self.assertEqual(row['primitive'],scalar)
            self.assertEqual(row['inferred_instructions_per_wave'],4)
            self.assertGreater(plan.eliminable_demand.get('VALU',0.),0.)
            choices=[g for g in plan.geometry if isinstance(g,dict) and g.get('backend_choice',{}).get('kind')=='contiguous_narrow_pair_packing']
            self.assertEqual(len(choices),1)
            self.assertFalse(choices[0]['backend_choice']['actual_backend_packing_observed'])
    def test_scattered_registers_do_not_get_a_packing_discount(self):
        plan=self.full_plan('arith.mulf',size=1)
        row=plan.lookups[0]
        self.assertEqual(plan.eliminable_demand.get('VALU',0.),0.)
        self.assertEqual(row['primitive'],'v_mul_f32')
        self.assertEqual(row['inferred_instructions_per_wave'],4)
    def test_scalar_min_max_counts_are_not_packed_add_counts(self):
        for op,key in (('arith.maxnumf','v_max_f32'),('arith.minnumf','v_min_f32')):
            row=self.full_plan(op).lookups[0];self.assertEqual(row['primitive'],key)
            self.assertEqual(row['inferred_instructions_per_wave'],4)
if __name__=='__main__':unittest.main()
