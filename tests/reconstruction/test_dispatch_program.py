"""Compare the compiled dispatch to the original dense-frontier replay."""
import random
import unittest
from unittest.mock import patch

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.calendar import (ActiveCTA, Timeline, replay_streaming_device)
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.dispatch_program import bind_port_indices, exclusive_ports, ordered_port_projection
from cost_model_ttgir.core.source_cache_replay import Wire
from cost_model_ttgir.core.source_read_reuse import ReadScope


def dense_state(graph, program, time, slot):
    return ActiveCTA(graph, graph[1].copy(), [time] * len(graph[1]), slot)


class ReplayProgram(unittest.TestCase):
    def test_indexed_ports_share_only_identical_physical_resources(self):
        g = (None, None, ((), ((('VALU', 0), 1.), ('LGKM', 2.)), ()))
        h = (None, None, ((), ((('VALU', 1), 3.), ('LGKM', 4.)), ()))
        bound, count = bind_port_indices([(g, h), (h, g)])
        self.assertEqual(count, 3)
        first = bound[0][0][2]
        other = bound[0][1][2]
        self.assertEqual(first, ((), ((0, 1.), (1, 2.)), ()))
        self.assertEqual(other, ((), ((2, 3.), (1, 4.)), ()))
        self.assertIs(first, bound[1][1][2])
        self.assertIs(other, bound[1][0][2])

    def test_projection_removes_only_ordered_and_isolated_ports(self):
        # Local port A is ordered but the last issue tail exceeds retirement.
        # The final port tail must survive projection exactly, without a new
        # resource reservation. Independent contenders at B must remain.
        nodes = [Work(2., {'A': 10.}, outputs=(1,)),
                 Work(1., {'A': 6.}, (1,), (2,)),
                 Work(1., {'B': 2.}, outputs=(3,), logical_wave=0,
                      wave_services=(('B', 0, 2.),)),
                 Work(1., {'B': 2.}, outputs=(4,), logical_wave=1,
                      wave_services=(('B', 1, 2.),)),
                 Work(1., {'MEMORY_HBM': 2.}, (2, 3, 4), (5,))]
        place = WavePlacement(1, 2, 1.)
        graph = Timeline(nodes, placement=place, device_queue=True).graph(compact=True)
        new = ordered_port_projection(graph, exclusive_ports([graph], 1, place))
        ports = [port for entries in new[2] for port, _ in entries]
        self.assertIn('MEMORY_HBM', ports)
        self.assertNotIn('A', ports)
        self.assertIn(('B', 0), ports)
        self.assertEqual(len(graph[1]), len(new[1]))

    def test_coissued_family_is_not_partially_projected(self):
        uses = [[(1, 0.), (2, 0.)], [(3, 0.)], [(3, 0.)], []]
        graph = uses, [0, 1, 1, 2], [(), (('A', 1.), ('B', 1.)), (('B', 1.),), ()]
        self.assertIs(ordered_port_projection(graph, {'A', 'B'}), graph)

    def test_latest_port_ancestors_can_come_from_different_branches(self):
        a, b = 'A', ('VALU', 2)
        uses = [[(1, 0.), (2, 0.)], [(3, 0.), (6, 0.)], [(4, 0.), (5, 0.)],
                [(5, 0.)], [(6, 0.)], [(7, 0.)], [(7, 0.)], [(8, 0.)], []]
        ports = [(), ((a, 1.),), ((b, 2.),), ((a, 3.),), ((b, 4.),),
                 (), (), ((a, 5.), (b, 6.)), ()]
        graph = uses, [0, 1, 1, 1, 1, 2, 2, 2, 1], ports
        projected = ordered_port_projection(graph, {a, b})
        # The first branch proves A at 3 and the second proves B at 4.
        self.assertEqual(projected[2], [()] * len(ports))
        self.assertIn((7, 3.), projected[0][3])
        self.assertIn((7, 4.), projected[0][4])
        self.assertIn((8, 6.), projected[0][7])

    def test_tied_immutable_responses_keep_old_bytes_and_tail(self):
        n1 = Work(7., {'MEMORY_HBM': 1.2, 'VMEM': .4}, outputs=(1,), reads=True,
                  wire=Wire(64, 7., read_key='line', read_scope=ReadScope.LAUNCH))
        n2 = Work(0.1, {'VALU': 1.7}, inputs=(1,), outputs=(2,))
        n3 = Work(7., {'MEMORY_HBM': 1.2, 'VMEM': .4}, inputs=(2,), reads=True,
                  wire=Wire(64, 7., read_key='line', read_scope=ReadScope.LAUNCH))
        variants = [([n1, n2, n3], 1.)]
        args = (variants, 4, 4, 1)
        kw = dict(read_capacity=512, l2_rate=.1 / 64, placement=WavePlacement(4, 1, 1.))
        score, computed = replay_streaming_device(*args, **kw)
        with patch('cost_model_ttgir.core.calendar.ordered_port_projection', side_effect=lambda g,e:g):
            reference, old = replay_streaming_device(*args, **kw)
        self.assertEqual(score.hex(), reference.hex())
        self.assertEqual(computed, old)
        self.assertGreater(computed['stationary_read_l2_bytes'], 0)

    def test_dispatch_equivalence_at_ties_cache_response_refills_and_slot_conflicts(self):
        rng = random.Random(7695)
        for i in range(90):
            place = WavePlacement(rng.choice((1, 2, 4)), rng.choice((1, 2, 4)), 1.)
            blocks, units, slots = rng.randint(1, 10), rng.randint(1, 5), rng.randint(1, 4)
            read_capacity = rng.choice((0, 128, 192, 512))
            domains = []
            for kind in range(rng.choice((1, 2))):
                nodes = []
                for uid in range(rng.randint(4, 11)):
                    ins = tuple(p for p in range(uid) if rng.randrange(5) == 0)
                    if rng.randrange(3) == 0 or not uid:
                        tail = rng.choice((1., 2., 3.5, 9.))
                        scope = rng.choice((ReadScope.LAUNCH, ReadScope.CTA))
                        wire = Wire(64, tail, read_key=('immutable', uid % 2), read_scope=scope)
                        nodes.append(Work(tail, {'MEMORY_HBM': rng.choice((.1, .25, 1., 2.))}, ins,
                                          (uid,), reads=True, wire=wire))
                    else:
                        # Same-time work on different logical waves can share
                        # a SIMD. Retained multiport visits keep their old rule.
                        family = rng.choice(('VALU', 'VMEM', 'LGKM'))
                        wave = rng.randrange(place.waves)
                        amount = rng.choice((.1, .3, 1., 2., 5.))
                        services = {family: amount}
                        if rng.randrange(4) == 0:
                            services['SALU'] = .7
                        nodes.append(Work(rng.choice((0., .2, 1., 2.)), services, ins, (uid,),
                                          logical_wave=wave, wave_services=((family, wave, amount),)))
                domains.append((nodes, 2. if kind else 3.))
            kwargs = dict(placement=place, read_capacity=read_capacity, l2_rate=1. / 64.)
            actual, details = replay_streaming_device(domains, blocks, units, slots, **kwargs)
            with patch('cost_model_ttgir.core.calendar.clock_state', side_effect=dense_state), \
                    patch('cost_model_ttgir.core.calendar.ordered_port_projection', side_effect=lambda g, e:g):
                old, original = replay_streaming_device(domains, blocks, units, slots, **kwargs)
            self.assertEqual(float(actual).hex(), float(old).hex(), (i, domains, place, blocks, units, slots))
            self.assertEqual(details, original)
