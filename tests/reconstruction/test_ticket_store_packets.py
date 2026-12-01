"""Wave-store fragments may arrive early but cannot retire an alias early."""
import unittest
from dataclasses import replace

from cost_model_ttgir.core.algebra import Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_ticket_packets import TicketPacket, expand_ticket_scatter


class TicketStoreCalendarTests(unittest.TestCase):
    def example(self):
        region = Region('shared:9', (((), 0, 32),), True)
        parents = ('address', 'mask')
        packets = tuple(TicketPacket(0, w, 2., 5., 8., 3.) for w in range(2))
        store = Work(8., {'LDS_MEMORY':10., 'LGKM':2.}, parents, memory=region, writes=True,
                     request='lgkm', shared_allocations=('shared:9',), source_operation=21,
                     wave_services=(('LGKM',0,2.),('LGKM',1,2.)), lds_ticket_packets=packets,
                     ticket_store_bank_guard=True)
        return region, store

    def test_fragmented_memory_effect_keeps_full_alias_and_queue_wait(self):
        region, store = self.example()
        expansion = expand_ticket_scatter(store, {'address'})
        self.assertIsNotNone(expansion)
        parts = expansion.nodes
        self.assertEqual(work_totals(parts), store.services)
        self.assertEqual([p.memory for p in parts], [region,'','',region])
        self.assertEqual([p.request for p in parts], ['', 'lgkm', 'lgkm', ''])
        ready = [Work(0., outputs=(('wave-value','address',0),)),
                 Work(40., outputs=(('wave-value','address',1),)), Work(0.,outputs=('mask',)),
                 Work(10., memory=region, reads=True)]
        aliased_reader = Work(20., memory=region, reads=True)
        explicit_wait = Work(20., barrier=True, waits=(('lgkm',0),), barrier_scope='lds_publication')
        placement = WavePlacement(2,2,2.)
        for consumer in (aliased_reader, explicit_wait):
            self.assertEqual(replay([([*ready, *parts, consumer],1.)],1,1,placement=placement)[0],68.)

    def test_store_with_unproved_wave_inputs_or_service_work_does_not_split(self):
        _, store = self.example()
        self.assertIsNone(expand_ticket_scatter(store, set()))
        self.assertIsNone(expand_ticket_scatter(replace(store, services={'LDS_MEMORY':8.,'LGKM':2.}), {'address'}))

    def test_mixed_ready_store_is_not_an_independent_backend_port(self):
        region, store = self.example()
        port = 'LDS_ATOMIC_SHARED'
        older_atomic = Work(70., {port: 64.}, issue={port: 64.}, request='lgkm')
        ready = [Work(5., outputs=(('wave-value','address',0), ('wave-value','address',1))),
                 Work(0.,outputs=('mask',))]
        pieces = expand_ticket_scatter(store, {'address'}).nodes
        consume = Work(20., memory=region, reads=True)
        # Backend ticket work waits sixty-four ticks of service, not the
        # arbitrary seventy-tick atomic completion. Without this guard the
        # aliased consumer could complete before the older atomic return.
        score, _ = replay([([older_atomic, *ready, *pieces, consume], 1.)], 1, 1,
                          placement=WavePlacement(2,2,2.))
        self.assertEqual(score, 97.)
