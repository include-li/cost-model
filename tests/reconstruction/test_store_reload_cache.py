"""Masked line priming and store/reload traffic use only proved TTGIR facts."""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

from cost_model_ttgir.core.algebra import Work
from cost_model_ttgir.core.memory import Region
from cost_model_ttgir.core.source_cache_replay import Wire, annotate_reload_pairs, cold_bytes
from cost_model_ttgir.core.source_access import wire_kind
from cost_model_ttgir.core.source_device_packets import device_stream
from cost_model_ttgir.models.ttgir.geometry import Expr
from cost_model_ttgir.models.ttgir.memory_access import cache_qualifiers
from cost_model_ttgir.models.ttgir.store_reload_calibration import read_store_window


def packet(width, offsets, predicate=True, wave=0):
    return width, tuple((wave, (), offset, predicate) for offset in offsets)


def work_pair(*, write_packets=(packet(16, range(0, 64, 16)),), read_packets=(packet(4, (0,)),),
              read_region=None, read_bytes=64):
    store = Region('global:argument', (((), 0, 64),), True)
    load = read_region or Region('global:argument', (((), 0, read_bytes),), True)
    return [Work(20., {'MEMORY_HBM': 12.}, memory=store, writes=True,
                 wire=Wire(64, 20., 'buffer_store', 64, write_packets)),
            Work(20., {'MEMORY_HBM': 12. * read_bytes / 64}, memory=load, reads=True,
                 wire=Wire(read_bytes, 30., 'global_load', 64, read_packets))]


class ReloadCoverage(unittest.TestCase):
    def test_masks_require_unconditional_or_same_runtime_predicate(self):
        a, b = Expr.symbol('a'), Expr.symbol('b')
        store = packet(16, range(0, 64, 16), a)
        self.assertEqual(cold_bytes((packet(16, (0, 16), a),), (store,), 64), (0,))
        for condition in (True, None, b):
            self.assertEqual(cold_bytes((packet(16, (0,), condition),), (store,), 64), (64,))
        self.assertEqual(cold_bytes((packet(16, (0,)),), (packet(16, range(0, 64, 16), None),), 64), (64,))
        self.assertEqual(cold_bytes((packet(16, (0,), a),),
                                   (packet(16, (0, 16), a), packet(16, (32, 48))), 64), (0,))

    def test_partial_write_unknown_phase_or_cross_wave_is_not_a_prime(self):
        load = packet(4, (0,))
        self.assertEqual(cold_bytes((load,), (packet(16, (0, 16, 32)),), 64), (64,))
        self.assertEqual(cold_bytes((load,), (packet(16, range(0, 64, 16)),), 16), (64,))
        self.assertEqual(cold_bytes((load,), (packet(16, (0, 16)), packet(16, (32, 48), wave=1)), 64), (64,))
        self.assertIsNone(cold_bytes((load,), (packet(4, range(0, 64, 4)),), 64))

    def test_only_default_matching_primitives_qualify(self):
        def op(code, text):
            return SimpleNamespace(opcode=code, attrs={'memory_qualifiers': cache_qualifiers(text)})
        for attrs in ('{cacheModifier = 1}', '{volatile}', 'cacheModifier = .cs', '{isVolatile = true}'):
            self.assertFalse(wire_kind(op('hcug.buffer_store', attrs), 'buffer_store_dwordx4'))
        for names in ('%cg, %cache[%volatile]', '%src, %ptr[%offset]', '%v, %ptr[%glc] : tensor<64xi32, #cache>'):
            self.assertEqual(wire_kind(op('hcug.buffer_store', names), 'buffer_store_dwordx4'), 'buffer_store')
        self.assertFalse(wire_kind(op('tt.load', ''), 'buffer_load_dwordx4'))

    def test_alias_uncertainty_prevents_forwarding(self):
        for r in (Region('global:other', (((), 0, 64),), True), Region('global:argument'),
                  Region('global:argument', (((), 64, 128),), True)):
            self.assertFalse(annotate_reload_pairs(work_pair(read_region=r), .05)[1])
        pair = work_pair()
        unrelated = Work(0., writes=True, memory='')
        self.assertFalse(annotate_reload_pairs([pair[0], unrelated, pair[1]], .05)[1])


class ReloadDeviceReplay(unittest.TestCase):
    def test_miss_keeps_identical_graph_and_rejects_incomplete_wire_account(self):
        pair = work_pair()
        a, _ = device_stream([(pair, 1.)], 4, 1, 1)
        b, stats = device_stream([(pair, 1.)], 4, 1, 1, reuse_capacity=64, l2_rate=.05)
        self.assertEqual(a, b)
        self.assertEqual(stats['reload_considered'], 4)
        self.assertEqual(stats['forwarded_load_bytes'], 0)
        untracked = Work(20., {'MEMORY_HBM': 13.})
        _, stats = device_stream([(pair + [untracked], 1.)], 4, 1, 1, reuse_capacity=2048, l2_rate=.05)
        self.assertEqual(stats['cache_replay_reason'], 'incomplete device traffic bytes')

    def test_partial_and_full_hits_charge_real_ports_once_preserving_raw(self):
        for n, hbm, serialized in ((64, 48., 0.), (128, 96., 12.8)):
            pair = work_pair(read_bytes=n, read_packets=(packet(4, range(0, n, 64)),))
            elapsed, stats = device_stream([(pair, 1.)], 4, 1, 1, reuse_capacity=2048, l2_rate=.05)
            self.assertEqual(stats['reload_within_window'], 4)
            self.assertEqual(stats['forwarded_load_bytes'], 256)
            self.assertEqual(stats['device_port_work']['MEMORY_HBM'], hbm)
            self.assertAlmostEqual(stats['device_port_work']['MEMORY_L2'], 12.8)
            self.assertAlmostEqual(stats['mixed_request_hbm_order_ticks'], serialized)
            self.assertGreaterEqual(elapsed, 160.)  # store and reload RAW tails are unchanged


class ReloadCalibration(unittest.TestCase):
    root = (Path(__file__).resolve().parents[2] /
            'data/prepared/reference/ttgir/calibration/vmem_store_reload')

    @staticmethod
    def load(root, arch='gfx936'):
        digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
        return read_store_window(root, {'gcnArchName': arch}, {}, digest, ValueError)

    def test_independent_measured_store_reload_window(self):
        self.assertEqual(self.load(self.root), 4 << 20)
        self.assertEqual(self.load(self.root, 'gfx942'), 0)

    def test_rejects_tampered_hash_and_invalid_timing_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'reload'
            shutil.copytree(self.root, root)
            path = root / 'samples.csv'
            with path.open(newline='') as f:
                rows = list(csv.DictReader(f))
            rows[0]['correct'] = '0'
            with path.open('w', newline='') as f:
                out = csv.DictWriter(f, rows[0]); out.writeheader(); out.writerows(rows)
            with self.assertRaisesRegex(ValueError, 'input identity changed'):
                self.load(root)
            manifest = root / 'manifest.json'
            m = json.loads(manifest.read_text())
            m['files_sha256'][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(m))
            with self.assertRaisesRegex(ValueError, 'Unverified store-reload sample'):
                self.load(root)
