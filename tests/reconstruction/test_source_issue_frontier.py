"""A shuffle wait issues after enqueue but postselection still needs data."""
from unittest import TestCase

from cost_model_ttgir.core.algebra import Schedule, Work, proved_expansion, work_totals
from cost_model_ttgir.core.calendar import live_in


class IssueFrontier(TestCase):
    def test_actual_admission_and_full_return_are_distinct_clocks(self):
        value, ready, queued, wait = 1, 2, 3, 4
        ds = Work(50., {'LGKM':4.}, inputs=(value,), outputs=(ready,), issue={'LGKM':4.}, issue_results=(queued,))
        waitcnt = Work(1., {'SALU':1.}, inputs=(queued,), outputs=(wait,), issue={'SALU':1.})
        post = Work(2., {'VALU':2.}, inputs=(ready,wait), outputs=(5,))
        parent = Work(52., {'LGKM':4., 'SALU':1., 'VALU':2.}, inputs=(value,), outputs=(5,))
        group = proved_expansion(parent, [ds, waitcnt, post], 'test')
        self.assertIsNotNone(group)
        self.assertEqual(live_in(group.nodes)[0], {value})
        self.assertEqual(work_totals(group.nodes), work_totals([parent]))
        result = Schedule().run(group.nodes)
        at = lambda key: max(result.values[key].values())
        self.assertEqual(at(queued),4.)
        self.assertEqual(at(wait),5.)
        self.assertEqual(at(ready),50.)
        self.assertEqual(at(5),52.)

    def test_issue_and_return_cannot_publish_the_same_token(self):
        common = Work(10., {'LGKM':1.}, outputs=('x',), issue_results=('x',))
        self.assertIsNone(proved_expansion(common, (common,), 'bad'))
