import unittest
from cost_model_ttgir.models.ttgir.calibration import Price
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference,free_alias
from cost_model_ttgir.models.ttgir.ttgir_packets import RegisterPacketScheduler
from test_ttgir_hardware import ir,blocked,PrimitiveFixture

class MaskPriceFixture(PrimitiveFixture):
    def price(self,inst,**kwargs):
        if inst.kind=='salu':return Price(1,1,'SALU','synthetic mask-contract fixture','synthetic')
        return super().price(inst,**kwargs)

class PredicateMaskRepresentationTests(unittest.TestCase):
    def hardware(self,body):
        return HardwareInference(Reader(ir(body,blocked(),args='%p: !tt.ptr<i32>, %out: !tt.ptr<i32>, %f: i1')).read(),MaskPriceFixture())
    def body(self,operation,operand='%cmp'):
        return '''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %zero = arith.constant dense<0> : tensor<256xi32, #b>
    %cmp = arith.cmpi slt, %x, %zero : tensor<256xi32, #b>
    %f0 = tt.splat %f : i1 -> tensor<256xi1, #b>
    %y = '''+operation+'''
    tt.return'''
    def test_i1_boolean_ops_use_wave_mask_scalar_family(self):
        for operation,key in (('andi','s_and_b64'),('ori','s_or_b64'),('xori','s_xor_b64')):
            h=self.hardware(self.body('arith.'+operation+' %cmp, %f0 : tensor<256xi1, #b>'))
            op=next(op for op in h.p.operations if op.results and op.results[0].name=='%y')
            # Add an effectful mask consumer so liveness demand is explicit.
            h.demand.register_groups=lambda *args:[4]
            p=h.plan(op)
            self.assertEqual(p.lookups[0]['primitive'],key);self.assertIn('SALU',p.demand);self.assertNotIn('VALU',p.demand)
    def test_predicate_to_integer_is_a_paid_conversion_not_an_alias(self):
        h=self.hardware(self.body('arith.extui %cmp : tensor<256xi1, #b> to tensor<256xi32, #b>').replace('    tt.return','    hcug.buffer_store %y, %out[%r] : tensor<256xi32, #b>\n    tt.return'))
        op=next(op for op in h.p.operations if op.opcode=='arith.extui');p=h.plan(op)
        self.assertFalse(free_alias(op));self.assertEqual(p.lookups[0]['primitive'],'v_cndmask_b32')
        plans={op.uid:h.plan(op) for op in h.p.root.operations};packets=RegisterPacketScheduler(h).build(h.p.root,plans)
        self.assertNotIn(op.results[0].uid,packets.aliases)
        self.assertTrue(any(event.operation==op.uid for event in packets.events))
    def test_scalar_uniform_predicate_materialization_uses_salu(self):
        h=self.hardware('''    %y = arith.extui %f : i1 to i32
    tt.return''');p=h.plan(next(op for op in h.p.operations if op.opcode=='arith.extui'))
        self.assertEqual(p.lookups[0]['primitive'],'s_cselect_b32');self.assertIn('SALU',p.demand)
    def test_integer_bitwise_value_not_misclassified_as_lane_mask(self):
        h=self.hardware('''    %r = tt.make_range {start = 0 : i32, end = 256 : i32} : tensor<256xi32, #b>
    %x = hcug.buffer_load %p[%r] : tensor<256xi32, #b>
    %one = arith.constant dense<1> : tensor<256xi32, #b>
    %y = arith.andi %x, %one : tensor<256xi32, #b>
    hcug.buffer_store %y, %out[%r] : tensor<256xi32, #b>
    tt.return''');p=h.plan(next(op for op in h.p.operations if op.opcode=='arith.andi'))
        self.assertIn('VALU',p.demand);self.assertNotIn('SALU',p.demand)
