"""Clock witnesses for two logical waves competing on one SIMD slot."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Loop, Work
from cost_model_mix.core.calendar import replay
from cost_model_mix.core.dispatch import WavePlacement
from cost_model_mix.core.source_device_packets import expose_packets
from cost_model_mix.core.source_wave_frontier import _same_wave_view, expose_wave_frontiers
from cost_model_mix.models.ttgir.linear_layout import LinearLayout


class WaveLocalFrontier(unittest.TestCase):
    def test_sibling_wave_does_not_hold_a_ready_consumer(self):
        def valu(inputs, output, wave):
            return Work(6., {'VALU': 2.}, inputs, (output,), issue={'VALU': 2.},
                        logical_wave=wave, wave_services=(('VALU', wave, 2.),))

        nodes = [Work(20., outputs=('late',)),
                 valu((), 'early_result', 0), valu(('late',), 'late_result', 1),
                 valu(('early_result',), 'early_user', 0),
                 valu(('late_result',), 'late_user', 1),
                 Work(30., inputs=('early_user',))]
        placement = WavePlacement(1, 2, 1.)
        score, _ = replay([(nodes, 1.)], 1, 1, placement=placement)
        # Early wave's second VALU returns at 12. It can start its tail
        # while the second wave is still waiting for its input at 20.
        self.assertEqual(score, 42.)
        grouped = [replace(node, logical_wave=None) for node in nodes]
        self.assertEqual(replay([(grouped, 1.)], 1, 1, placement=placement)[0], 58.)

    def test_broadcast_proof_preserves_the_wave_coordinate(self):
        src = LinearLayout((2, 1), ((), ((1, 0),), ((0, 0),), ()))
        dst = LinearLayout((2, 4), ((), ((1, 0),), ((0, 2),), ()))
        typ = lambda label: SimpleNamespace(storage='register', label=label)
        op = SimpleNamespace(opcode='tt.broadcast', operands=(SimpleNamespace(typ=typ('source')),),
                             results=(SimpleNamespace(typ=typ('dest')),))
        layouts = {'source': src, 'dest': dst}
        hw = SimpleNamespace(layout=lambda t: layouts[t.label])
        self.assertTrue(_same_wave_view(hw, op))
        layouts['dest'] = LinearLayout((2, 4), ((), ((1, 0),), ((1, 2),), ()))
        self.assertFalse(_same_wave_view(hw, op))

    def test_wait_zero_keeps_latest_wave_and_loop_carry_whole(self):
        scalar = SimpleNamespace(shape=(), layout=None)
        value = lambda uid: SimpleNamespace(uid=uid, typ=scalar)
        op = SimpleNamespace(uid=1, opcode='tt.reduce', operands=(value('in'),), results=(value('next'),))
        plan = SimpleNamespace(geometry=[{'cross_wave_extent': 1}], scratch_bytes=0, ordered_phases=())
        reduce = Work(8., {'LGKM': 4.}, ('in',), ('next',), issue={'LGKM': 4.}, request='lgkm',
                      wave_services=(('LGKM', 0, 2.), ('LGKM', 1, 2.)), source_operation=1,
                      source_lowering=(op, plan))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(op,)))
        barrier = Work(3., waits=(('lgkm', 0),), barrier=True, barrier_scope='lds_publication')
        loop = Loop([reduce, barrier], 2, (('in', 'seed', 'next', 'result'),))
        proof = []
        grouped = [(expose_wave_frontiers(hw, [loop], proof, 1), 1.)]
        fine, _ = expose_packets(grouped)
        self.assertEqual(len(proof), 1)
        self.assertEqual(replay(fine, 1, 1, expose_loops=True, placement=WavePlacement(1, 2, 1.))[0], 26.)
        for reject in ([reduce, replace(barrier, waits=(('lgkm', 1),))],
                       [replace(reduce, source_lowering=(op, replace_geometry(plan, 2))), barrier]):
            self.assertIsNone(expose_wave_frontiers(hw, reject, [], 1)[0].device_expansion)


def replace_geometry(plan, waves):
    return SimpleNamespace(**dict(vars(plan), geometry=[{'cross_wave_extent': waves}]))
