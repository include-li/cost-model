"""A wave may use a published reduction value before its siblings finish."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.source_wave_frontier import expose_wave_frontiers
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class ScalarReductionPublication(unittest.TestCase):
    def fixture(self):
        result = SimpleNamespace(uid=1, typ=SimpleNamespace(shape=(), layout=None))
        reduction = SimpleNamespace(uid=6, opcode='tt.reduce', operands=(), results=(result,))
        after = SimpleNamespace(uid=7, opcode='math.rsqrt', operands=(result,),
                                results=(SimpleNamespace(uid=2, typ=result.typ),))
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(reduction, after)))
        phase = ('source-phase', reduction.uid, 5)
        fence = Work(4., outputs=(phase,), barrier=True, waits=(('lgkm',0),), barrier_scope='lds_publication')
        read = Work(10., {'LGKM':4., 'LDS_MEMORY':16.}, (phase,), (1,),
                    issue={'LGKM':2., 'LDS_MEMORY':16.}, completion={'LDS_MEMORY':16.},
                    request='lgkm', lds_completion_tail=3., scratch_end=True, source_operation=6,
                    source_lowering=(reduction, Plan(scalar_reduction_broadcast=True)),
                    wave_services=(('LGKM',0,2.),('LGKM',1,2.)))
        math = Work(5., {'VALU':4.}, (1,), (2,), issue={'VALU':2.}, source_operation=7,
                    wave_services=(('VALU',0,2.),('VALU',1,2.)))
        return hw, fence, read, math

    def test_publication_keeps_whole_counter_join_but_releases_private_consumers(self):
        hw, fence, read, math = self.fixture()
        _, split_read, split_math = expose_wave_frontiers(hw, [fence, read, math], [], 4)
        parts = split_read.device_expansion.nodes
        consumers = split_math.device_expansion.nodes
        self.assertEqual(work_totals(parts), work_totals([read]))
        self.assertEqual(parts[0].inputs, fence.outputs)
        self.assertEqual(parts[-1].request, 'lgkm')
        self.assertTrue(parts[-1].scratch_end)
        self.assertEqual(consumers[0].inputs, (('wave-value',1,0),))

        placement = WavePlacement(4,2,2.)
        def finishing(inputs):
            later = Work(40., inputs=inputs)
            return replay([([fence,*parts,later],1.)], 1, 1, placement=placement)[0]
        self.assertEqual(finishing((1,)) - finishing((('wave-value',1,0),)), 8.)

    def test_no_split_for_unverified_scratch_or_partial_counter_wait(self):
        hw,fence,read,math = self.fixture()
        no_scratch = expose_wave_frontiers(hw, [fence,replace(read,scratch_end=False),math], [], 4)
        self.assertIsNone(no_scratch[1].device_expansion)
        partial = expose_wave_frontiers(hw, [fence,read,math,Work(0.,waits=(('lgkm',1),))], [], 4)
        self.assertIsNone(partial[1].device_expansion)

    def test_layout_scratch_read_needs_actual_publication_not_just_a_plan(self):
        hw, fence, read, math = self.fixture()
        op, _ = read.source_lowering
        op = SimpleNamespace(uid=op.uid, opcode='ttg.convert_layout', operands=op.operands, results=op.results)
        hw.p.operations = (op, hw.p.operations[-1])
        read = replace(read, source_lowering=(op, Plan(layout_scratch_wave_read=True)))
        _, expanded, consumer = expose_wave_frontiers(hw, [fence, read, math], [], 4)
        parts = expanded.device_expansion.nodes
        self.assertEqual(work_totals(parts), work_totals([read]))
        self.assertEqual([w.logical_wave for w in parts if w.queued_lds_read], [0, 1])
        self.assertEqual([w.request for w in parts], ['', '', 'lgkm'])
        self.assertEqual(parts[-1].inputs, (('wave-value', 1, 0), ('wave-value', 1, 1)))
        self.assertTrue(parts[-1].scratch_end)
        self.assertEqual(consumer.device_expansion.nodes[0].inputs, (('wave-value', 1, 0),))

        unwaited = replace(fence, waits=())
        bad_phase = replace(fence, outputs=(('source-phase', op.uid, 4),))
        for sequence in ([unwaited, read, math], [bad_phase, read, math],
                         [fence, read, math, Work(0., waits=(('lgkm', 1),))]):
            self.assertIsNone(expose_wave_frontiers(hw, sequence, [], 4)[1].device_expansion)

    def test_layout_scratch_store_consumes_own_wave_and_preserves_publication(self):
        vec = SimpleNamespace(shape=(128,), layout='#x')
        value = SimpleNamespace(uid=1, typ=vec)
        producer = SimpleNamespace(uid=4, opcode='arith.addi', results=(value,), operands=())
        convert = SimpleNamespace(uid=6, opcode='ttg.convert_layout', operands=(value,), results=())
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=(producer, convert)))
        clock = Work(5., {'VALU':4.}, outputs=(1,), issue={'VALU':2.}, source_operation=4,
                     wave_services=(('VALU',0,2.),('VALU',1,2.)))
        phase = ('source-phase', 6, 0)
        store = Work(10., {'LGKM':4., 'LDS_MEMORY':16.}, (1,), (phase,),
                     request='lgkm', lds_completion_tail=3., scratch_begin=True, source_operation=6,
                     source_lowering=(convert, Plan(layout_scratch_wave_store=True)),
                     issue={'LGKM':2., 'LDS_MEMORY':16.}, completion={'LDS_MEMORY':16.},
                     wave_services=(('LGKM',0,2.),('LGKM',1,2.)))
        fence = Work(4., inputs=(phase,), barrier=True, waits=(('lgkm',0),), barrier_scope='lds_publication')
        _, expanded, retained = expose_wave_frontiers(hw, [clock, store, fence], [], 1)
        parts = expanded.device_expansion.nodes
        self.assertIs(retained, fence)
        self.assertEqual(work_totals(parts), work_totals([store]))
        self.assertEqual([w.logical_wave for w in parts if w.queued_lds_store], [0, 1])
        self.assertEqual([w.request for w in parts], ['', '', 'lgkm'])
        self.assertEqual([w.inputs for w in parts[:-1]], [(('wave-value', 1, 0),), (('wave-value', 1, 1),)])
        self.assertEqual(parts[-1].inputs, parts[0].outputs + parts[1].outputs)
        self.assertEqual(fence.inputs, parts[-1].outputs)

        prep_op = SimpleNamespace(uid=7, opcode='arith.addi', operands=(), results=())
        hw.p.operations += (prep_op,)
        prep = Work(3., {'VALU':4.}, outputs=(17,), source_operation=7)
        reuse = replace(fence, inputs=())
        later = expose_wave_frontiers(hw, [clock, reuse, store, prep, fence], [], 1)
        self.assertEqual(later[2].device_expansion.nodes, parts)
        self.assertIs(later[1], reuse)
        self.assertIs(later[4], fence)

        for sequence in ([clock, store], [clock, store, replace(fence, inputs=())],
                         [clock, store, replace(fence, waits=(('lgkm',1),))],
                         [clock, store, replace(prep, reads=True), fence],
                         [clock, store, replace(prep, inputs=(phase,)), fence],
                         [replace(clock, source_operation=None), store, fence]):
            with self.subTest(sequence=sequence):
                self.assertIsNone(expose_wave_frontiers(hw, sequence, [], 1)[1].device_expansion)
