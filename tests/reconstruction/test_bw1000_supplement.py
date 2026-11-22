"""The accepted supplement only prices the conditions it actually measured."""
from pathlib import Path
import unittest

from cost_model_mix._resources import prediction_config
from cost_model_mix.core.hardware import Hardware
from cost_model_mix.models.bw1000_supplement import NAME
from cost_model_mix.models.native.calibration import Calibration as Native
from cost_model_mix.models.native.extract import parse_assembly
from cost_model_mix.models.ttgir.calibration import Calibration as Source
from cost_model_mix.models.ttgir.safety import InputError


class BW1000SupplementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(prediction_config()['calibration_root'])
        cls.native = Hardware(Native(root), 'isa')
        cls.source = Hardware(Source(root), 'ttgir')

    def price(self, hw, asm, cache='HBM'):
        return hw.price(parse_assembly(asm, [])[0][0], cache=cache)

    def test_isolated_barrier_uses_same_timer_domain_in_both_layers(self):
        for hw in (self.native, self.source):
            barrier = hw.barrier(16)
            self.assertAlmostEqual(barrier.latency, 19.99169, places=4)
            self.assertEqual(barrier.interval, 0)
            self.assertIn(NAME, barrier.source)
            self.assertNotIn(NAME, hw.barrier(8).source)
            with self.assertRaises(InputError):
                hw.barrier(12)

    def test_smem_width_changes_completion_without_changing_wait_domain(self):
        for hw in (self.native, self.source):
            dword = self.price(hw, 's_load_dword s4, s[0:1], 0x0', cache='L2')
            x16 = self.price(hw, 's_load_dwordx16 s[16:31], s[0:1], 0x0')
            self.assertEqual((dword.latency, x16.latency), (502, 524))
            self.assertEqual((x16.resource, x16.counter), ('SALU', 'lgkm'))
            self.assertIn('device_backing', dword.source)
            x2 = self.price(hw, 's_load_dwordx2 s[16:17], s[0:1], 0x0')
            self.assertIn('flushed_32MiB', x2.source)
            self.assertNotIn(NAME, self.price(hw, 's_load_dword s4, s[0:1], 0x0 glc').source)

    def test_exact_narrow_opcode_mode_and_cache(self):
        src = self.native
        vgpr = self.price(src, 'global_load_sbyte v0, v[4:5], off glc', cache='L2')
        saddr = self.price(src, 'global_load_sbyte v0, v4, s[4:5] glc', cache='L2')
        cold = self.price(src, 'global_load_sbyte v0, v[4:5], off glc')
        self.assertEqual((vgpr.latency, vgpr.interval), (244, 12))
        self.assertEqual((saddr.latency, saddr.interval), (244, 4))
        self.assertEqual(cold.latency, 604)
        self.assertNotIn(NAME, self.price(src, 'global_load_sbyte v0, v[4:5], off').source)
        for asm in ('global_load_sshort v0, v[4:5], off glc',
                    'global_load_ubyte v0, v[4:5], off glc slc'):
            # It is valid for an older independently measured family to price this.
            try:
                price = self.price(src, asm)
            except InputError:
                continue
            self.assertNotIn(NAME, price.source)

    def test_unstable_fit_uses_only_measured_single_request_issue(self):
        price = self.price(self.native, 'buffer_load_sbyte v0, v[2:3], s[4:7], 0 idxen offen glc')
        self.assertEqual((price.latency, price.interval), (616, 16))
        self.assertEqual(price.evidence, 'measured_single_request_scene')
        self.assertIsNone(price.service_interval)


if __name__ == '__main__':
    unittest.main()
