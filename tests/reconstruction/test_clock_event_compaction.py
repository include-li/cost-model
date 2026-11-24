"""Contract only clock algebra, never discard a physical device event."""
import unittest
from unittest.mock import patch

from cost_model_mix.core.algebra import Work
from cost_model_mix.core.calendar import compact_clock_events, replay_streaming_device
from cost_model_mix.core.source_cache_replay import Wire


def materialized_events(events):
    kept, origins = compact_clock_events(events)
    indices = {origin: i for i, origin in enumerate(origins)}
    return [({indices[parent]: lag for parent, lag in row.items()}, ports) for row, ports in kept]


def unchanged(events):
    return events, tuple(range(len(events)))


class CompactClockReplay(unittest.TestCase):
    def test_max_plus_substitution_preserves_delays_and_retirement(self):
        events = [({},()), ({0:3.},(('VMEM',2.),)), ({0:10.,1:8.},()),
                  ({1:5.,2:7.},(('MEMORY_HBM',4.),)), ({2:10.,3:28.},())]
        self.assertEqual(materialized_events(events), [({},()),events[1],
                         ({0:17.,1:15.},events[3][1]),({0:20.,1:18.,2:28.},())])

    def test_does_not_duplicate_dense_interaction_graph(self):
        svc=(('VALU',1.),)
        events=[({},()),*[( {0:0.},svc) for _ in range(4)], ({1:4.,2:8.,3:12.,4:16.},()),
                *[({5:5.},svc) for _ in range(4)],({6:1.,7:1.,8:1.,9:1.},())]
        self.assertEqual(materialized_events(events),events)

    def test_long_accumulator_keeps_sparse_joins_after_its_work_budget(self):
        # Repeatedly eliminating one-reader maxima would grow each next
        # predecessor set by one, then copy all previous entries again.
        events = [({}, ())]
        previous = 0
        for i in range(400):
            events.append(({0: float(i % 23)}, (('VALU', 1.),)))
            events.append(({previous: 0., len(events) - 1: float(i % 13)}, ()))
            previous = len(events) - 1
        events.append(({previous: 1.}, ()))
        reduced = materialized_events(events)
        self.assertGreater(len(reduced), 450)
        self.assertLess(max(len(clock) for clock, _ in reduced), 128)

        def finish(graph):
            ticks = []
            for incoming, _ in graph:
                ticks.append(max((ticks[k] + t for k, t in incoming.items()), default=0.))
            return ticks[-1]

        self.assertEqual(finish(reduced), finish(events))

    def test_merged_cta_frontier_matches_the_full_fifo_replay(self):
        first=Work(40.,{'VMEM':4.,'MEMORY_HBM':12.},outputs=('a',))
        other=Work(30.,{'VALU':3.},outputs=('b',))
        last=Work(50.,{'LDS_MEMORY':20.},inputs=('a','b'))
        domains=[([first,other,last],.6),([other,first,last],.4)]
        reduced, proof=replay_streaming_device(domains,17,4,2)
        with patch('cost_model_mix.core.calendar.compact_clock_events', side_effect=unchanged):
            reference, _=replay_streaming_device(domains,17,4,2)
        self.assertGreater(proof['uncompressed_events'],proof['estimated_dispatch_events'])
        self.assertEqual(reduced,reference)

    def test_forwarding_clock_joins_preserves_shared_port_admissions_and_refills(self):
        from cost_model_mix.core.calendar import ActiveCTA

        def full_state(graph, program, time, slot):
            return ActiveCTA(graph, graph[1].copy(), [time] * len(graph[1]), slot)

        def schedule_every_event(state, index, tick):
            for child, delta in state.graph[0][index]:
                state.arrivals[child] = max(state.arrivals[child], tick + delta)
                state.pending[child] -= 1
                if not state.pending[child]:
                    yield state.arrivals[child], child

        wire = Wire(64, 9., read_key=('immutable', 0))
        common = Work(9., {'MEMORY_HBM': 4.}, outputs=('a',), reads=True, wire=wire)
        independent = Work(13., {'VALU': 2.}, outputs=('b',))
        join = Work(3., inputs=('a', 'b'), outputs=('key',))
        following = Work(9., {'MEMORY_HBM': 4.}, inputs=('key',), reads=True, wire=wire)
        domains = [([common, independent, join, following], .6),
                   ([independent, common, join, following], .4)]
        with patch('cost_model_mix.core.calendar.compact_clock_events', side_effect=unchanged):
            fast, proof = replay_streaming_device(domains, 11, 3, 2, read_capacity=512, l2_rate=1. / 64)
            with patch('cost_model_mix.core.calendar.ready_successors', schedule_every_event), \
                    patch('cost_model_mix.core.calendar.clock_state', full_state):
                old, original = replay_streaming_device(domains, 11, 3, 2, read_capacity=512, l2_rate=1. / 64)
        self.assertEqual(fast, old)
        self.assertEqual(proof['scheduled_ctas'], 11)
        self.assertEqual(proof['stationary_read_l2_bytes'], original['stationary_read_l2_bytes'])
        self.assertEqual(proof['device_port_work'], original['device_port_work'])
        self.assertEqual(proof['resident_read_identities'], 1)
