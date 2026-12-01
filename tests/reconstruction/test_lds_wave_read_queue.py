"""A proved per-wave LDS read may reach the bank before a slower sibling."""
from dataclasses import replace
import unittest

from cost_model_ttgir.core.algebra import Work, work_totals
from cost_model_ttgir.core.calendar import replay
from cost_model_ttgir.core.dispatch import WavePlacement
from cost_model_ttgir.core.memory import Region


class LDSWaveReadQueueTests(unittest.TestCase):
    region = Region('shared:single', (((), 0, 16),), True)

    def packets(self, queued):
        issue = {'LGKM': 2., 'LDS_MEMORY': 5.}
        return tuple(Work(8., issue, ('late',) if wave == 0 else (), (wave,),
                          self.region, reads=True, issue=issue, request='lgkm',
                          completion={'LDS_MEMORY': 5.}, lds_completion_tail=3.,
                          logical_wave=wave, wave_services=(('LGKM', wave, 2.),),
                          queued_lds_read=queued) for wave in range(2))

    def cost(self, *nodes):
        return replay([(list(nodes), 1.)], 1, 1, placement=WavePlacement(4, 2, 2.))[0]

    def test_no_source_order_bank_wait_between_read_only_waves(self):
        early, legacy = self.packets(True), self.packets(False)
        delay = Work(40., outputs=('late',))
        consumer = Work(20., inputs=(1,))
        self.assertEqual(self.cost(delay, *early, consumer), 48.)
        self.assertEqual(self.cost(delay, *legacy, consumer), 73.)
        self.assertEqual(work_totals(early), work_totals(legacy))

    def test_store_alias_and_explicit_lgkm_drain_are_not_relaxed(self):
        packets = self.packets(True)
        delay = Work(40., outputs=('late',))
        next_write = Work(20., memory=self.region, writes=True)
        fence = Work(20., barrier=True, waits=(('lgkm', 0),), barrier_scope='lds_publication')
        self.assertEqual(self.cost(delay, *packets, next_write), 68.)
        self.assertEqual(self.cost(delay, *packets, fence), 68.)
        older_write = Work(60., memory=self.region, writes=True)
        self.assertGreaterEqual(self.cost(older_write, delay, *packets), 68.)
        # The same flag on an effecting write is not a read-queue proof.
        mislabeled = tuple(replace(p, reads=False, writes=True) for p in packets)
        self.assertEqual(self.cost(delay, *mislabeled), self.cost(delay, *(replace(p, queued_lds_read=False) for p in mislabeled)))
