"""Same-address LDS measurements constrain bank work, not LGKM enqueue."""
from types import SimpleNamespace
import unittest

from cost_model_ttgir.models.ttgir.lds_broadcast_calibration import UniformRead, apply_uniform_price
from cost_model_ttgir.models.ttgir.ttgir_hardware import Plan


class UniformB128Tests(unittest.TestCase):
    def test_preserves_enqueue_and_separates_group_endpoint_from_raw_floor(self):
        p=Plan(latency=62.,demand={'LGKM':64.,'LDS_MEMORY':288.},issue_demand={'LGKM':64.,'LDS_MEMORY':288.})
        cal=SimpleNamespace(lds_uniform_b128={8:UniformRead(44.,72.,32.)})
        self.assertTrue(apply_uniform_price(cal,p,8))
        self.assertEqual(p.demand,{'LGKM':64.,'LDS_MEMORY':32.})
        self.assertEqual(p.issue_demand,p.demand)
        self.assertEqual(p.latency,44.)
        self.assertEqual(p.lds_completion_tail,40.)
        self.assertEqual(p.demand['LDS_MEMORY']+p.lds_completion_tail,72.)

    def test_does_not_borrow_another_wave_shape_or_invalid_return_floor(self):
        p=Plan(latency=50.,demand={'LGKM':32.,'LDS_MEMORY':90.},lds_completion_tail=20.)
        cal=SimpleNamespace(lds_uniform_b128={8:UniformRead(30.,55.,20.)})
        self.assertFalse(apply_uniform_price(cal,p,4))
        self.assertEqual(p.demand['LDS_MEMORY'],90.)
        self.assertEqual(p.latency,50.)
        cal.lds_uniform_b128[4]=UniformRead(50.,30.,2.)
        self.assertFalse(apply_uniform_price(cal,p,4))
