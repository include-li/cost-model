"""The measured device budget is preserved when exposing VMEM packets."""
import unittest
from types import SimpleNamespace

from cost_model_ttgir.core.algebra import Work, Schedule
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_device_packets import attach_memory_packets, device_stream, expand_memory, packet_proof
from cost_model_ttgir.models.memory_service import BackingCharge, Traffic
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.memory_access import PacketQuota


def plan():
    p = SimpleNamespace(issue_packets=tuple({'register_group':n,'plan':SimpleNamespace(latency=20.)} for n in (0,2)),
        geometry=[{'register_group':0,'waves':[{'lines':1}]}, {'register_group':2,'waves':[{'lines':3}]},
                  {'physical_packet_bytes':256}])
    p.packet_quota = PacketQuota.certify(256, (64, 192), p.issue_packets, p.geometry)
    return p


class DevicePackets(unittest.TestCase):
    def test_same_bytes_and_join_after_both_load_responses(self):
        p = plan()
        op = SimpleNamespace(uid=47)
        work = Work(40.,{'VMEM':6.,'MEMORY_HBM':12.},outputs=(91,), reads=True,
                    backing_charges=(BackingCharge('MEMORY_HBM', 256),))
        parts = expand_memory(work,op,p,[({'VMEM':3.},{'VMEM':3.})]*2).nodes
        self.assertEqual([x.services.get('MEMORY_HBM',0.) for x in parts], [3.,9.,0.])
        self.assertEqual(sum(x.services.get('VMEM',0.) for x in parts),6.)
        self.assertEqual(parts[-1].inputs,(('device-packet',47,0),('device-packet',47,1)))
        s = Schedule().run(parts)
        self.assertGreaterEqual(max(s.values[91].values()),23.)

    def test_independent_address_setup_overlaps_an_earlier_packet_return(self):
        op = SimpleNamespace(uid=1)
        p = plan()
        for packet in p.issue_packets:
            packet['transfer_latency'] = 20.
        parent = Work(40., {'VMEM': 6., 'VALU': 4., 'MEMORY_HBM': 12.}, outputs=('result',), reads=True,
                      backing_charges=(BackingCharge('MEMORY_HBM', 256),))
        setup = tuple(Work(6., {'VALU': 2.}, outputs=(('mask', n),), issue={'VALU': 2.}) for n in range(2))
        ports = {'VMEM': 3., 'VALU': 2.}
        burst = expand_memory(parent, op, p, [(ports, ports)] * 2, address_setup=setup)
        replay = Schedule(trace_events=True).run(burst.nodes)
        starts = {'VALU': [], 'VMEM': []}
        for event in replay.execution_events:
            if event.resource in starts:
                starts[event.resource].append(event.start)
        self.assertEqual(starts, {'VALU': [0., 2.], 'VMEM': [6., 9.]})
        self.assertEqual(max(replay.values['result'].values()), 29.)

    def test_packet_cache_identity_needs_its_own_proved_coverage(self):
        op = SimpleNamespace(uid=27)
        work = Work(40., {'VMEM': 6., 'MEMORY_HBM': 12.}, outputs=('result',), reads=True,
                    backing_charges=(BackingCharge('MEMORY_HBM', 256),),
                    wire=Wire(256, 40., read_key=('whole',)))
        expansion = expand_memory(work, op, plan(), [({'VMEM': 3.}, {'VMEM': 3.})] * 2,
                                  read_keys=(('line', 0), None))
        grouped = attach_memory_packets(work, expansion)
        self.assertEqual(grouped.backing_charges, work.backing_charges)
        self.assertIsNone(grouped.wire.read_key)
        parts = grouped.device_expansion.nodes
        self.assertEqual(parts[0].wire.read_key, ('line', 0))
        self.assertEqual(parts[1].wire.read_key, (27, 1, ('whole',)))
        self.assertEqual(sum(part.wire.bytes for part in parts if part.wire), 256)

    def test_incomplete_payload_geometry_does_not_fabricate_packets(self):
        p=plan();p.geometry[1]['unknown_control']=True
        self.assertIsNone(PacketQuota.certify(256, (64,192), p.issue_packets, p.geometry))
        p=plan()
        self.assertIsNone(PacketQuota.certify(320, (64,192), p.issue_packets, p.geometry))

    def test_stream_with_bounded_cta_slots_and_one_device_port(self):
        op=SimpleNamespace(uid=1); w=Work(40.,{'VMEM':6.,'MEMORY_HBM':12.},outputs=(91,),reads=True,
                                         backing_charges=(BackingCharge('MEMORY_HBM', 256),))
        w.device_expansion=expand_memory(w,op,plan(),[({'VMEM':3.},{'VMEM':3.})]*2)
        domains=[([w],1.)]
        initial, proof = device_stream(domains,2,2,1)
        self.assertEqual(proof['scheduled_ctas'],2)
        self.assertEqual(proof['source_packet_events'],2)
        self.assertGreaterEqual(initial,24.)
        t,p=device_stream(domains,4,2,1)
        self.assertEqual(p['scheduled_ctas'],4)
        self.assertEqual(p['source_packet_events'],2)
        self.assertGreaterEqual(t,48.)

    def test_first_touches_partition_uncertain_base_phase_without_dropping_bytes(self):
        traffic = Traffic(alignment=16)
        changes = []
        for start in (0, 128):
            before = dict(traffic.footprint_counts())
            traffic.add([Expr(start + 16*x) for x in range(4)], [True]*4, 16)
            changes.append(dict((phase, size - before[phase]) for phase,size in traffic.footprint_counts()))
        residue, quantity = max(traffic.footprint_counts(), key=lambda pair:(pair[1],-pair[0]))
        self.assertEqual((residue,quantity),(16,256))
        example = plan()
        example.packet_quota = PacketQuota.certify(quantity, tuple(x[residue] for x in changes), example.issue_packets, example.geometry)
        self.assertEqual(packet_proof(example),(128,128))

    def test_writeback_footprint_requires_a_common_phase_and_bounded_population(self):
        from cost_model_ttgir.models.memory_service import bounded_access_footprint

        traffic = Traffic(store=True, alignment=16)
        terms = (('tile', 512),)
        traffic.add([Expr(0, terms), Expr(8, terms)], [True, True], 8)
        self.assertEqual(bounded_access_footprint(traffic, 128, 4, 256), 64)
        self.assertIsNone(bounded_access_footprint(traffic, 128, 5, 256))
        traffic.add([Expr(0, (('another_tile', 512),))], [True], 8)
        self.assertIsNone(bounded_access_footprint(traffic, 256, 1, 256))
        uncertain = Traffic(store=True, alignment=16)
        uncertain.add([Expr(0), None], [True, True], 8)
        self.assertIsNone(bounded_access_footprint(uncertain, 256, 1, 256))

    def test_grouped_access_is_still_scheduled_when_split_is_unavailable(self):
        work = Work(40.,{'VMEM':6.,'MEMORY_HBM':12.},reads=True)
        _, witness = device_stream([([work],1.)],4,2,1)
        self.assertEqual(witness['scheduled_ctas'],4)
        self.assertEqual(witness['source_packet_events'],0)
