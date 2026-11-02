from dataclasses import asdict
import unittest
from unittest.mock import patch
from cost_model_mix.models.ttgir.runtime_facts import RuntimeFacts,AffineBinding,interval
from cost_model_mix.models.ttgir.ttgir_ir import Reader,Evaluator,SSAValueBinding,known
from cost_model_mix.models.ttgir.ttgir_hardware import HardwareInference
from test_ttgir_hardware import ir,blocked,copy_ir,PrimitiveFixture


class RuntimeFrameTests(unittest.TestCase):
    def test_exact_frames_bind_epoch_sizes_and_mutation(self):
        p=Reader(copy_ir()).read();facts=RuntimeFacts();a=Evaluator(p);b=Evaluator(p)
        self.assertEqual(facts.frame(a),facts.frame(b))
        b.evaluation_epoch=((1,0),);self.assertNotEqual(facts.frame(a),facts.frame(b))
        b.evaluation_epoch=();b.sizes['N']=1;self.assertNotEqual(facts.frame(a),facts.frame(b))
        b.sizes.clear();self.assertEqual(facts.frame(a),facts.frame(b))
    def test_witness_reuses_geometry_not_mutable_plan_containers(self):
        p=Reader(copy_ir(4)).read();facts=RuntimeFacts();values=[]
        for witness in ('separate_dpp','fused_dpp'):
            hw=HardwareInference(p,PrimitiveFixture(),backend_scenario=witness)
            hw.runtime_facts=facts;hw.eval.runtime_facts=facts
            op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
            if values:
                with patch.object(hw,'memory',side_effect=AssertionError('recomputed')):plan=hw.plan(op)
            else:plan=hw.plan(op)
            values.append(asdict(plan));plan.demand['MUTATION']=1
        self.assertEqual(values[0],values[1]);self.assertNotIn('MUTATION',values[1]['demand'])
    def test_affine_snapshot_keeps_exact_coordinates(self):
        p=Reader(ir('''    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %step = arith.constant dense<128> : tensor<64xi32, #b>
    %n = arith.addi %r, %step : tensor<64xi32, #b>
    tt.return''',blocked())).read()
        r=next(v for v in p.values.values() if v.name=='%r');n=next(v for v in p.values.values() if v.name=='%n')
        base=Evaluator(p);e=Evaluator(p,bindings={r.uid:SSAValueBinding(base,r)})
        binding=e.snapshot_binding(n);self.assertIsInstance(binding,AffineBinding)
        for c in (0,1,63):self.assertEqual(known(binding.resolve((c,))),c+128)


class CastCertificateTests(unittest.TestCase):
    def test_no_translation_certificate_across_integer_truncation_wrap(self):
        from cost_model_mix.models.ttgir.runtime_facts import address_form
        for delta,expected in [(0,(0,63)),(200,None)]:
            text=ir("""    %r = tt.make_range {start = 0 : i32, end = 64 : i32} : tensor<64xi32, #b>
    %wide = arith.extsi %r : tensor<64xi32, #b> to tensor<64xi64, #b>
    %d = arith.constant dense<"""+str(delta)+"""> : tensor<64xi64, #b>
    %sum = arith.addi %wide, %d : tensor<64xi64, #b>
    %small = arith.trunci %sum : tensor<64xi64, #b> to tensor<64xi8, #b>
    tt.return""",blocked())
            p=Reader(text).read();value=next(v for v in p.values.values() if v.name=='%small');e=Evaluator(p)
            self.assertEqual(interval(e,value),expected)
            self.assertEqual(address_form(e,value,RuntimeFacts()) is None,expected is None)


class ReuseAdmissionTests(unittest.TestCase):
    def test_single_witness_does_not_pay_exact_frame_or_coordinate_cache_tax(self):
        p=Reader(copy_ir(4)).read();facts=RuntimeFacts(share_witnesses=False)
        hw=HardwareInference(p,PrimitiveFixture());hw.runtime_facts=facts;hw.eval.runtime_facts=facts
        op=next(o for o in p.operations if o.opcode=='hcug.buffer_load')
        with patch.object(facts,'frame',side_effect=AssertionError('unnecessary frame cache')):
            plan=hw.plan(op)
            self.assertGreater(plan.demand.get('VMEM',0),0)
        self.assertFalse(facts.values)
