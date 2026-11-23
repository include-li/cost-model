"""A qualified LDS result remains available before an unrelated wave's drain."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from cost_model_mix.core.algebra import Work, work_totals
from cost_model_mix.core.memory import Region
from cost_model_mix.core.source_wave_frontier import expose_wave_frontiers


class LDSDataFrontierTests(unittest.TestCase):
    def scenario(self, storage='scratch'):
        typ = SimpleNamespace(shape=(128,), layout='blocked')
        value = SimpleNamespace(uid=7, typ=typ)
        product = SimpleNamespace(uid=8, typ=typ)
        reader = SimpleNamespace(uid=1, opcode='ttg.convert_layout' if storage=='scratch' else 'ttg.local_load',
                                 results=[value], operands=[], attrs={})
        mul = SimpleNamespace(uid=2, opcode='arith.mulf', results=[product], operands=[value], attrs={})
        hw = SimpleNamespace(p=SimpleNamespace(warps=2, operations=[reader, mul]))
        r = Work(8., {'LGKM': 4., 'LDS_MEMORY': 8.}, ('published',), (7,),
                 memory=Region('shared:A', (((), 0, 128),), True) if storage=='explicit' else '',
                 reads=storage=='explicit', request='lgkm', issue={'LGKM': 2., 'LDS_MEMORY': 8.},
                 completion={'LDS_MEMORY': 8.}, shared_allocations=('shared:A',) if storage=='explicit' else (),
                 lds_completion_tail=2., scratch_end=storage=='scratch', source_operation=1,
                 wave_services=(('LGKM', 0, 2.), ('LGKM', 1, 2.)))
        x = Work(10., {'VALU': 4.}, (7,), (8,), issue={'VALU': 2.}, source_operation=2,
                 wave_services=(('VALU', 0, 2.), ('VALU', 1, 2.)))
        return hw,r,x

    def test_scratch_and_explicit_reads_keep_effects_and_expose_wave_values(self):
        for storage in ('scratch', 'explicit'):
            hw,r,x = self.scenario(storage)
            result = expose_wave_frontiers(hw, [r,x], [], 4)
            a,b = [work.device_expansion.nodes for work in result]
            self.assertEqual(work_totals(a), r.services)
            self.assertEqual(work_totals(b), x.services)
            self.assertEqual(a[-1].request, 'lgkm')
            self.assertEqual(a[-1].outputs, (7,))
            self.assertEqual(b[-1].outputs, (8,))
            for w in range(2):
                self.assertEqual(b[w].inputs, (('wave-value', 7, w),))
                self.assertTrue(a[w].queued_lds_read)
                self.assertEqual(a[w].reads, r.reads)
                self.assertEqual(a[w].memory, r.memory)

    def test_unknown_scratch_and_missing_wave_claim_decline(self):
        hw,r,x = self.scenario()
        for broken in (replace(r, scratch_end=False), replace(r, wave_services=r.wave_services[:1])):
            a,b = expose_wave_frontiers(hw, [broken,x], [], 4)
            self.assertIsNone(a.device_expansion)
            self.assertIsNone(b.device_expansion)
