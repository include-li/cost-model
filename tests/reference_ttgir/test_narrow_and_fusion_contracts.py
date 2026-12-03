import unittest
from cost_model_ttgir.models.ttgir.ttgir_hardware import HardwareInference
from cost_model_ttgir.models.ttgir.ttgir_ir import Reader
from test_ttgir_hardware import PrimitiveFixture,blocked,copy_ir,ir


class NarrowFixture(PrimitiveFixture):
    def rows(self,name,**conditions):
        rows=([dict(instruction='buffer_load_ushort',path='buffer',op='load',width_bytes=2,n=n,
                    issue_batch_median=10+n,total_batch_median=100+2*n) for n in (1,2,4)]
              if name=='buffer_global/issue_batches.csv' else [])
        return [row for row in rows if all(str(row.get(key))==str(value) for key,value in conditions.items())]


class NarrowAndFusionTests(unittest.TestCase):
    def test_narrow_load_uses_the_real_opcode_and_matches_its_burst(self):
        hw=HardwareInference(Reader(copy_ir(1)).read(),NarrowFixture())
        plan=hw.plan(next(o for o in hw.p.operations if o.opcode=='hcug.buffer_load'))
        self.assertEqual(plan.lookups[0]['primitive'],'buffer_load_ushort')
        proof=next(g['vmem_independent_burst'] for g in plan.geometry if 'vmem_independent_burst' in g)
        self.assertEqual(proof['per_wave'][0]['requests_per_wave'],4)
        self.assertEqual(proof['per_wave'][0]['instruction'],'buffer_load_ushort')

    def test_last_packet_joins_wave_drains_and_retains_the_single_request_raw(self):
        text = (copy_ir(1).replace('256', '1024').replace(blocked(1), blocked(1, 4))
                .replace('"ttg.num-warps" = 1', '"ttg.num-warps" = 4'))
        hw = HardwareInference(Reader(text).read(), NarrowFixture())
        load = next(op for op in hw.p.operations if op.opcode == 'hcug.buffer_load')
        packets = hw.plan(load).issue_packets
        self.assertEqual(len(packets), 4)
        self.assertEqual([packet['plan'].latency for packet in packets], [100., 100., 100., 103.])
        self.assertEqual(packets[-1]['calibrated_raw'], 100.)
        self.assertEqual(packets[-1]['wave_phase_completion_deltas'], (3.,) * 4)

    def test_byte_store_does_not_use_the_unsigned_load_suffix(self):
        text=copy_ir(1).replace('bf16','i8')
        hw=HardwareInference(Reader(text).read(),PrimitiveFixture())
        plan=hw.plan(next(o for o in hw.p.operations if o.opcode=='hcug.buffer_store'))
        self.assertEqual(plan.lookups[0]['primitive'],'buffer_store_byte')

    def test_single_use_fusion_is_an_alternative_and_keeps_nominal_work(self):
        body='''    %product = arith.mulf %a, %b0 : tensor<256xf32, #b>
    %sum = arith.addf %product, %c : tensor<256xf32, #b>
    tt.store %out, %sum : tensor<256x!tt.ptr<f32>, #b>
    tt.return'''
        p=Reader(ir(body,blocked(),args='%a: tensor<256xf32, #b>, %b0: tensor<256xf32, #b>, %c: tensor<256xf32, #b>, %out: tensor<256x!tt.ptr<f32>, #b>')).read()
        hw=HardwareInference(p,PrimitiveFixture());add=next(o for o in p.operations if o.opcode=='arith.addf')
        plan=hw.plan(add)
        self.assertEqual(plan.demand['VALU'],4)
        self.assertEqual(plan.eliminable_demand['VALU'],4)
        self.assertTrue(plan.eliminable_latency)
        p=Reader(ir(body.replace('    tt.return','    tt.store %out, %product : tensor<256x!tt.ptr<f32>, #b>\n    tt.return'),blocked(),args='%a: tensor<256xf32, #b>, %b0: tensor<256xf32, #b>, %c: tensor<256xf32, #b>, %out: tensor<256x!tt.ptr<f32>, #b>')).read()
        hw=HardwareInference(p,PrimitiveFixture());plan=hw.plan(next(o for o in p.operations if o.opcode=='arith.addf'))
        self.assertFalse(plan.eliminable_demand)
