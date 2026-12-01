"""Regional byte service and complete-wave intake are independent clocks."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import prebind_request, replay_streaming_device
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_l2_feed import buffer_l2_feed_ticks
from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER, buffer_replies, buffer_reply
from cost_model_ttgir.models.ttgir.calibration import Calibration
from cost_model_ttgir.models.ttgir.wide_reply_calibration import WideReply


def load(name, key, inputs=(), *, feed=0.):
    return Work(100., {'VMEM': 1., 'MEMORY_HBM': 4.}, inputs, (name,), reads=True,
                wire=Wire(64, 100., read_key=key, report_kind=PLAIN_BUFFER, l2_reply_ticks=20., l2_feed_ticks=feed))


def replay(nodes, byte_price=1.):
    return replay_streaming_device([(nodes, 1.)], 1, 1, 1,
                                   placement=WavePlacement(4,1,1.), read_capacity=1024, l2_rate=byte_price/64.)


class RawL2Intake(unittest.TestCase):
    def test_import_uses_current_same_launch_buffer_batches(self):
        cal = Calibration(prediction_config()['calibration_root'])
        self.assertEqual(set(cal.buffer_l2_feed), {2,4,8,16})
        self.assertAlmostEqual(cal.buffer_l2_feed[8].payload_GBps,1264.680224)
        self.assertAlmostEqual(cal.buffer_l2_feed[16].payload_GBps,2591.881342)
        self.assertAlmostEqual(cal.buffer_wide_default_reply[16].warm,244.256103515625)

    def test_binding_uses_actual_waves_not_first_touch_quota(self):
        hw = SimpleNamespace(p=SimpleNamespace(wave_size=64,warps=2,target='hip:gfx936'),
                             cal=SimpleNamespace(buffer_l2_wave_feed_ticks={16:.6}))
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        inst = dict(primitive='buffer_load_dwordx4', kind='vmem_load', issued_waves=2, inferred_instructions_per_wave=1)
        packets = [dict(register_group=0,width=16,packet_line_bytes=1024,plan=SimpleNamespace(lookups=[inst]))]
        wave = dict(active_lanes=64,lines=16,phase32_lines=16,groups=1)
        row = dict(register_group=0,waves=[wave.copy(),wave.copy()],address_ranges_complete=True)
        plan = SimpleNamespace(geometry=[row],issue_packets=packets)
        self.assertEqual(buffer_l2_feed_ticks(hw,op,plan),(1.2,))
        row['waves'][1]['active_lanes']=32
        self.assertEqual(buffer_l2_feed_ticks(hw,op,plan),())

    def test_only_completed_hits_pay_feed_and_both_services_start_together(self):
        prime = load('p','same',feed=11.)
        a = load('a','same',('p',),feed=10.)
        b = load('b','same',('p',),feed=10.)
        cold, proof = replay([prime,replace(a,inputs=())])
        self.assertEqual(cold,104.)
        self.assertNotIn('buffer_l2_feed_ticks',proof)
        t, proof = replay([prime,a,b])
        self.assertEqual(t,130.)  # 100 + 10 to admit second hit + 20 to report it
        self.assertEqual(proof['buffer_l2_feed_ticks'],20.)
        self.assertEqual(proof['buffer_l2_feed_groups'],2)
        self.assertEqual(proof['device_port_work'],{'MEMORY_HBM':4.,'MEMORY_L2':2.})
        # Slower backing service, not feed + backing paid sequentially.
        t, proof = replay([prime,a,b],byte_price=12.)
        self.assertEqual(t,132.)
        self.assertEqual(proof['device_port_work']['MEMORY_L2'],24.)

    def test_replica_group_scales_feed_but_not_one_reply_tail(self):
        wire = Wire(64,100.,read_key='same',l2_reply_ticks=20.,l2_feed_ticks=10.)
        got = prebind_request('MEMORY_HBM',4.,wire,3,0,True,1./64.,())
        self.assertEqual(got.cold,(12.,8.,False))
        self.assertEqual(got.hot,(3.,-78.,True))
        self.assertEqual(got.hot_feed,30.)

    def test_never_rebind_unqualified_wave_group_offsets(self):
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        param = SimpleNamespace(shape=(64,))
        hw = SimpleNamespace(p=SimpleNamespace(wave_size=64,warps=4,target='hip:gfx936'),
                             cal=SimpleNamespace(contract=True),_memory_spec=lambda op:(param,('p','offset'),None,False,False))
        partial = SimpleNamespace(lookups=[dict(primitive='buffer_load_dword',kind='vmem_load',
                                                issued_waves=2,inferred_instructions_per_wave=1)])
        plan = SimpleNamespace(issue_packets=(dict(plan=partial,register_group=0),))
        # A missing layout/evaluator would fail if a lane walk were attempted.
        self.assertEqual(buffer_replies(hw,op,plan),(('',None),))

    def test_wide_reply_requires_both_matching_backing_control_and_address_proof(self):
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        hw = SimpleNamespace(p=SimpleNamespace(wave_size=64,warps=1,target='hip:gfx936'),
                             cal=SimpleNamespace(buffer_wide_default_reply={16:WideReply(244.,(450.,480.))}))
        from cost_model_ttgir.models.ttgir.calibration import VmemMeasurement
        exact = VmemMeasurement('buffer_load_dwordx4', 16, 'HBM', 'default', 'offen', 'direct_pointer_chase')
        row = dict(primitive='buffer_load_dwordx4',kind='vmem_load',issued_waves=1,inferred_instructions_per_wave=1,
                   price=dict(evidence='measured',measurement=exact,latency=466.))
        packet = {'plan':SimpleNamespace(lookups=[row])}
        self.assertEqual(buffer_reply(hw,op,packet,466.,proved_offsets=True),(PLAIN_BUFFER,244.))
        self.assertEqual(buffer_reply(hw,op,packet,466.,proved_offsets=False),('',None))
        row['price']['measurement']=exact._replace(policy='glc')
        self.assertEqual(buffer_reply(hw,op,packet,466.,proved_offsets=True),(PLAIN_BUFFER,None))
        row['price'].update(measurement=exact,latency=500.)
        self.assertEqual(buffer_reply(hw,op,packet,500.,proved_offsets=True),(PLAIN_BUFFER,None))
