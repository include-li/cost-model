"""Disjoint packet data may issue early without exposing partial aliases."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Schedule, Work, work_totals
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_store_frontier import expose_store_packets, store_frontier
from cost_model_ttgir.models.memory_service import BackingCharge
from cost_model_ttgir.models.ttgir.memory_access import PacketQuota
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


def fixture(overlap=False):
    op = SimpleNamespace(opcode='hcug.buffer_store', uid=3, attrs={})
    first = {'register_group': 0, 'vector_elements': 2, 'plan': Plan(latency=50., demand={'VMEM': 1.})}
    second = {'register_group': 2, 'vector_elements': 2, 'plan': Plan(latency=50., demand={'VMEM': 1.})}
    plan = Plan(issue_packets=[first, second], packet_quota=PacketQuota(128, (64, 64)), geometry=[
        dict(register_group=r, waves=[{'active_lanes': 64}], address_ranges_complete=True,
             address_ranges=[dict(terms=[('pid',128)], lower=off, upper=off+64)])
        for r,off in ((0, 0), (2, 48 if overlap else 64))])
    store = Work(50., {'VMEM': 2., 'MEMORY_HBM': 4.}, ('whole', 'ptr', 'offset'), writes=True,
                 source='store', memory='global:a', counter='vmem', wire=Wire(128, 50.),
                 backing_charges=(BackingCharge('MEMORY_HBM', 128),), source_lowering=(op, plan))
    hw = SimpleNamespace(service_waves=1., p=SimpleNamespace(warps=1))
    return hw, store


def norm(hw, part, waves, limit):
    return part.demand


class StorePackets(unittest.TestCase):
    def test_memory_region_remains_owned_before_and_after_both_requests(self):
        hw, store = fixture()
        proof = store_frontier(hw, store, {(0,1):'a', (2,3):'b'}, None, norm)
        self.assertIsNotNone(proof)
        self.assertEqual(work_totals(proof.nodes), work_totals([store]))
        self.assertEqual(sum(n.wire.bytes for n in proof.nodes if n.wire), 128)
        self.assertTrue(all(n.wire is None for n in proof.nodes if n.writes))
        old_read = Work(25., memory='global:a', reads=True)
        ready_a = Work(10., outputs=('a',))
        ready_b = Work(40., outputs=('b',))
        consumer = Work(10., memory='global:a', reads=True, outputs=('done',))
        clock = Schedule(trace_events=True)
        clock.run([old_read, ready_a, ready_b, *proof.nodes, consumer])
        events = [event for event in clock.execution_events if event.resource == 'VMEM']
        self.assertEqual([event.start for event in events], [25., 40.])
        self.assertEqual(max(clock.values['done'].values()), 100.)

    def test_no_rewrite_for_overlapping_address_envelopes_or_incomplete_value_groups(self):
        hw, store = fixture(overlap=True)
        self.assertIsNone(store_frontier(hw, store, {(0,1):'a', (2,3):'b'}, None, norm))
        hw, store = fixture()
        self.assertIsNone(store_frontier(hw, store, {(0,1):'a'}, None, norm))

    def test_disjoint_packets_enqueue_without_waiting_for_one_another(self):
        hw, store = fixture()
        evidence = []
        (result,) = expose_store_packets(hw, [store], evidence, None, norm)
        self.assertEqual(evidence[0]['store_packets'], 2)
        clock = Schedule(trace_events=True)
        clock.run([Work(13., outputs=('whole',)), *result.device_expansion.nodes,
                   Work(0., outputs=('done',), memory='global:a', reads=True)])
        events = [event for event in clock.execution_events if event.resource == 'VMEM']
        self.assertEqual([event.start for event in events], [13., 14.])
        self.assertEqual(max(clock.values['done'].values()), 65.)

    def test_store_witness_is_kept_for_a_possible_reload(self):
        hw, store = fixture()
        store = replace(store, memory=Region('global:a', (((), 0, 128),), True),
                        wire=replace(store.wire, kind='buffer_store'))
        read = Work(0., reads=True, memory=store.memory, wire=Wire(64, 0., 'global_load'))
        with_reader = expose_store_packets(hw, [store, read], [], None, norm)
        self.assertIs(with_reader[0], store)
        (without_reader,) = expose_store_packets(hw, [store], [], None, norm)
        self.assertIsNotNone(without_reader.device_expansion)
