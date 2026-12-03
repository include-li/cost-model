"""Clock witnesses for two logical waves competing on one SIMD slot."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Loop, Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_device_packets import expose_packets
from cost_model_ttgir.core.source_wave_frontier import _same_wave_view, expose_wave_frontiers
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout


class WaveLocalFrontier(unittest.TestCase):
    def test_packet_pointwise_keeps_two_readiness_spans_per_wave(self):
        from cost_model_ttgir.core.source_register_pointwise import split_packet_pointwise

        typ = SimpleNamespace(shape=(512,), layout='#blocked')
        load, wide = (SimpleNamespace(uid=i, typ=typ) for i in (1, 2))
        op = SimpleNamespace(opcode='arith.extf', operands=(load,), results=(wide,))
        row = dict(issued_waves=2, inferred_instructions_per_wave=8, price={'latency': 4., 'interval': 4.})
        plan = SimpleNamespace(lookups=(row,))
        work = Work(32., {'VALU': 64.}, (1,), (2,), source_lowering=(op, plan),
                    wave_services=(('VALU', 0, 32.), ('VALU', 1, 32.)))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2), layout=lambda _: SimpleNamespace(extent=lambda _: 8))
        first, second = (('w0a',), ('w1a',)), (('w0b',), ('w1b',))
        expansion, ready = split_packet_pointwise(hw, work, op, {1: (4, (first, second))}, {1})
        self.assertEqual(ready[0], 4)
        self.assertEqual(work_totals(expansion.nodes), work_totals([work]))
        self.assertEqual([n.inputs for n in expansion.nodes[:4]], [(t,) for t in ('w0a', 'w0b', 'w1a', 'w1b')])
        self.assertEqual([n.latency for n in expansion.nodes[:4]], [16.] * 4)

    def test_dispatch_slot_interlocks_only_the_same_wave_and_not_its_writeback(self):
        def issue(port, output, wave, latency):
            return Work(latency, {port: 1.}, outputs=(output,), issue={port: 1.},
                        logical_wave=wave, wave_services=((port, wave, 1.),))
        lhs = issue('VALU', 'alu', 0, 7.)
        rhs = issue('VMEM', 'vmem', 0, 10.)
        other_wave = replace(rhs, logical_wave=1, wave_services=(('VMEM', 1, 1.),))
        placement = WavePlacement(4, 2, 2., wave_dispatch_quantum=2.)
        same, _ = replay([([lhs, rhs], 1.)], 1, 1, placement=placement)
        independent, _ = replay([([lhs, other_wave], 1.)], 1, 1, placement=placement)
        self.assertEqual(independent, 10.)
        self.assertEqual(same, 12.)  # + dispatch slot, not + the 7 tick writeback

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

    def test_wave_private_fp_control_does_not_join_a_sibling_bundle(self):
        typ = SimpleNamespace(shape=(128,), layout='#blocked')
        op = SimpleNamespace(uid=8, opcode='arith.divf', operands=(),
                             results=(SimpleNamespace(uid=8, typ=typ),))
        prices = {'VALU': 4., 'SFU': 6.}
        claims = tuple((family, wave, amount/2) for family, amount in prices.items() for wave in range(2))
        plan = SimpleNamespace(fixed_wave_math=True)
        divide = Work(20., prices, outputs=(8,), issue=prices, wave_services=claims,
                      source_operation=8, source_lowering=(op, plan))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(op,)))
        parts = expose_wave_frontiers(hw, [divide], [], 1)[0].device_expansion.nodes
        self.assertEqual([n.logical_wave for n in parts], [0, 1, None])
        self.assertEqual([n.latency for n in parts], [20., 20., 0.])
        self.assertEqual(work_totals(parts), work_totals([divide]))
        self.assertEqual(parts[-1].inputs, parts[0].outputs + parts[1].outputs)
        unproved = replace(divide, source_lowering=(op, SimpleNamespace(fixed_wave_math=False)))
        self.assertIsNone(expose_wave_frontiers(hw, [unproved], [], 1)[0].device_expansion)

    def test_single_cta_fixed_state_uses_the_measured_dependency_circuit(self):
        from cost_model_ttgir.models.ttgir.ttgir_lowering import CircuitInstruction, ComponentCircuit

        typ = SimpleNamespace(shape=(), layout=None)
        op = SimpleNamespace(uid=8, opcode='arith.divf', operands=(),
                             results=(SimpleNamespace(uid=8, typ=typ),))
        circuit = ComponentCircuit((CircuitInstruction('VALU', 2., 4., ()),
                                    CircuitInstruction('SFU', 2., 7., (0,)),
                                    CircuitInstruction('VALU', 2., 4., (1,)),
                                    CircuitInstruction('VALU', 2., 4., (2,))), 1, 3, state_release=2)
        plan = SimpleNamespace(fixed_wave_math=True,
                               wave_steps=((4., 'VALU', 2.), (7., 'SFU', 2.), (4., 'VALU', 2.), (4., 'VALU', 2.)),
                               wave_state_release_step=2, wave_private_circuit=circuit)
        prices = {'VALU':12., 'SFU':4.}
        claims = tuple((port, wave, amount/2) for port, amount in prices.items() for wave in range(2))
        work = Work(19., prices, outputs=(8,), issue=prices, wave_services=claims,
                    source_operation=8, source_lowering=(op, plan))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(op,)), source_wave_dispatch=True,
                             single_cta_issue_detail=True)
        detail = expose_wave_frontiers(hw, [work], [], 1)[0].device_expansion.nodes
        self.assertEqual(work_totals(detail), work_totals([work]))
        self.assertEqual([w.logical_wave for w in detail if w.wave_state_release], [0, 1])
        self.assertEqual(len(detail), 11) # two four-instruction DAGs, two result aliases and a join
        for w in (0, 1):
            nodes = [node for node in detail if node.logical_wave == w]
            self.assertTrue(nodes[2].wave_state_release)
            self.assertFalse(nodes[3].wave_state_release)
            self.assertFalse(nodes[4].wave_state_release)
            for a, b in zip(nodes, nodes[1:]):
                self.assertEqual(b.inputs, a.outputs)
        hw.single_cta_issue_detail = False
        coarse = expose_wave_frontiers(hw, [work], [], 1)[0].device_expansion.nodes
        self.assertEqual(len(coarse), 9)
        self.assertEqual([i for i,v in enumerate(coarse) if v.wave_state_release], [2, 6])
        self.assertEqual(work_totals(detail), work_totals(coarse))

    def test_stateful_resource_phases_share_ports_without_releasing_wave_state(self):
        typ = SimpleNamespace(shape=(), layout=None)
        op = SimpleNamespace(uid=8, opcode='arith.divf', operands=(),
                             results=(SimpleNamespace(uid=8, typ=typ),))
        plan = SimpleNamespace(fixed_wave_math=True,
                               wave_steps=((4., 'VALU', 4.), (7., 'SFU', 2.), (8., 'VALU', 8.)))
        prices = {'VALU': 24., 'SFU': 4.}
        claims = tuple((family, wave, amount/2) for family, amount in prices.items() for wave in range(2))
        divide = Work(19., prices, outputs=(8,), issue=prices, wave_services=claims,
                      source_operation=8, source_lowering=(op, plan))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(op,)), source_wave_dispatch=True)
        parts = expose_wave_frontiers(hw, [divide], [], 1)[0].device_expansion.nodes
        self.assertEqual(work_totals(parts), work_totals([divide]))
        self.assertEqual([w.logical_wave for w in parts if w.wave_state_release], [0, 1])
        for wave in (0, 1):
            phases = [w for w in parts if w.logical_wave == wave]
            self.assertEqual(phases[2].inputs, phases[1].outputs)
            self.assertEqual(phases[1].inputs, phases[0].outputs)

        placement = WavePlacement(1, 2, 1., wave_dispatch_quantum=1.)
        score, _ = replay([(parts, 1.)], 1, 1, placement=placement)
        self.assertEqual(score, 27.)  # sibling scale uses otherwise idle VALU
        tail = Work(16., {'SALU': 1.}, issue={'SALU': 1.}, logical_wave=0,
                    wave_services=(('SALU', 0, 1.),))
        score, _ = replay([([*parts, tail], 1.)], 1, 1, placement=placement)
        self.assertEqual(score, 35.)  # own state t=19; other wave's state t=27
        anonymous = replace(tail, logical_wave=None, services={'SALU': 2.},
                            issue={'SALU': 2.}, wave_services=())
        score, _ = replay([([*parts, anonymous], 1.)], 1, 1, placement=placement)
        self.assertEqual(score, 43.)  # no witness excludes the second owner

        hw.source_wave_dispatch = False
        parts = expose_wave_frontiers(hw, [divide], [], 1)[0].device_expansion.nodes
        self.assertEqual(len(parts), 3)  # aggregate bundle per wave
        self.assertFalse(any(w.wave_state_release for w in parts))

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

    def test_wave_scan_preserves_stage_order_and_lets_the_other_wave_issue(self):
        typ = SimpleNamespace(shape=(16,), layout='#blocked')
        op = SimpleNamespace(uid=10, opcode='tt.scan', operands=(),
                             results=(SimpleNamespace(uid=10, typ=typ),))
        plan = SimpleNamespace(wave_steps=((10., 'LGKM', 2.), (4., 'VALU', 2.)))
        scan = Work(14., {'LGKM': 4., 'VALU': 4.}, outputs=(10,), request='lgkm',
                    source_operation=10, source_lowering=(op, plan), issue={'LGKM': 4., 'VALU': 4.},
                    wave_services=(('LGKM', 0, 2.), ('LGKM', 1, 2.), ('VALU', 0, 2.), ('VALU', 1, 2.)))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(op,)))
        expanded, = expose_wave_frontiers(hw, [scan], [], 1)
        parts = expanded.device_expansion.nodes
        self.assertEqual(work_totals(parts), work_totals([scan]))
        self.assertEqual([part.logical_wave for part in parts], [0, 0, 1, 1, None, None])
        self.assertEqual(parts[-2].request, 'lgkm')
        self.assertEqual(parts[-2].inputs, (parts[0].outputs[0], parts[2].outputs[0]))
        self.assertEqual(parts[-1].request, '')
        # The second wave issues its shuffle at 2 and can finish at 16.
        ticks, _ = replay([(parts, 1.)], 1, 1, placement=WavePlacement(1, 2, 1.))
        self.assertEqual(ticks, 16.)
        publication = Work(8., barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication')
        # The publication waits for VALU issue (t=14), not writeback (t=16).
        self.assertEqual(replay([([*parts, publication], 1.)], 1, 1,
                                placement=WavePlacement(1, 2, 1.))[0], 22.)

    def test_single_wave_collective_preserves_separate_ports_in_resident_cta_replay(self):
        op = SimpleNamespace(uid=10, opcode='tt.reduce', operands=(), results=(SimpleNamespace(uid=10),))
        plan = SimpleNamespace(wave_steps=((10., 'LGKM', 2.), (4., 'VALU', 2.)),
                               geometry=[{'cross_wave_extent': 1}], scratch_bytes=0, ordered_phases=())
        work = Work(14., {'LGKM': 2., 'VALU': 2.}, outputs=(10,), request='lgkm',
                    source_operation=10, source_lowering=(op, plan), issue={'LGKM': 2., 'VALU': 2.},
                    wave_services=(('LGKM', 0, 2.), ('VALU', 0, 2.)))
        hw = SimpleNamespace(p=SimpleNamespace(warps=1, operations=(op,)))
        expanded, = expose_wave_frontiers(hw, [work], [], 4)
        self.assertIsNotNone(expanded.device_expansion)
        parts = expanded.device_expansion.nodes
        self.assertEqual(parts[1].inputs, parts[0].outputs)
        self.assertEqual(work_totals(parts), work_totals([work]))
        # A partial LGKM threshold is not proved equivalent to the joined
        # request; keep the full source operation in that control scope.
        wait = Work(0., waits=(('lgkm', 1),))
        self.assertIsNone(expose_wave_frontiers(hw, [work, wait], [], 4)[0].device_expansion)

    def test_large_valu_circuit_keeps_wave_ownership_when_compacted(self):
        from cost_model_ttgir.core.source_circuits import expose_component_circuit
        from cost_model_ttgir.models.ttgir.ttgir_lowering import CircuitInstruction, ComponentCircuit

        op = SimpleNamespace(uid=10, opcode='tt.reduce', operands=(), results=(SimpleNamespace(uid=10),))
        steps = tuple(CircuitInstruction('VALU', 1., 2., (i - 1,) if i else ()) for i in range(9))
        circuit = ComponentCircuit(steps, 2, 8)
        plan = SimpleNamespace(component_circuit=circuit, geometry=[{'cross_wave_extent': 1}],
                               scratch_bytes=0, ordered_phases=())
        work = Work(20., {'VALU': 36.}, outputs=(10,), source_operation=10, source_lowering=(op, plan),
                    issue={'VALU': 36.}, wave_services=tuple(('VALU', wave, 18.) for wave in range(8)))
        work.device_expansion = expose_component_circuit(work, op.uid, circuit)
        hw = SimpleNamespace(p=SimpleNamespace(warps=8, operations=(op,)))
        refined, = expose_wave_frontiers(hw, [work], [], 4)
        expansion = refined.device_expansion
        self.assertEqual(expansion.kind, 'wave_local')
        self.assertIs(expansion.fallback, work.device_expansion)
        self.assertEqual([node.logical_wave for node in expansion.nodes[:-1]], list(range(8)))
        self.assertTrue(all(node.device_expansion is None for node in expansion.nodes))
        self.assertEqual(work_totals(expansion.nodes), work_totals([work]))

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
