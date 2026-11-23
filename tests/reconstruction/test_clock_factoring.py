"""Weighted max sharing must preserve publication, not just final makespan."""
from collections import Counter
import math
import random
import unittest
from unittest.mock import patch

from cost_model_mix.core.calendar import clock_state, ready_successors, _replay_device_graphs
from cost_model_mix.core.clock_factoring import factor_clock_links
from cost_model_mix.core.dispatch_program import ClockProgram, ordered_port_projection
from cost_model_mix.core.source_cache_replay import Wire
from cost_model_mix.core.source_read_reuse import ReadScope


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
        with patch('cost_model_mix.core.clock_factoring._MIN_EDGES', 1):
            # Unique weights (or changed membership) do not introduce a
            # similar-looking dependency in place of the original relation.
            rows = [()] + [((0, 0.),)] * 5 + [tuple((j, float(i*j)) for j in range(1,6)) for i in range(1,11)]
            uses, indegrees, _ = from_rows(rows, [()] * len(rows))
            self.assertIsNone(factor_clock_links(uses, indegrees))
            uses[5].append((3, 0.))
            indegrees[3] += 1
            self.assertIsNone(factor_clock_links(uses, indegrees))
