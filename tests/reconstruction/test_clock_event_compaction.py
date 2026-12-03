"""Contract only clock algebra, never discard a physical device event."""
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import (Timeline, _replay_device_graphs, bind_wire_graphs,
                                          clock_event_count, compact_clock_events,
                                          replay_cohort, replay_streaming_device)
from cost_model_ttgir.core.clock_rows import ClockRows
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_read_reuse import ReadScope


def materialized_events(events):
    kept, origins = compact_clock_events(events)
    indices = {origin: i for i, origin in enumerate(origins)}
    return [({indices[parent]: lag for parent, lag in row.items()}, ports) for row, ports in kept]


def unchanged(events, **_):
    return events, tuple(range(len(events)))


class CompactClockReplay(unittest.TestCase):
    def test_reused_contracted_range_preserves_weights_and_uses_its_own_parent_table(self):
        clocks = ClockRows()
        original = {i: float(i % 7) for i in range(128)}
        row = clocks.pack(original)
        removed = [None] * len(original)
        removed[42] = {5: 3., 9: 8.}
        removed[114] = {2: 6., 13: 7.}
        masks = [0, 1 << 10, 0, 1 << 18]
        expected = original.copy()
        for origin in (42, 114):
            lag = expected.pop(origin)
            for parent, weight in removed[origin].items():
                expected[parent] = max(expected[parent], weight + lag)
        self.assertEqual(dict(clocks.contract(row, removed, masks)), expected)
        self.assertEqual(dict(clocks.contract(row, removed, masks)), expected)
        changed = removed.copy()
        changed[42] = {5: 100.}
        result = dict(clocks.contract(row, changed, masks))
        self.assertEqual(result[5], 100. + original[42])
        self.assertEqual(result[9], original[9])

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

    def test_deferred_count_preserves_the_original_contraction_budget(self):
        clocks = ClockRows()
        timeline = Timeline([])
        events = [({}, ())]
        previous = 0
        for i in range(400):
            events.append(({0: float(i % 23)}, (('VALU', .1),)))
            events.append((clocks.pack({previous: 0., len(events) - 1: float(i % 13)}), ()))
            previous = len(events) - 1
        events.append(({previous: 0.}, ()))
        timeline.events = events
        with patch('cost_model_ttgir.core.calendar._DENSE_CONTRACTION_EDGES', 1):
            original = timeline.graph(compact=True)
            deferred = timeline.graph(compact=True, defer_zero=True)
        self.assertIsNotNone(deferred[0].deferred)
        self.assertGreater(len(deferred[1]), len(original[1]))
        self.assertGreater(clock_event_count(original), 450)
        self.assertEqual(clock_event_count(deferred), clock_event_count(original))
        a, _ = replay_cohort([original], [1.], 2, 2)
        b, _ = replay_cohort([deferred], [1.], 2, 2)
        self.assertEqual(a.hex(), b.hex())

    def test_deferred_joins_preserve_contracted_wire_minima_and_replay(self):
        clocks = ClockRows()
        timeline = Timeline([], device_queue=True)
        first, second = (('MEMORY_HBM', .121),), (('MEMORY_HBM', .133),)
        local = (('VALU', .25),)
        events = [({}, ()), ({0: 0.}, first)]
        events.extend(({i - 1 if i > 2 else 0: .036}, local) for i in range(2, 135))
        join = len(events)
        events.append((clocks.pack({1: .125, **{i: .084 for i in range(2, join)}}), ()))
        events.append(({join: 0., 1: 8.}, second))
        events.append(({join + 1: 8.}, ()))
        timeline.events = events
        wire = Wire(64, 8., read_key='same line', read_scope=ReadScope.LAUNCH, l2_reply_ticks=.51)
        timeline.wire_events = {id(first): wire, id(second): wire}

        with patch('cost_model_ttgir.core.calendar._DENSE_CONTRACTION_EDGES', 1):
            original = timeline.graph(compact=True)
            deferred = timeline.graph(compact=True, defer_zero=True)

        self.assertIsNotNone(deferred[0].deferred)
        self.assertEqual(clock_event_count(original), clock_event_count(deferred))
        self.assertEqual(deferred[0].lag_minima([1]), {1: 8.})
        # The early use at the join is absorbed by the direct lag of 8 at
        # the same reader. Either inspecting raw arcs or taking their min
        # before contraction would disable the qualified L2 responses.
        for blocks, units, resident in ((2, 2, 1), (8, 3, 2)):
            results = []
            for graph in (original, deferred):
                wires, identities = bind_wire_graphs([timeline], [graph])
                self.assertEqual(identities, 1)
                self.assertTrue(all(w.l2_reply_ticks == .51 for w in wires[0].values()))
                results.append(_replay_device_graphs([(graph,)], [blocks], units, resident, 0, wires,
                                                      read_capacity=512, l2_rate=.003))
            self.assertEqual(results[0][0].hex(), results[1][0].hex())
            self.assertEqual(results[0][1], results[1][1])
            self.assertGreater(results[1][1]['l2_response_retimed_reads'], 0)

        events[join + 1] = ({join: .027, 1: 8.}, second)
        with patch('cost_model_ttgir.core.calendar._DENSE_CONTRACTION_EDGES', 1):
            unsupported = timeline.graph(compact=True, defer_zero=True)
        self.assertIsNone(unsupported[0].deferred)

    def test_merged_cta_frontier_matches_the_full_fifo_replay(self):
        first=Work(40.,{'VMEM':4.,'MEMORY_HBM':12.},outputs=('a',))
        other=Work(30.,{'VALU':3.},outputs=('b',))
        last=Work(50.,{'LDS_MEMORY':20.},inputs=('a','b'))
        domains=[([first,other,last],.6),([other,first,last],.4)]
        reduced, proof=replay_streaming_device(domains,17,4,2)
        with patch('cost_model_ttgir.core.calendar.compact_clock_events', side_effect=unchanged):
            reference, _=replay_streaming_device(domains,17,4,2)
        self.assertGreater(proof['uncompressed_events'],proof['estimated_dispatch_events'])
        self.assertEqual(reduced,reference)

    def test_forwarding_clock_joins_preserves_shared_port_admissions_and_refills(self):
        from cost_model_ttgir.core.calendar import ActiveCTA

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
        with patch('cost_model_ttgir.core.calendar.compact_clock_events', side_effect=unchanged):
            fast, proof = replay_streaming_device(domains, 11, 3, 2, read_capacity=512, l2_rate=1. / 64)
            with patch('cost_model_ttgir.core.calendar.ready_successors', schedule_every_event), \
                    patch('cost_model_ttgir.core.calendar.clock_state', full_state):
                old, original = replay_streaming_device(domains, 11, 3, 2, read_capacity=512, l2_rate=1. / 64)
        self.assertEqual(fast, old)
        self.assertEqual(proof['scheduled_ctas'], 11)
        self.assertEqual(proof['stationary_read_l2_bytes'], original['stationary_read_l2_bytes'])
        self.assertEqual(proof['device_port_work'], original['device_port_work'])
        self.assertEqual(proof['resident_read_identities'], 1)
