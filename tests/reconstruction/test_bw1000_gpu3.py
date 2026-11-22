"""GPU3 condition matching and a data-backed replay boundary."""
from dataclasses import replace
import hashlib
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace
import unittest

from cost_model_mix._resources import prediction_config
from cost_model_mix.core.algebra import Schedule, Work
from cost_model_mix.core.hardware import Hardware
from cost_model_mix.core.machine import native_waits
from cost_model_mix.models.bw1000_gpu3 import NAME
from cost_model_mix.models.native.calibration import Calibration as Native
from cost_model_mix.models.native.extract import parse_assembly
from cost_model_mix.models.native.kernarg import first_kernarg_read
from cost_model_mix.models.ttgir.calibration import Calibration as Source


def instructions(asm):
    return parse_assembly(asm, [])[0]


class GPU3CalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(prediction_config()['calibration_root'])
        cls.native = Hardware(Native(root), 'isa')
        cls.source = Hardware(Source(root), 'ttgir')
        cls.data = json.loads((root / NAME).read_text())

    def test_exact_signed_narrow_and_proved_l2_are_priced_separately(self):
        inst, = instructions('buffer_load_sshort v0, v4, s[4:7], 0 offen')
        l2 = self.native.price(inst, cache='L2')
        hbm = self.native.price(inst, cache='HBM')
        self.assertEqual((l2.latency, l2.interval, hbm.latency), (258, 8, 592))
        self.assertIn("cache='L2'", l2.source)

    def test_neither_amplified_nor_chain_replaces_unresolved_single_request(self):
        inst, = instructions('buffer_load_ubyte v0, v4, s[4:7], 0 offen')
        p = self.native.price(inst, cache='L2')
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
        inst, = instructions('s_load_dword s4, s[0:1], 0x0')
        for hw in (self.native, self.source):
            default = hw.price(inst, cache='L2')
            hot = hw.price(replace(inst, smem_scene='device_l2'), cache='L2')
            self.assertEqual((default.latency, hot.latency, hot.counter), (502, 168, 'lgkm'))
        x4, = instructions('s_load_dwordx4 s[8:11], s[0:1], 0x0')
        self.assertEqual(self.native.price(replace(x4, smem_scene='device_l2'), cache='L2').latency, 516)

    def test_only_unclobbered_single_wave_entry_abi_read_gets_kernarg_price(self):
        asm = '\n'.join(('.amdhsa_user_sgpr_private_segment_buffer 1', '.amdhsa_user_sgpr_dispatch_ptr 0',
                         '.amdhsa_user_sgpr_queue_ptr 0', '.amdhsa_user_sgpr_kernarg_segment_ptr 1',
                         '.amdhsa_kernarg_size 128'))
        entry = instructions('s_load_dwordx4 s[8:11], s[4:5], 0x10')
        self.assertEqual(first_kernarg_read(asm, entry, 1), 0)
        self.assertIsNone(first_kernarg_read(asm, entry, 4))
        clobbered = instructions('s_mov_b32 s4, 1\ns_load_dwordx4 s[8:11], s[4:5], 0x10')
        self.assertIsNone(first_kernarg_read(asm, clobbered, 1))
        self.assertEqual(self.native.price(replace(entry[0], smem_scene='kernarg_first_touch')).latency, 1664)

    def test_nonempty_lds_after_barrier_precludes_a_synthetic_lgkm_drain(self):
        residual = self.data['wait_validation'][0]
        self.assertEqual(residual['lds_reads'], 8)
        self.assertTrue(all(after > 4 for _, after in residual['residual_ticks'].values()))
        barrier, leave_one, drain = instructions('s_barrier\ns_waitcnt lgkmcnt(1)\ns_waitcnt 0')
        self.assertEqual(native_waits(barrier), ())
        self.assertEqual(native_waits(leave_one), (('lgkm', 1),))
        nodes = [Work(50., request='lgkm', in_order=True), Work(100., request='lgkm', in_order=True),
                 Work(5., waits=native_waits(barrier), gate=True, in_order=True),
                 Work(2., waits=native_waits(leave_one), gate=True, in_order=True),
                 Work(3., waits=native_waits(drain), gate=True, in_order=True)]
        sched = Schedule()
        sched.run(nodes)
        self.assertEqual(max(sched.finish.values()), 103.)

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
