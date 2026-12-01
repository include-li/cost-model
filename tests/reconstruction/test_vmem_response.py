"""Issue time never moves earlier when the L2 return latency is qualified."""
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest import mock

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import replay_streaming_device
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.models.ttgir.calibration import VmemMeasurement
from cost_model_ttgir.core.source_vmem_response import PLAIN_BUFFER, buffer_reply, buffer_replies


def read(name, key, inputs=(), *, hot=20., report=PLAIN_BUFFER):
    return Work(100., {'VMEM':1., 'MEMORY_HBM':4.}, tuple(inputs), (name,), reads=True,
                wire=Wire(64,100., read_key=key, report_kind=report,l2_reply_ticks=hot))


def replay(nodes, waves=1):
    return replay_streaming_device([ (nodes,1.) ], 1,1,1,
                                    placement=WavePlacement(4,waves,float(waves)),
                                    read_capacity=4096, l2_rate=1./64.)


class VMEMReplyTests(unittest.TestCase):
    def test_cold_delivery_separates_idle_raw_from_queued_line_return(self):
        producer = Work(0., {'MEMORY_HBM': 90.}, wire=Wire(1440, 90.))
        consumer = replace(read('v', None, hot=None),
                           wire=Wire(64, 100., cold_delivery_ticks=30.), logical_wave=0)
        self.assertEqual(replay([consumer])[0], 100.)
        actual, proof = replay([producer, consumer])
        self.assertEqual(actual, 124.)  # max(100 idle RAW, 90 admitted + 4 bytes + 30 delivery)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM': 94.})
        aggregate = replace(consumer, wire=replace(consumer.wire, cold_delivery_ticks=None))
        self.assertEqual(replay([producer, aggregate])[0], 190.)
        keyed = replace(consumer, wire=replace(consumer.wire, read_key='immutable'))
        self.assertEqual(replay([producer, keyed])[0], 190.)

    def test_only_completed_fill_retimes_the_return_not_device_port_work(self):
        p=read('ready','a')
        h=read('hit','a',('ready',))
        duration, proof=replay([p,h])
        self.assertEqual(duration,120.)
        self.assertEqual(proof['l2_response_retimed_reads'],1)
        self.assertEqual(proof['device_port_work'],{'MEMORY_HBM':4.,'MEMORY_L2':1.})
        self.assertEqual(replay([p, replace(h,wire=replace(h.wire,l2_reply_ticks=None))])[0],200.)
        cold, proof=replay([p,replace(h,inputs=())])
        self.assertEqual(cold,104.)
        self.assertEqual(proof['l2_response_retimed_reads'],0)
        self.assertEqual(proof['device_port_work'],{'MEMORY_HBM':8.})

    def test_younger_hot_return_still_orders_after_older_same_wave_read(self):
        p=read('ready','a')
        cold=read('old','b',('ready',))
        h=read('hit','a',('ready',))
        use=Work(40.,inputs=('hit',))
        duration, proof=replay([p,cold,h,use])
        self.assertEqual(duration,240.)  # 200 older reply + 40 consumer
        self.assertEqual(proof['l2_response_retimed_reads'],1)
        self.assertEqual(proof['device_port_work'],{'MEMORY_HBM':8.,'MEMORY_L2':1.})

    def test_unknown_native_event_class_and_unbound_multiwave_do_not_take_credit(self):
        p=read('ready','a')
        u=read('unknown','b',('ready',),hot=None,report='')
        h=read('hit','a',('ready',))
        duration, proof = replay([p,u,h,Work(40.,inputs=('hit',))])
        self.assertEqual(duration,240.)  # older unmatched result still guards the consumer
        self.assertEqual(proof['l2_response_retimed_reads'],1)
        duration, proof = replay([p,h],waves=2)
        self.assertGreaterEqual(duration,200.)
        self.assertEqual(proof['l2_response_retimed_reads'],0)  # the hot request itself is unbound
        self.assertEqual(proof['stationary_read_l2_bytes'],64)

    def test_completed_unmatched_issue_does_not_destroy_next_warm_return(self):
        p = read('ready','a')
        u = read('opaque-reply','b',('ready',),hot=None,report='')
        h = read('hit','a',('opaque-reply',))
        duration, proof = replay([p,u,h])
        self.assertEqual(duration,220.)  # filled at 100, older response at 200, then matched RAW 20
        self.assertEqual(proof['device_port_work'],{'MEMORY_HBM':8.,'MEMORY_L2':1.})

    def test_complete_wave_set_has_an_ordered_whole_ssa_reply(self):
        p=read('ready','a')
        h=read('hit','a',('ready',))
        claims=(('VMEM',0,1.),('VMEM',1,1.))
        complete,proof=replay([replace(p,wave_services=claims),replace(h,wave_services=claims)],waves=2)
        self.assertEqual(complete,120.)
        self.assertEqual(proof['l2_response_retimed_reads'],1)
        # Only the unbound packet itself loses credit. Its available result
        # still orders the following complete group.
        duration,proof=replay([p,replace(h,wave_services=claims)],waves=2)
        self.assertEqual(duration,120.)
        self.assertEqual(proof['l2_response_retimed_reads'],1)

    def test_complete_group_on_time_shared_simds_retains_reply_order(self):
        claims = tuple(('VMEM', w, 1.) for w in range(8))
        p = replace(read('ready', 'a'), wave_services=claims)
        h = replace(read('hot', 'a', ('ready',)), wave_services=claims)
        duration, proof = replay([p, h], waves=8)
        self.assertEqual(duration, 120.)
        self.assertEqual(proof['l2_response_retimed_reads'], 1)
        _, proof = replay([replace(p, wave_services=claims[:-1]), h], waves=8)
        self.assertEqual(proof['l2_response_retimed_reads'], 1)
        _, proof = replay([replace(p, logical_wave=0), h], waves=8)
        self.assertEqual(proof['l2_response_retimed_reads'], 1)

    def test_exact_independent_narrow_response_does_not_borrow_a_width_family(self):
        def outcome(level, opcode='buffer_load_ushort'):
            return SimpleNamespace(evidence='measured', latency=592. if level == 'HBM' else 256.,
                measurement=VmemMeasurement(opcode, 2, level, 'default', 'offen', 'single_request_completion'), source='probe')
        class Table:
            def __init__(self, measured):
                self.gpu3_narrow = {('buffer_load_ushort', 2, 'offen', phase): {}
                                    for phase in ('HBM', 'L2') if phase == 'HBM' or measured}
            def vmem(self, opcode, width, level, store, policy, mode):
                assert (width, store, policy, mode) == (2, False, 'default', 'offen')
                return outcome(level, opcode)
        op = SimpleNamespace(opcode='hcug.buffer_load', attrs={})
        target = SimpleNamespace(warps=8, wave_size=64, target='hip:gfx936')
        row = dict(primitive='buffer_load_ushort', kind='vmem_load', issued_waves=8,
                   inferred_instructions_per_wave=1, price=vars(outcome('HBM')))
        packet = {'plan': SimpleNamespace(lookups=[row])}
        self.assertEqual(buffer_reply(SimpleNamespace(p=target, cal=Table(True)), op, packet, 592.,
                                      proved_offsets=True), (PLAIN_BUFFER, 256.))
        self.assertEqual(buffer_reply(SimpleNamespace(p=target, cal=Table(False)), op, packet, 592.,
                                      proved_offsets=True), (PLAIN_BUFFER, None))
        row['primitive'] = 'buffer_load_ubyte'
        self.assertEqual(buffer_reply(SimpleNamespace(p=target, cal=Table(True)), op, packet, 592.,
                                      proved_offsets=True), (PLAIN_BUFFER, None))

    def test_measured_response_is_one_exact_primitive_not_width_family(self):
        class Table:
            def vmem(self, opcode,width,cache,store,policy,address):
                self.check=(opcode,width,cache,store,policy,address)
                return SimpleNamespace(evidence='measured',measurement=VmemMeasurement('buffer_load_dword', 4, 'L2', 'default', 'offen', 'direct_pointer_chase'),latency=22.)
        hw=SimpleNamespace(p=SimpleNamespace(warps=1,wave_size=64,target='hip:gfx936'), cal=Table())
        op=SimpleNamespace(opcode='hcug.buffer_load',attrs={})
        row={'primitive':'buffer_load_dword','kind':'vmem_load','issued_waves':1,'inferred_instructions_per_wave':1,
             'price':{'evidence':'measured','source':'renamed probe','measurement': VmemMeasurement('buffer_load_dword', 4, 'HBM', 'default', 'offen', 'direct_pointer_chase'),'latency':100.}}
        packet={'plan':SimpleNamespace(lookups=[row])}
        self.assertEqual(buffer_reply(hw,op,packet,100.,proved_offsets=True),(PLAIN_BUFFER,22.))
        self.assertEqual(hw.cal.check,('buffer_load_dword',4,'L2',False,'default','offen'))
        row['primitive']='buffer_load_dwordx2'
        self.assertEqual(buffer_reply(hw,op,packet,100.,proved_offsets=True),(PLAIN_BUFFER,None))
        self.assertEqual(buffer_reply(hw,op,packet,100.,proved_offsets=False),('',None))

    def test_cached_packet_does_not_reuse_a_live_offset_or_mask_witness(self):
        state = SimpleNamespace(active_lanes=64, stride=1)
        class Table:
            contract=SimpleNamespace(simd_per_cu=4)
            def vmem(self,*args):
                return SimpleNamespace(evidence='measured',measurement=VmemMeasurement('buffer_load_dword', 4, 'L2', 'default', 'offen', 'direct_pointer_chase'),latency=22.)
        typ=SimpleNamespace(shape=(64,),bytes=4)
        evaluator=SimpleNamespace()
        op=SimpleNamespace(opcode='hcug.buffer_load',attrs={})
        layout=SimpleNamespace(apply=lambda reg,lane,wave:(lane,))
        facts=SimpleNamespace(get=lambda _v,c:SimpleNamespace(exact=int(c[0]<state.active_lanes)))
        hw=SimpleNamespace(p=SimpleNamespace(warps=1,wave_size=64,target='hip:gfx936'),cal=Table(), eval=evaluator,
                           symbolic=SimpleNamespace(compile_facts=facts),layout=lambda _:layout,
                           _memory_spec=lambda _: (typ,('ptr','off'),'mask',False,False))
        row={'primitive':'buffer_load_dword','kind':'vmem_load','issued_waves':1,'inferred_instructions_per_wave':1,
             'price':{'evidence':'measured','source':'renamed probe','measurement': VmemMeasurement('buffer_load_dword', 4, 'HBM', 'default', 'offen', 'direct_pointer_chase'),'latency':100.}}
        plan=SimpleNamespace(issue_packets=[{'register_group':0,'plan':SimpleNamespace(lookups=[row],latency=100.)}])
        with mock.patch('cost_model_ttgir.core.source_vmem_response.address_value',
                        side_effect=lambda _,v,c:c[0]*state.stride):
            self.assertEqual(buffer_replies(hw,op,plan),((PLAIN_BUFFER,22.),))
            state.active_lanes=1
            self.assertEqual(buffer_replies(hw,op,plan),(('',None),))
            state.active_lanes,state.stride=64,1<<30  # raw byte offsets wrap to the same 32-bit value
            self.assertEqual(buffer_replies(hw,op,plan),(('',None),))

    def test_wave_private_warm_result_keeps_only_its_wave_report_dependency(self):
        # Keep the original HBM issue clocks. Only the returned value of
        # the matching L2 request changes, and only after a completed fill.
        def scoped(work, w):
            return replace(work, logical_wave=w, wave_vmem_reply=True,
                           wave_services=(('VMEM', w, 1.),))
        seed = scoped(read('fill','same'),0)
        old = replace(read('uncertain','other',('fill',),hot=None,report=''),latency=600., wire=Wire(64,600.))
        matched = scoped(read('hot','same',('fill',)),0)
        consumer = Work(700., inputs=('hot',))
        other, p = replay([seed,scoped(old,1),matched,consumer],waves=2)
        self.assertEqual(other,820.)
        self.assertEqual(p['l2_response_retimed_reads'],1)
        same, q = replay([seed,scoped(old,0),matched,consumer],waves=2)
        self.assertEqual(same,1400.)
        self.assertEqual(q['l2_response_retimed_reads'],1)


class ScalarGlobalReplyTests(unittest.TestCase):
    def test_exact_both_mode_envelope_must_match_the_original_cold_price(self):
        from cost_model_ttgir.core.source_vmem_response import PLAIN_GLOBAL_SCALAR, scalar_global_reply

        class Calibration:
            def __init__(self, missing=False):
                self.gpu3_narrow = {(key, width, mode, cache): True
                                    for key, width in [('global_load_ushort', 2)]
                                    for mode in ('vgpr64', 'sgpr_vgpr') for cache in ('HBM', 'L2')
                                    if not (missing and cache == 'L2' and mode == 'sgpr_vgpr')}

            def vmem(self, opcode, width, level, store, policy, modes):
                return SimpleNamespace(latency=600. if level == 'HBM' else 270.,
                    measurement=VmemMeasurement(opcode, width, level, policy, modes, 'single_request_completion'), source='probe')

        cal = Calibration()
        hw = SimpleNamespace(p=SimpleNamespace(target='hip:gfx936', wave_size=64, warps=8), cal=cal)
        scalar = SimpleNamespace(typ=SimpleNamespace(bytes=2, shape=()))
        pointer = SimpleNamespace(typ=SimpleNamespace(address_space=1, shape=()))
        load = SimpleNamespace(opcode='tt.load', text='tt.load', operands=(pointer,), results=(scalar,), attrs={})
        row = dict(primitive='global_load_ushort', kind='vmem_load', issued_waves=8,
                   inferred_instructions_per_wave=1, price=vars(cal.vmem('global_load_ushort', 2, 'HBM', False,
                                                                          'default', ('vgpr64', 'sgpr_vgpr'))))
        plan = SimpleNamespace(issue_packets=[{}], lookups=(row,), latency=600.)
        self.assertEqual(scalar_global_reply(hw, load, plan), (PLAIN_GLOBAL_SCALAR, 270.))
        plan.latency = 601.
        self.assertEqual(scalar_global_reply(hw, load, plan), ('', None))
        plan.latency = 600.
        row['issued_waves'] = 7
        self.assertEqual(scalar_global_reply(hw, load, plan), ('', None))
        row['issued_waves'] = 8
        hw.cal = Calibration(missing=True)
        self.assertEqual(scalar_global_reply(hw, load, plan), ('', None))

    def test_scalar_l2_report_preserves_older_unmatched_vmem_returns(self):
        from cost_model_ttgir.core.source_vmem_response import PLAIN_GLOBAL_SCALAR

        cold = read('prior', 'same', report=PLAIN_GLOBAL_SCALAR)
        earlier = read('opaque', 'different', ('prior',), hot=None, report='')
        warm = read('warm', 'same', ('prior',), report=PLAIN_GLOBAL_SCALAR)
        # Arrival alone would make warm return at 120, but the retained
        # earlier unknown VMEM report can arrive at 200.
        score, proof = replay([cold, earlier, warm, Work(10., inputs=('warm',))])
        self.assertEqual(score, 210.)
        self.assertEqual(proof['l2_response_retimed_reads'], 1)
        self.assertEqual(proof['device_port_work'], {'MEMORY_HBM':8., 'MEMORY_L2':1.})
        self.assertEqual(replay([cold, replace(warm, inputs=())])[1]['l2_response_retimed_reads'], 0)
