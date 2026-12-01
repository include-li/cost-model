import unittest
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import PrimitiveFixture,ir,blocked

class CompilerLiteralFactTests(unittest.TestCase):
    def plan(self,opline,runtime=False):
        body='''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %a = arith.constant dense<2> : tensor<256xi32, #b>
    %b0 = arith.constant dense<3> : tensor<256xi32, #b>
    %n0 = tt.splat %n : i32 -> tensor<256xi32, #b>
    %x = '''+opline+''' : tensor<256xi32, #b>
    hcug.buffer_store %x, %out[%r] : tensor<256xi32, #b>
    tt.return'''
        p=Reader(ir(body,blocked(4),args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>, %n: i32')).read();h=HardwareInference(p,PrimitiveFixture(),{'sizes':{'n':2}})
        return h.plan(next(op for op in p.operations if op.results and op.results[0].name=='%x'))
    def test_literal_only_tensor_arithmetic_does_not_emit_alu_per_component(self):
        self.assertEqual(self.plan('arith.addi %a, %b0').demand,{})
    def test_instance_runtime_value_does_not_become_compiler_constant(self):
        self.assertTrue(self.plan('arith.addi %n0, %b0').demand)
    def test_coordinate_varying_arithmetic_is_not_folded_to_literal(self):
        self.assertTrue(self.plan('arith.addi %r, %b0').demand)
if __name__=='__main__':unittest.main()
