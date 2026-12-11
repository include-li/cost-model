"""Weighted max sharing must preserve publication, not just final makespan."""
from collections import Counter
import math
import pickle
import random
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import delay, latest
from cost_model_ttgir.core.calendar import (Timeline, clock_state, device_programs, prebind_request, ready_successors,
                                          replay_cohort, serial_graph_bound, _replay_device_graphs)
from cost_model_ttgir.core.clock_factoring import MonotoneClocks, factor_clock_links
from cost_model_ttgir.core.clock_rows import ClockInputs, ClockRows, contract_dense_row, successor_links
from cost_model_ttgir.core.dispatch_program import ClockProgram, device_port, ordered_port_projection
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_read_reuse import ReadScope


def from_rows(rows, ports):
    uses = [[] for _ in rows]
    for i, row in enumerate(rows):
        for j, d in row:
            uses[j].append((i, d))
    return uses, list(map(len, rows)), ports


def dense_rows(inputs, outputs):
    # Shifting a row's index does not shift all source ranges. Keep genuine
    # weighted distinctions, sparse masks and small floating-point lags.
    rows = [()] + [((0, (i % 19) * .032),) for i in range(inputs)]
    for i in range(outputs):
        rows.append(tuple((j, (j % 29 + (i % 3 if (j+i) % 51 == 0 else 0)) * .701)
                          for j in range(1, inputs+1) if (j+i) % 73 != 0))
    return rows


class WeightedClockFactoring(unittest.TestCase):
    def test_packed_links_preserve_equal_tick_delivery_and_join_order(self):
        rows = [(), ((0, 0.),), ((0, 0.),), ((1, .25), (2, .25)),
                ((3, 0.),), ((2, .25),), ((4, 1.), (5, 1.))]
        ports = [(), (('VALU', 1.),), (('LDS_MEMORY', 1.),), (),
                 (('VALU', 1.),), (('LDS_MEMORY', 1.),), ()]
        graph = from_rows(rows, ports)
        for order in ((1, 2), (2, 1)):
            plain = clock_state(graph, None, 10., 0)
            packed = clock_state(graph, ClockProgram.compile(graph, share_clocks=False), 10., 0)
            for event in (0, *order, 4, 5):
                tick = 10. if event < 4 else 10.25
                reference = ready_successors(plain, event, tick)
                self.assertEqual(ready_successors(packed, event, tick), reference)
            self.assertEqual(reference, [(11.25, 6)])

    def test_wide_clock_joins_hold_the_same_rounded_weights(self):
        clocks = ClockRows()
        left = {i: math.nextafter(1. + i / 57, math.inf) for i in range(512)}
        right = {i: 2. ** -53 for i in range(0, 512, 44)}
        right[12] = 4.
        right[513] = 1. / 7
        base = clocks.widen(left)
        overlaid = clocks.join(base, right)
        shifted = clocks.shift(clocks.shift(overlaid, 2. ** -53), .0275)
        expected = delay(delay(latest(left, right), 2. ** -53), .0275)
        self.assertEqual(dict(shifted.items()), expected)
        self.assertEqual(shifted[513].hex(), expected[513].hex())
        self.assertIsNot(base.ranges[0], overlaid.ranges[0])
        self.assertIs(base.ranges[0].blocks[1], overlaid.ranges[0].blocks[1])
        self.assertIs(base.ranges[1], overlaid.ranges[1])
        self.assertIs(clocks.shift(overlaid, .0275).ranges[1], clocks.shift(base, .0275).ranges[1])
        restored = pickle.loads(pickle.dumps(shifted))
        self.assertEqual(dict(restored.items()), expected)
        self.assertTrue(all(region.shift_source is None for region in restored.ranges))
        self.assertTrue(all(block.shift_source is None for block in restored.iter_blocks()))

    def test_dense_contraction_releases_a_predecessor_after_its_last_reader(self):
        predecessor = ClockRows().pack({0: .13, 3: .71})
        removed = [None] * 10
        removed[5] = predecessor
        readers = [0] * len(removed)
        readers[5] = 2
        masks = [1 << 5]
        for lag, after in ((.29, predecessor), (.77, None)):
            answer = contract_dense_row({1: .1, 5: lag}, removed, masks, readers)
            self.assertEqual(answer, {1: .1, 0: .13 + lag, 3: .71 + lag})
            self.assertIs(removed[5], after)
        self.assertEqual(readers[5], 0)

    def test_wide_compaction_projection_and_replay_match_flat_edges(self):
        clocks = ClockRows()
        source = dense_rows(225, 120)
        rows = [dict(entries) for entries in source]
        ports = [()] + [(('VMEM', .125),)] * 225
        for i in range(226, len(rows) - 1):
            # Local issue is chained through a pure clock. Original IDs and
            # weighted maxima must survive clock contraction and projection.
            if i > 226:
                rows[i][i - 1] = .01325
            ports.append(() if i % 3 == 1 else (('VALU', .201),))
        rows[-1][len(rows) - 2] = .05
        ports.append(())
        flat = Timeline([])
        flat.events = list(zip(rows, ports))
        compressed = Timeline([])
        compressed.events = [(clocks.widen(row), port) for row, port in flat.events]
        with patch('cost_model_ttgir.core.clock_rows._WIDE_ROW', math.inf):
            expected = flat.graph(compact=True)
        actual = compressed.graph(compact=True)
        self.assertIsInstance(actual[0], ClockInputs)
        self.assertEqual(successor_links(actual[0].rows, actual[0].indices), expected[0])
        self.assertEqual(actual[1:], expected[1:])
        bound = serial_graph_bound(expected)
        self.assertEqual(serial_graph_bound(actual), bound)
        for graph in (actual, expected):
            self.assertEqual(serial_graph_bound(graph, limit=bound), bound)
            self.assertIsNone(serial_graph_bound(graph, limit=bound - 1))
        with patch('cost_model_ttgir.core.calendar._DENSE_CONTRACTION_EDGES', 1):
            scratch = compressed.graph(compact=True)
        self.assertEqual(successor_links(scratch[0].rows, scratch[0].indices), expected[0])
        self.assertEqual(scratch[1:], expected[1:])

        expected = ordered_port_projection(expected, {'VALU'})
        actual = ordered_port_projection(actual, {'VALU'})
        self.assertEqual(successor_links(actual[0].rows, actual[0].indices), expected[0])
        self.assertEqual(actual[1:], expected[1:])
        reference = _replay_device_graphs([(expected,)], [12], 6, 2, 0, [])
        with patch('cost_model_ttgir.core.clock_factoring._DOMINANCE_MIN_EDGES', 1):
            result = _replay_device_graphs([(actual,)], [12], 6, 2, 0, [])
        self.assertEqual(result[0].hex(), reference[0].hex())
        self.assertEqual(result[1], reference[1])

    def test_clock_dominance_stops_at_a_potentially_retimed_response(self):
        entries = ((0, 1.), (1, 9.), (2, 3.), (3, 4.), (4, 5.))
        clocks = ClockRows()
        final = clocks.pack(dict(entries))
        ids = tuple(range(6))
        inputs = ClockInputs(({}, {0: 1.}, {1: 0.}, {2: 7.}, {3: 0.}, final), ids, ids)
        ports = [(), (), (), (('MEMORY_HBM', 1.),), (('VMEM', 2.),), ()]
        proof = MonotoneClocks(inputs, ports, device_port)
        self.assertEqual(proof.prune(next(final.iter_blocks())), ((1, 9.), (2, 3.), (4, 5.)))

    def test_wider_dominance_reuses_cross_block_order_with_a_memory_cut(self):
        clocks = ClockRows()
        entries = ((12, .8), (33, 1.1), (58, 1.2), (78, 2.7))
        chain = tuple({i - 1: .125} for i in range(1, 80))
        ids = tuple(range(81))
        inputs = ClockInputs(({}, *chain, clocks.pack(dict(entries))), ids, ids)
        ports = [()] + [(('VALU', .2),)] * 79 + [()]
        ports[37] = (('MEMORY_HBM', 1.),)
        proof = MonotoneClocks(inputs, ports, device_port, range_bits=8)
        self.assertEqual(proof.prune_range(entries), ((33, 1.1), (78, 2.7)))
        proof = MonotoneClocks(inputs, ports, device_port, range_bits=8, cut_events=())
        self.assertEqual(proof.prune_range(entries), ((78, 2.7),))

    def test_shifted_range_frontier_preserves_replay_when_weights_round_to_ties(self):
        clocks = ClockRows()
        parent_count = 290
        source = clocks.pack({i: (i % 3) / 64. for i in range(parent_count)})
        outputs = [clocks.shift(source, amount) for amount in (.13, 2. ** 48, .19, 2. ** 48, .17)]
        self.assertEqual(len(set(outputs[1].values())), 1)
        self.assertIs(outputs[1].ranges[0].shift_source, source.ranges[0])
        rows = ({}, *({i - 1: .125} for i in range(1, parent_count)), *outputs,
                {i: .07 for i in range(parent_count, parent_count + len(outputs))})
        ids = tuple(range(len(rows)))
        ports = [()] + [(('VALU', .131),)] * (len(rows) - 2) + [()]
        pending = list(map(len, rows))
        compact = ClockInputs(rows, ids, ids), pending, ports
        flat = successor_links(rows), pending, ports
        with patch('cost_model_ttgir.core.clock_factoring._MIN_EDGES', 1), patch(
                'cost_model_ttgir.core.clock_factoring._DOMINANCE_MIN_EDGES', 1):
            program = ClockProgram.compile(compact, cut_events=())
        self.assertLess(sum(map(len, program.links)), sum(pending))
        reference = _replay_device_graphs([(flat,)], [4], 2, 2, 0, [], programs=([(flat,)], [None]))
        observed = _replay_device_graphs([(compact,)], [4], 2, 2, 0, [], programs=([(compact,)], [program]))
        self.assertEqual(observed[0].hex(), reference[0].hex())
        self.assertEqual(observed[1], reference[1])

    def test_device_program_cuts_only_where_the_bound_reply_can_move_backwards(self):
        wire = Wire(64, 4., read_key='same line', l2_reply_ticks=1.)
        earlier = prebind_request('MEMORY_HBM', 1., wire, 1, 0, True, 2. / 64, ())
        replicas = prebind_request('MEMORY_HBM', 1., wire, 3, 0, True, 2. / 64, ())
        self.assertTrue(earlier.can_retime_earlier)
        self.assertTrue(replicas.hot[2])
        self.assertFalse(replicas.can_retime_earlier)
        ports = [(), (('MEMORY_HBM', 1.),), (('MEMORY_HBM', 1.),), ()]
        graph = from_rows([(), ((0, 0.),), ((1, 4.),), ((2, 4.),)], ports)
        with patch.object(ClockProgram, 'compile') as compile_program:
            device_programs([(graph,)], None, None, (4,), requests=[(None, replicas, earlier, None)])
        compile_program.assert_called_once_with(graph, share_clocks=True, cut_events=frozenset({2}),
                                               reuse_shifted_values=False)

    def test_shifted_replay_can_prove_a_cached_winner_or_read_all_terms(self):
        clocks = ClockRows()
        n = 18
        for coefficient in (-1, 1):
            with self.subTest(coefficient=coefficient):
                source = clocks.pack({i: 1. + coefficient * i / 128. for i in range(1, n + 1)})
                outputs = [clocks.shift(source, amount) for amount in (.13, 2. ** 49, .19, .07, .17)]
                rows = ({}, *({0: i / 128.} for i in range(1, n + 1)), *outputs,
                        {i: .013 for i in range(n + 1, n + 1 + len(outputs))})
                ids = tuple(range(len(rows)))
                ports = [()] + [((('VALU', i), .131),) for i in range(1, n + 1)]
                ports.extend([(('VALU', .113),)] * len(outputs) + [()])
                pending = list(map(len, rows))
                compact = ClockInputs(rows, ids, ids), pending, ports
                flat = successor_links(rows), pending, ports
                with patch('cost_model_ttgir.core.clock_factoring._MIN_EDGES', 1), patch(
                        'cost_model_ttgir.core.clock_factoring._DOMINANCE_MIN_EDGES', 1):
                    program = ClockProgram.compile(compact, cut_events=(), reuse_shifted_values=True)
                self.assertIsNotNone(program.shifted)
                self.assertLess(sum(map(len, program.links)), sum(pending))
                reference = _replay_device_graphs([(flat,)], [4], 2, 2, 0, [], programs=([(flat,)], [None]))
                observed = _replay_device_graphs([(compact,)], [4], 2, 2, 0, [], programs=([(compact,)], [program]))
                self.assertEqual(observed[0].hex(), reference[0].hex())
                self.assertEqual(observed[1], reference[1])

    def test_shared_notifications_pull_weights_after_pure_clocks_and_port_waits(self):
        timeline = Timeline([])
        clocks = ClockRows()
        events = [({}, ())]
        for i in range(1, 158):
            ports = (('VALU', .131), ('LDS_MEMORY', .071)) if i % 3 == 0 else (('VALU', .19),)
            events.append(({i - 1: .032}, ports))
        pure = len(events)
        events.append((clocks.widen({i: .309 + i % 9 * .101 for i in range(1, pure)}), ()))
        for j in range(77):
            weights = {i: (i % 29 + (i + j) % 3) * .013 for i in range(1, pure)}
            weights[pure] = .733 + (j % 5) * .023
            events.append((clocks.widen(weights), (('VALU', .097),)))
        events.append(({i: .024 for i in range(pure + 1, len(events))}, ()))
        timeline.events = events
        graph = timeline.graph(compact=True)
        self.assertIsInstance(graph[0], ClockInputs)
        self.assertIsNotNone(graph[0].indices[pure])
        for count in (1, 2):
            expected, classes = replay_cohort([graph], [1.], count, count)
            states = []

            def remember(*args, **kwargs):
                state = clock_state(*args, **kwargs)
                states.append(state)
                return state

            with patch('cost_model_ttgir.core.clock_factoring._PULL_MIN_EDGES', 1), patch(
                    'cost_model_ttgir.core.calendar.clock_state', side_effect=remember):
                actual, observed = replay_cohort([graph], [1.], count, count)
            self.assertEqual(actual.hex(), expected.hex())
            self.assertEqual(observed, classes)
            self.assertEqual(len(states), count)
            self.assertTrue(all(state.program.pull for state in states))
            self.assertTrue(all(None in state.block_values for state in states))

    def test_one_reader_zero_joins_keep_rounded_values_and_publication(self):
        rows = [(), ((0, 0.),), ((0, 0.),)]
        rows.append(((1, .17), (2, .1)))
        for j in range(4, 324):
            rows.append(((1, (j % 7) * .15), (j - 1, 0.)))
        rows.append(((1, .4), (323, 0.)))
        rows.append(((324, .1),))
        ports = [(), (('MEMORY_HBM', .12),), (('VALU', .13),)]
        ports += [()] * 321 + [(('LGKM', .21),), ()]
        graph = from_rows(rows, ports)
        reference = ClockProgram.compile(graph, share_clocks=False)
        folded = ClockProgram.compile(graph)
        self.assertEqual(len(folded.links), len(reference.links))
        self.assertLess(sum(map(len, folded.links)), 10)
        for origin in (0., .728, float(1 << 30)):
            for order in ((1, 2), (2, 1)):
                slow, fast = [clock_state(graph, program, origin, 0) for program in (reference, folded)]
                stamps = {0: origin, 1: origin - .55, 2: origin + .03125}
                for event in (0, *order):
                    expected = [(t.hex(), child) for t, child in ready_successors(slow, event, stamps[event])]
                    actual = [(t.hex(), child) for t, child in ready_successors(fast, event, stamps[event])]
                    self.assertEqual(actual, expected, (origin, order, event))

    def test_factored_clock_publishes_on_the_same_original_input(self):
        rng = random.Random(403821)
        count = 210
        rows = dense_rows(count, 128)
        # A real clock-only fork and multiple readers share a nonzero tail;
        # repeated exclusive port projection can expose exactly this shape.
        j = len(rows)
        rows += [rows[-1], rows[-2] + ((j, .012345),), ((j+1, 0.),)]
        ports = [()] + [(('pipe', 1.),)] * (len(rows)-1)
        ports[j] = ()
        ports[-1] = ()
        graph = from_rows(rows, ports)
        exact = ClockProgram.compile(graph, share_clocks=False)
        fast = ClockProgram.compile(graph)
        self.assertLess(sum(map(len, fast.links)), .75 * sum(map(len, exact.links)))
        order = list(range(1, 1+count))
        rng.shuffle(order)
        for enter in (0., .728, float(1 << 30)):
            slow, quick = clock_state(graph, exact, enter, 0), clock_state(graph, fast, enter, 0)
            self.assertEqual(list(ready_successors(slow, 0, enter)), list(ready_successors(quick, 0, enter)))
            fired = Counter()
            for idx in order:
                # VS memory return can be reported before the CTA's origin.
                tick = enter + (idx % 23 - 10) * .0192
                a = sorted((child, value.hex()) for value, child in ready_successors(slow, idx, tick))
                b = sorted((child, value.hex()) for value, child in ready_successors(quick, idx, tick))
                self.assertEqual(a, b, idx)
                fired.update(child for child, _ in b)
            self.assertEqual(fired, Counter(i for i in range(count+1, len(ports)) if i != j and i != len(ports)-1))
            for i in range(count+1, len(ports)-1):
                if i == j:
                    continue
                tick = math.nextafter(enter+129., math.inf)
                self.assertEqual(list(ready_successors(slow, i, tick)), list(ready_successors(quick, i, tick)))

    def test_device_replay_dense_clocks_with_refills_and_rounded_l2_responses(self):
        count, outputs = 91, 79
        rows = dense_rows(count, outputs)
        # Keep output IDs in the same order. These are real simultaneous
        # multi-port issues, not a FIFO approximation to the original rule.
        ports = [()] + [(('MEMORY_HBM', .12),)] * count + [(('VALU', .21), ('LGKM', .22))] * outputs
        rows.append(tuple((i, (i%8)*.512) for i in range(1, len(ports))))
        ports.append(())
        graph = from_rows(rows, ports)
        wires = {i: Wire(64, 1.0043, read_key=('shared', i%3), read_scope=ReadScope.LAUNCH, l2_reply_ticks=.33)
                 for i in range(1, count+1)}
        for blocks, cu, resident in ((13, 4, 2), (16, 16, 1)):
            with self.subTest(blocks=blocks):
                # Keep a completed fill resident across the early cold burst.
                # A 192 B window only fits one physical replica request and
                # cannot exercise the hot response after that burst.
                kw = dict(read_capacity=1 << 20, l2_rate=.0031, replicas=2)
                args = ([(graph,)], [blocks], cu, resident, 0, [wires])
                ref_program = ClockProgram.compile(graph, share_clocks=False)
                real = ordered_port_projection(graph, {'VALU', 'LGKM'}) if blocks == cu else graph
                slow = _replay_device_graphs(*args, **kw, programs=([(real,)], [ClockProgram.compile(real, share_clocks=False)]))
                fast = _replay_device_graphs(*args, **kw)
                self.assertEqual(fast[0].hex(), slow[0].hex())
                self.assertEqual(fast[1], slow[1])
                self.assertGreater(fast[1]['stationary_read_l2_bytes'], 0)
                self.assertGreater(fast[1]['l2_response_retimed_reads'], 0)
                self.assertLess(sum(map(len, ClockProgram.compile(real).links)), sum(map(len, ref_program.links)))

    def test_only_profitable_canonical_groups_are_kept(self):
        with patch('cost_model_ttgir.core.clock_factoring._MIN_EDGES', 1):
            # Unique weights (or changed membership) do not introduce a
            # similar-looking dependency in place of the original relation.
            rows = [()] + [((0, 0.),)] * 5 + [tuple((j, float(i*j)) for j in range(1,6)) for i in range(1,11)]
            uses, indegrees, _ = from_rows(rows, [()] * len(rows))
            self.assertIsNone(factor_clock_links(uses, indegrees))
            uses[5].append((3, 0.))
            indegrees[3] += 1
            self.assertIsNone(factor_clock_links(uses, indegrees))
