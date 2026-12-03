from cost_model_ttgir._resources import primitive_root
"""Campaign provenance and pricing regressions, independent of operator labels."""
import csv
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
from types import SimpleNamespace
import unittest

from cost_model_ttgir._resources import ROOT, prediction_config, reference_root
from cost_model_ttgir.core.hardware import Hardware
from cost_model_ttgir.models.primitive_calibration import PrimitiveCalibration
from cost_model_ttgir.models.ttgir.calibration import Calibration as TTGIR
from cost_model_ttgir.models.primitive_tables import load_tables, topology, cache_plateaus, capacity_scene
from cost_model_ttgir.models.calibration_lookup import rows


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


class CampaignCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(prediction_config()['calibration_root'])
        cls.primitives = PrimitiveCalibration(cls.root)
        cls.ttgir = TTGIR(cls.root)

    def test_all_18_active_tables_are_latest_and_hash_bound(self):
        manifest = json.loads((self.root/'manifest.json').read_text())
        self.assertEqual(len(manifest['tables']), 18)
        self.assertEqual(set(self.primitives.tables), set(manifest['tables']))
        self.assertEqual(self.primitives.tables, self.ttgir.tables)
        for name, entry in manifest['tables'].items():
            self.assertEqual(hashlib.sha256((self.root/name).read_bytes()).hexdigest(), entry['sha256'])
            self.assertEqual(self.primitives.hashes[name], entry['sha256'])
            self.assertEqual(len(self.primitives.tables[name]), entry['rows'])

    def test_small_wave_difference_is_not_discarded(self):
        query = dict(instruction='v_mov_b32_dpp', pattern='quad_rotate', category='dependent', streams=1, waves=1)
        old = TTGIR(ROOT/'data/microbench/gfx936').rows('wave_cross_lane/wave_summary.csv', **query)[0]
        new = self.ttgir.rows('wave_cross_lane/wave_summary.csv', **query)[0]
        self.assertNotEqual(float(old['ticks_per_instruction']), float(new['ticks_per_instruction']))
        self.assertEqual(float(new['ticks_per_instruction']), 4.46875)

    def test_every_numeric_estimate_matches_canonical_batches(self):
        manifest = self.primitives.measurement_contract
        for name, spec in manifest['tables'].items():
            active = read_csv(self.root/name)
            sources = [read_csv(self.root/b['path']) for b in spec['batches']]
            keys = spec['keys']
            indexes = [{tuple(r[k] for k in keys): r for r in batch} for batch in sources]
            for row in active:
                key = tuple(row[k] for k in keys)
                for column in row:
                    if column == 'estimate_batches':
                        continue
                    values = [index[key][column] for index in indexes]
                    if len(set(values)) == 1:
                        self.assertEqual(row[column], values[0])
                    elif values[0].startswith('{'):
                        dictionaries = [json.loads(v) for v in values]
                        self.assertEqual(json.loads(row[column]), {k: median(d[k] for d in dictionaries) for k in dictionaries[0]})
                    else:
                        self.assertEqual(float(row[column]), median(float(v) for v in values))

    def test_canonical_units_and_unavailable_native_denominator_survive(self):
        row = self.primitives.tables['mma/stats.csv'][0]
        self.assertEqual(row['effective_cycle_per_mmac_median'], row['effective_tick_per_mmac_median'])
        bf16 = self.primitives.rows('lane_local/lane_summary.csv', instruction='compiler_bf16_convert_sequence', category='dependent', waves=1)[0]
        self.assertEqual(float(bf16['instruction_count']), 0)
        self.assertIsNone(self.primitives.number(bf16, 'ticks_per_instruction'))
        self.assertGreater(float(bf16['ticks_per_sequence']), 0)

    def test_independent_native_lds_protocol_is_preserved(self):
        data = json.loads((primitive_root()/'calibration/lds_native_burst_prices.json').read_text())
        row = data['ops']['ds_read_u16']['bank_profiles']['4']
        price = self.primitives.lds('ds_read_u16', 2, 4)
        self.assertEqual(price.latency, row['latency'])
        self.assertEqual(price.interval, row['issue_interval'])
        self.assertEqual(price.service_interval, row['completion_service_interval'])

    def test_effective_cache_plateau_ends_and_transition_points_are_separate(self):
        for cal in (self.ttgir,):
            points=[size for size,_ in cal.cache_knees['points']]
            self.assertEqual(len(cal.cache_knees['platform_ends']),2)
            for end,outside in zip(cal.cache_knees['platform_ends'],cal.cache_knees['boundaries']):
                self.assertEqual(points.index(outside),points.index(end)+1)
            last=cal.cache_knees['platform_ends'][-1]
            self.assertEqual(capacity_scene(cal.cache_knees,last),'L2')
            self.assertEqual(capacity_scene(cal.cache_knees,last+1),'HBM')
            self.assertNotIn('plateau_relative_tolerance',cal.cache_knees)

    def test_real_topology_uses_same_path_byte_stride_baseline(self):
        for cal in (self.ttgir,):
            for path in ('global', 'buffer'):
                value = cal.topology(4, active_lanes=64, lines=64, phase32_lines=64, path=path)
                self.assertFalse(value['baseline_missing'])
                self.assertEqual(value['row']['path'], path)
                refs = cal.rows('buffer_global/topology_summary.csv', op='load', width_bytes=4, state='L2', path=path, pattern='contiguous', active_lanes=64, lane_stride=4, base_mod_64=0)
                expected = float(value['row']['issue_median'])/median(float(r['issue_median']) for r in refs)
                self.assertAlmostEqual(value['factor'], expected)
                self.assertNotEqual(value['factor'], 1.)

    def test_global_ushort_store_uses_measured_enqueue_at_equal_mask(self):
        hardware = Hardware(self.ttgir)
        store = hardware.topology(2, store=True, active_lanes=64, lines=64,
                                  cache='HBM', phase32_lines=64, path='global')
        self.assertEqual(store['evidence'], 'measured_exact_geometry')
        self.assertAlmostEqual(store['factor'], 1320 / 1308)
        self.assertIn('vmem_enqueue_topology_gpu4.json', store['source'])

    def test_global_ushort_load_uses_measured_enqueue_at_equal_geometry(self):
        hardware = Hardware(self.ttgir)
        for phases, ticks in ((8, 812), (16, 824)):
            with self.subTest(phases=phases):
                load = hardware.topology(2, active_lanes=64, lines=8, cache='HBM',
                                         phase32_lines=phases, path='global')
                self.assertEqual(load['evidence'], 'measured_exact_geometry')
                self.assertAlmostEqual(load['factor'], ticks / 804)
                self.assertIn('vmem_load_enqueue_topology.json', load['source'])


class PrimitiveContractTests(unittest.TestCase):
    def test_corrupt_primitive_proof_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'proof.csv').write_text('price\n1\n')
            manifest = {'schema': 'zhiyuan-primitive-tables-v1', 'unit': 'clock64_timer_tick',
                        'tables': {}, 'sources': {'proof.csv': '0'*64}}
            (root/'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                load_tables(root, (), ValueError)

    def test_topology_does_not_mix_paths_or_silently_claim_missing_baseline(self):
        table = []
        for path, base, issue in [('global', 10, 20), ('buffer', 100, 300)]:
            for pattern, lines, value in [('contiguous', 4, base), ('stride', 64, issue)]:
                table.append(dict(path=path, op='load', width_bytes='4', state='L2', pattern=pattern,
                                  active_lanes='64', lane_stride='4' if pattern=='contiguous' else '64',
                                  base_mod_64='0', lines_touched=str(lines), phase32_lines_touched=str(lines),
                                  issue_median=str(value), total_median='500', drain_median='10', instructions='16'))
        cal = SimpleNamespace(tables={'buffer_global/topology_summary.csv': table}, hashes={})
        cal.rows = lambda name, **conditions: rows(cal, name, conditions)
        cal.number = PrimitiveCalibration.number
        self.assertEqual(topology(cal, 4, lines=64, path='global')['factor'], 2)
        self.assertEqual(topology(cal, 4, lines=64, path='buffer')['factor'], 3)
        table[:] = [r for r in table if r['pattern'] != 'contiguous']
        result = topology(cal, 4, lines=64, path='global')
        self.assertTrue(result['baseline_missing'])
        self.assertEqual(result['evidence'], 'scenario_assumed')

    def test_cache_ignores_other_stride_jumps_and_discloses_sparse_curve(self):
        values = [(1, 10), (2, 10), (3, 10), (4, 20), (5, 20), (6, 20), (7, 24)]
        table = [dict(stride_bytes='64', working_set_bytes=str(s), adjusted_median_cycles=str(v)) for s, v in values]
        table += [dict(stride_bytes='32', working_set_bytes='2', adjusted_median_cycles='10000')]
        cal = SimpleNamespace(tables={'global_cache_lds/current/cache_capacity_curve.csv': table}, hashes={})
        cal.rows = lambda name, **conditions: rows(cal, name, conditions)
        cal.number = PrimitiveCalibration.number
        self.assertEqual(cache_plateaus(cal)['platform_ends'], [3, 6])
        table[:] = table[:2]
        self.assertEqual(cache_plateaus(cal)['boundaries'], [])
