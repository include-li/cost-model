"""Early operand results must not bypass physical services or publication."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Schedule, Work
from cost_model_ttgir.core.calendar import live_in
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_operand_frontier import _fragments
from cost_model_ttgir.core.source_reduce_frontier import _locally_reduced, _square
from cost_model_ttgir.core.source_wave_frontier import expose_wave_frontiers
from cost_model_ttgir.models.ttgir.linear_layout import LinearLayout
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan
from cost_model_ttgir.models.ttgir.ttgir_lds_requests import BankBurst
from cost_model_ttgir.models.ttgir.ttgir_local_lds import PacketLayout, SharedMap, conversion_read_stream, stream_order


class LDSOperandFrontier(unittest.TestCase):
    def test_wave_local_mmac_feeds_each_scratch_store_after_its_own_result(self):
        def value(uid, shape, layout, element):
            return SimpleNamespace(uid=uid, typ=SimpleNamespace(shape=shape, layout=layout, element=element))

        a = value(1, (16, 32), 'A', 'f16')
        b = value(2, (32, 32), 'B', 'f16')
        c = value(3, (16, 32), 'C', 'f32')
        result = value(4, (16, 32), 'C', 'f32')
        dot = SimpleNamespace(opcode='tt.dot', uid=1, operands=(a, b, c), results=(result,))
        cvt = SimpleNamespace(opcode='ttg.convert_layout', uid=2, operands=(result,))
        layouts = {
            'A': {'opIdx': 0, 'kWidth': 4, 'parent': 'C'},
            'B': {'opIdx': 1, 'kWidth': 4, 'parent': 'C'},
            'C': {'version': 3, 'mmacLayout': 1, 'isTransposed': False,
                  'instrShape': [16, 16, 16], 'warpsPerCTA': [1, 2]},
        }
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(dot, cvt),
                             layouts=SimpleNamespace(fields=layouts.__getitem__, raw=lambda layout: layout)))
        op_plan = Plan(lookups=[{'primitive': 'v_mmac_f32_16x16x16_f16',
                                 'inferred_instructions_per_wave': 2}])
        matrix = Work(21., {'MATRIX': 32.}, (1, 2, 3), (4,), source_operation=1,
                      issue={'MATRIX': 32.}, wave_services=(('MATRIX', 0, 16.), ('MATRIX', 1, 16.)),
                      source_lowering=(dot, op_plan))
        phase = ('source-phase', 2, 0)
        store = Work(42., {'LGKM': 16., 'LDS_MEMORY': 40.}, (4,), (phase,), source_operation=2,
                     issue={'LGKM': 16., 'LDS_MEMORY': 40.}, completion={'LDS_MEMORY': 40.}, request='lgkm',
                     wave_services=(('LGKM', 0, 8.), ('LGKM', 1, 8.)), lds_completion_tail=20.,
                     scratch_begin=True, source_lowering=(cvt, Plan(layout_scratch_wave_store=True)))
        fence = Work(4., inputs=(phase,), barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication')
        paired = expose_wave_frontiers(hw, [matrix, store, fence], [], 4)
        compute, writes, finish = paired
        self.assertEqual([node.outputs for node in compute.device_expansion.nodes[:2]],
                         [(('wave-value', 4, 0),), (('wave-value', 4, 1),)])
        self.assertEqual([node.inputs for node in writes.device_expansion.nodes[:2]],
                         [(('wave-value', 4, 0),), (('wave-value', 4, 1),)])
        self.assertEqual(finish.inputs, (phase,))

    def test_prefix_waits_for_bank_and_own_raw_without_releasing_tail(self):
        mem = Region('shared:7', (((), 0, 256),), True)
        before = Work(0., {'LDS_MEMORY': 30.})
        load = Work(10., {'LDS_MEMORY': 20., 'LGKM': 3.}, outputs=('whole',), reads=True,
                    memory=mem, request='lgkm', lds_completion_tail=5., lds_results=(('prefix', 7., 8.),))
        multiply = Work(8., {'MATRIX': 2.}, inputs=('prefix',), outputs=('out',))
        publish = Work(4., outputs=('published',), barrier=True, waits=(('lgkm', 0),),
                       barrier_scope='lds_publication')
        nodes = [before, load, multiply, publish]
        sched = Schedule().run(nodes)
        self.assertEqual(max(sched.values['prefix'].values()), 38.)
        self.assertEqual(max(sched.values['out'].values()), 46.)
        self.assertEqual(max(sched.values['whole'].values()), 55.)
        self.assertEqual(max(sched.values['published'].values()), 59.)
        self.assertFalse(live_in(nodes)[0])

    def test_unknown_allocation_raw_is_still_a_whole_effect(self):
        writer = Work(50., writes=True, memory=Region('shared:1', (((), 0, 16),), True))
        reader = Work(10., {'LDS_MEMORY': 20.}, outputs=('whole',), reads=True,
                      memory=Region('shared:?'), lds_completion_tail=5., lds_results=(('prefix', 2., 8.),))
        clock = Schedule().run([writer, reader]).values
        self.assertEqual(max(clock['prefix'].values()), 58.)
        self.assertEqual(max(clock['whole'].values()), 75.)

    def test_fragment_lanes_M_and_K_are_complete_and_transposed_correctly(self):
        a = LinearLayout((16, 32), (((0, 1), (0, 2), (0, 16)),
            ((1, 0), (2, 0), (4, 0), (8, 0), (0, 4), (0, 8)), (), ()))
        b = LinearLayout((32, 16), tuple(tuple((y, x) for x, y in src) for src in a.bases))
        expect = (((0, 0), 1), ((0, 1), 2))
        self.assertEqual(_fragments(a, (0, 4), 3, 1, 0, 1, 2, 1), expect)
        self.assertEqual(_fragments(b, (0, 4), 3, 1, 1, 1, 2, 1), expect)
        self.assertEqual(_fragments(a, (4, 0), 3, 1, 0, 1, 2, 1), tuple((p, 3-r) for p, r in expect))
        self.assertIsNone(_fragments(a, (0, 4), 1, 1, 0, 1, 2, 1))  # cannot visit all coords
        self.assertIsNone(_fragments(a, (0,), 3, 1, 0, 1, 2, 1))  # missing second K step

    def test_packet_order_prefers_additive_register_columns(self):
        ll = LinearLayout((8,), (((1,), (6,), (4,)), ((2,),), (), ()))
        shared = SharedMap((0,), (1,), 1, 1, 1)
        p = PacketLayout(4, (0, 2, 4, 6), True, 1)
        self.assertEqual(stream_order(ll, shared, p), (0, 4, 2, 6))

    def test_conversion_stream_requires_whole_vector_group_and_single_repetition(self):
        ll = LinearLayout((4, 64), (((1, 0), (2, 0)), tuple((0, 1 << i) for i in range(6)), (), ()))
        exchange = SimpleNamespace(repetition_count=1, address=lambda layout, coord: (2*coord[0]+8*coord[1], 0))
        burst = BankBurst('ds_read_b32', 4, 1, (0,))
        stream = conversion_read_stream(ll, exchange, 2, [(burst, 2)])
        self.assertEqual(stream.registers, (0, 2))
        self.assertEqual(stream.vector_mask, 1)
        self.assertIsNone(conversion_read_stream(ll, exchange, 2, [(burst, 1)]))
        exchange.repetition_count = 2
        self.assertIsNone(conversion_read_stream(ll, exchange, 2, [(burst, 2)]))


class LocalReduceFrontier(unittest.TestCase):
    def test_square_preserves_packet_dependencies_and_work(self):
        val = SimpleNamespace(typ=SimpleNamespace(element='f32'), uid=17)
        op = SimpleNamespace(opcode='arith.mulf', operands=(val,val), results=(val,), uid=19)
        plan = Plan(lookups=[{'primitive':'v_mul_f32','issued_waves':2,'inferred_instructions_per_wave':4}])
        whole = Work(12., {'VALU':16.}, ('cast','cast'), ('square',), source_lowering=(op,plan))
        widened = {i: ('vmem-then-widen',i//2) for i in range(4)}
        hw = SimpleNamespace(p=SimpleNamespace(warps=2), primitive=lambda _, __, n: Plan(latency=8., demand={'VALU':4.*n}))
        def lower(_, __, part, ins, outs):
            return Work(part.latency, part.demand, ins, outs)
        expansion, packets = _square(hw, whole, widened, lower)
        self.assertEqual([node.inputs for node in expansion.nodes[:2]], [(widened[0],),(widened[2],)])
        self.assertEqual(set(expansion.nodes[-1].inputs),set(packets.values()))
        self.assertIsNone(_square(hw, whole, {0:widened[0]}, lower))

    def test_local_fold_waits_only_for_registers_of_same_slice(self):
        ll = LinearLayout((2, 2), (((0, 1), (1, 0)), (), (), ()))
        early = {i: ('cast', i) for i in range(4)}
        val = SimpleNamespace(typ=1)
        op = SimpleNamespace(operands=(val,), results=(val,), uid=19)
        reduction = Work(18., inputs=('all-f32',), outputs=('out',), source_lowering=(op,
            SimpleNamespace(register_reduce_suffix=(Plan(), 0, 2, 2))))
        hw = SimpleNamespace(layout=lambda v: ll, primitive=lambda *args: Plan(latency=8.))
        def lower(_, __, plan, ins, outs):
            return Work(plan.latency, inputs=ins, outputs=outs)
        out = _locally_reduced(hw, reduction, early, lower)
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0].inputs, (early[0], early[2]))
        self.assertEqual(out[1].inputs, (early[1], early[3]))
        self.assertEqual(out[2].inputs, (out[0].outputs[0], out[1].outputs[0]))
        self.assertEqual(out[2].outputs, reduction.outputs)
        self.assertIsNone(_locally_reduced(hw, reduction, {0: early[0], 1: early[1]}, lower))

    def test_long_local_chain_is_not_confused_with_more_scheduled_work(self):
        ll = LinearLayout((64, 1), (tuple((1 << i, 0) for i in range(6)), (), (), ()))
        val = SimpleNamespace(typ=1)
        op = SimpleNamespace(operands=(val,), results=(val,), uid=7)
        reduction = Work(150., inputs=('all-f32',), outputs=('out',), source_lowering=(op,
            SimpleNamespace(register_reduce_suffix=(Plan(), 0, 64, 1))))
        hw = SimpleNamespace(layout=lambda v: ll, primitive=lambda *args: Plan(latency=8.))
        def lower(_, __, plan, ins, outs):
            return Work(plan.latency, inputs=ins, outputs=outs)
        packets = {i: ('cast', i//8) for i in range(64)}
        parts = _locally_reduced(hw, reduction, packets, lower)
        self.assertEqual(len(parts), 64)
        self.assertEqual(parts[0].inputs, (packets[0], packets[1]))
        self.assertEqual(parts[-2].inputs, (parts[-3].outputs[0], packets[63]))
        self.assertEqual(parts[-1].outputs, ('out',))
