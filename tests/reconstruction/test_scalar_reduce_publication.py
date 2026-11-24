"""A wave may use a published reduction value before its siblings finish."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Work, work_totals
from cost_model_mix.core.calendar import replay
from cost_model_mix.core.dispatch import WavePlacement
from cost_model_mix.core.source_wave_frontier import expose_wave_frontiers
from cost_model_mix.models.ttgir.ttgir_hardware import Plan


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
                    source_lowering=(reduction, Plan(scalar_reduction_phase='broadcast_read')),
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

    def test_partial_store_consumes_just_its_own_wave_and_keeps_bank_bill(self):
        hw, fence, read, _ = self.fixture()
        op, _ = read.source_lowering
        partial = Plan(scalar_reduction_phase='partial_store')
        parent = Plan(ordered_phases=[Plan(scalar_reduction_phase='wave_prefix'),partial,Plan()])
        prefix, posted = (('source-phase',op.uid,i) for i in range(2))
        owners = (('VALU',0,2.),('VALU',1,2.))
        produce = Work(7., {'VALU':4.}, (10,), (prefix,), issue={'VALU':2.}, wave_services=owners,
                       source_operation=op.uid, scratch_begin=True, source_lowering=(op,parent))
        store = replace(read, inputs=(prefix,), outputs=(posted,), scratch_end=False, source_lowering=(op,partial))
        publish = replace(fence, inputs=(posted,))
        first, second, third = expose_wave_frontiers(hw,[produce,store,publish],[],4)
        self.assertEqual(third,publish)
        self.assertEqual(work_totals(first.device_expansion.nodes),produce.services)
        parts = second.device_expansion.nodes
        self.assertEqual(work_totals(parts),store.services)
        self.assertEqual(parts[0].inputs,(('wave-value',prefix,0),))
        self.assertEqual(parts[1].inputs,(('wave-value',prefix,1),))
        self.assertTrue(parts[0].queued_lds_store)
        self.assertEqual((parts[-1].request,parts[-1].outputs),('lgkm',(posted,)))
