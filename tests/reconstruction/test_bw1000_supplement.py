"""The accepted supplement only prices the conditions it actually measured."""
from pathlib import Path
from types import SimpleNamespace
import unittest

from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.core.hardware import Hardware
from cost_model_ttgir.models.bw1000_supplement import NAME
from cost_model_ttgir.models.ttgir.calibration import Calibration as Source
from cost_model_ttgir.models.ttgir.safety import InputError


class BW1000SupplementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(prediction_config()['calibration_root'])
        cls.source = Hardware(Source(root))

    def price(self, hw, opcode, width, cache='HBM', operands=''):
        return hw.price(SimpleNamespace(opcode=opcode, kind='smem_load', width=width, operands=operands), cache=cache)

    def test_isolated_barrier_uses_same_timer_domain(self):
        for hw in (self.source,):
            barrier = hw.barrier(16)
            self.assertAlmostEqual(barrier.latency, 19.99169, places=4)
            self.assertEqual(barrier.interval, 0)
            self.assertIn(NAME, barrier.source)
            self.assertNotIn(NAME, hw.barrier(8).source)
            with self.assertRaises(InputError):
                hw.barrier(12)

    def test_smem_width_changes_completion_without_changing_wait_domain(self):
        for hw in (self.source,):
            dword = self.price(hw, 's_load_dword', 4, cache='L2')
            x16 = self.price(hw, 's_load_dwordx16', 64)
            self.assertEqual((dword.latency, x16.latency), (502, 524))
            self.assertEqual((x16.resource, x16.counter), ('SALU', 'lgkm'))
            self.assertIn('device_backing', dword.source)
            x2 = self.price(hw, 's_load_dwordx2', 8)
            self.assertIn('flushed_32MiB', x2.source)
            self.assertNotIn(NAME, self.price(hw, 's_load_dword', 4, operands='glc').source)


    def test_unstable_fit_uses_only_measured_single_request_issue(self):
        price = self.source.vmem('buffer_load_sbyte', 1, policy='glc', address_mode='idxen_offen')
        self.assertEqual((price.latency, price.interval), (616, 16))
        self.assertEqual(price.evidence, 'measured_single_request_scene')
        self.assertIsNone(price.service_interval)


if __name__ == '__main__':
    unittest.main()
