"""GPU3 condition matching and a data-backed replay boundary."""
import hashlib
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.core.algebra import Schedule, Work
from cost_model_ttgir.core.hardware import Hardware
from cost_model_ttgir.models.bw1000_gpu3 import NAME
from cost_model_ttgir.models.ttgir.calibration import Calibration as Source



class GPU3CalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(prediction_config()['calibration_root'])
        cls.source = Hardware(Source(root))
        cls.data = json.loads((root / NAME).read_text())

    def test_exact_signed_narrow_and_proved_l2_are_priced_separately(self):
        l2 = self.source.vmem('buffer_load_sshort', 2, 'L2')
        hbm = self.source.vmem('buffer_load_sshort', 2, 'HBM')
        self.assertEqual((l2.latency, l2.interval, hbm.latency), (258, 8, 592))
        self.assertIn("cache='L2'", l2.source)

    def test_neither_amplified_nor_chain_replaces_unresolved_single_request(self):
        p = self.source.vmem('buffer_load_ubyte', 1, 'L2')
        self.assertEqual(p.latency, 604)
        self.assertIn("cache='HBM'", p.source)
        self.assertEqual(p.evidence, 'mechanism_derived')

    def test_source_mode_envelope_does_not_assume_saddr(self):
        cond = ('default', ('vgpr64', 'sgpr_vgpr'))
        inst = SimpleNamespace(opcode='global_load_ushort', kind='vmem_load', width=2, operands='', memory_condition=cond)
        p = self.source.price(inst, cache='L2')
        self.assertEqual((p.latency, p.interval), (270, 20))
        self.assertEqual(p.evidence, 'mechanism_derived')

    def test_smem_scene_is_not_inferred_from_vector_cache_argument(self):
        fields = dict(opcode='s_load_dword', kind='smem_load', width=4, operands='')
        default = self.source.price(SimpleNamespace(**fields), cache='L2')
        hot = self.source.price(SimpleNamespace(**fields, smem_scene='device_l2'), cache='L2')
        self.assertEqual((default.latency, hot.latency, hot.counter), (502, 168, 'lgkm'))



    def test_full_reduced_evidence_is_portable_and_hash_bound(self):
        path = Path(__file__).resolve().parents[2] / 'data/validation/bw1000-gpu3-summary.tar.gz'
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), self.data['evidence_archive_sha256'])
        with tarfile.open(path) as tar:
            self.assertEqual(set(tar.getnames()), set(self.data['source_hashes']))
            for name, expected in self.data['source_hashes'].items():
                self.assertEqual(hashlib.sha256(tar.extractfile(name).read()).hexdigest(), expected)

    def test_only_same_address_cohort_uses_matched_wave_endpoint(self):
        base = dict(opcode='s_load_dword', kind='smem_load', width=4, operands='')
        price = self.source.price(SimpleNamespace(**base, smem_same_address_waves=16))
        row = self.source.gpu3_smem_cohorts['s_load_dword', 4, 16]
        self.assertEqual(price.latency, max(502, row['completion'][1]))
        self.assertEqual(price.evidence, 'measured_conditioned_cohort')
        self.assertIsNone(price.service_interval)
        unmeasured = self.source.price(SimpleNamespace(**base, smem_same_address_waves=2))
        self.assertEqual(unmeasured.latency, 502)
