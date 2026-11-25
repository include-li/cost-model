"""Raw-buffer admission and transaction service are separate endpoints."""
import unittest

from cost_model_mix.core.hardware import Hardware
from cost_model_mix.models.memory_service import PacketTraffic, packet_factors


class BufferAdmission(unittest.TestCase):
    def test_raw_scatter_keeps_all_backing_lines_but_admits_one_wave_instruction(self):
        hw = object.__new__(Hardware)
        hw.topology = lambda *a, **k: {'factor': 32., 'evidence': 'serialized_transaction_cohorts'}
        waves = [{'active_lanes': 64, 'lines': 64, 'phase32_lines': 64},
                 {'active_lanes': 0, 'lines': 0, 'phase32_lines': 0}]
        kwargs = dict(width=2, store=False, waves=waves, cache='HBM', path='buffer')
        self.assertEqual(packet_factors(hw, **kwargs), {0: 32.})
        self.assertEqual(packet_factors(hw, **kwargs, admission=hw.raw_buffer_load_admission), {0: 1.})
        traffic = PacketTraffic()
        traffic.add(waves, 2, 1, unknown=True)
        self.assertEqual(traffic.quantities(0), {False: 4096})

    def test_condition_matched_enqueue_measurement_is_preserved(self):
        hw = object.__new__(Hardware)
        hw.topology = lambda *a, **k: {'factor': .97, 'evidence': 'measured_exact_geometry'}
        self.assertEqual(hw.raw_buffer_load_admission(4, 64, 64, 'HBM', 64), .97)
