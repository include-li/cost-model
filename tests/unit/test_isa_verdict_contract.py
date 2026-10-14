"""The ISA fallback is an unchanged baseline, not a new interval estimator."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from cost_model_mix.api import DifferentialModel, Predictor

ROOT = Path(__file__).resolve().parents[2]


def request(n=2):
    return {
        'schema': 'mix-request.v1', 'id': 'isa-contract',
        'instance': {'sizes': {'n': 32}}, 'read_contract': {},
        'candidates': [
            {'id': str(i), 'layout_identity': str(i),
             'layers': {layer: {'kernels': [{'id': str(i)}]} for layer in ('isa', 'ttgir')}}
            for i in range(n)
        ],
    }


class StubModel:
    def __init__(self, calibration=None, result='candidate_better'):
        self.result = result
        self.calls = 0

    def compare(self, case):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        result = self.result(case) if callable(self.result) else self.result
        return {'result': result, 'delta_cost': -1., 'kernel_differences': []}


class Bounds:
    calibration = None

    def __init__(self, forbidden=False):
        self.forbidden = forbidden

    def analyze(self, evidence):
        if self.forbidden:
            raise AssertionError('Original ISA verdict must not use a new interval gate')
        return {'baseline_interval': [1., 1.], 'candidate_interval': [2., 2.],
                'difference_interval': [1., 1.],
                'missing_bound_evidence': [{'source': 'unmeasured interval'}]}


class Harness(Predictor):
    def __init__(self, result='candidate_better', config=None):
        self.config = config or {}
        self.models = {'isa': StubModel(result=result), 'ttgir': StubModel()}
        self.bounds = {'isa': Bounds(forbidden=True), 'ttgir': Bounds()}
        self.cache = {}; self.evidence_cache = {}; self.analysis_failures = {}
        self.calibration_files = {'isa': {}, 'ttgir': {}}
        self.code_hash = self.config_hash = self.bound_policy_hash = 'synthetic'


class ISAVerdictContractTests(unittest.TestCase):
    def test_source_snapshot_reconstructs_original_bytes(self):
        manifest = json.loads((ROOT / 'docs/isa-reference-manifest.json').read_text())
        self.assertEqual(manifest['algorithm_changes'], [])
        self.assertEqual(len(manifest['records']), 12)
        for r in manifest['records']:
            data = (ROOT / r['mix_path']).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), r['migrated_sha256'])
            original = data.decode().replace(
                "(Path(__file__).resolve().parents[4]/'data/prepared/reference/isa')",
                'Path(__file__).resolve().parents[2]',
            ).replace('cost_model_mix.models.isa_reference.', 'cost_model_op.').encode()
            self.assertEqual(hashlib.sha256(original).hexdigest(), r['source_sha256'])

    def test_default_isa_implementation_is_unchanged_snapshot(self):
        self.assertEqual(DifferentialModel.__module__, 'cost_model_mix.models.isa_reference.model')

    def test_original_relations_not_overwritten_by_missing_ranges(self):
        for raw, expected in [('candidate_better', 'right_better'),
                              ('baseline_better', 'left_better'),
                              ('indistinguishable', 'indistinguishable'),
                              ('insufficient_evidence', 'insufficient_evidence')]:
            with self.subTest(raw=raw):
                r = Harness(raw).predict(request(), 'isa-only')
                row = r['pairwise_relations'][0]
                self.assertEqual(row['relation'], expected)
                trace = row['traces'][0]
                self.assertEqual(trace['verdict_policy'], 'original-isa')
                self.assertEqual(trace['execution_status'], 'completed')
                self.assertIsNone(trace['bounds'])
                self.assertNotIn('error_type', trace)

    def test_baseline_and_reference_share_original_raw_analysis(self):
        p = Harness()
        baseline = p.predict(request(), 'isa-only')
        reference = p.predict(request(), 'reference-isa')
        self.assertEqual(p.models['isa'].calls, 1)
        self.assertEqual(baseline['pairwise_relations'][0]['relation'],
                         reference['pairwise_relations'][0]['relation'])

    def test_mix_fallback_uses_original_isa(self):
        p = Harness()
        p.models['ttgir'].result = 'insufficient_evidence'
        row = p.predict(request(), 'mix')['pairwise_relations'][0]
        self.assertEqual(row['traces'][0]['relation'], 'insufficient_evidence')
        self.assertEqual(row['relation'], 'right_better')
        self.assertEqual(row['traces'][-1]['verdict_policy'], 'original-isa')

    def test_explicit_interval_ttgir_requires_range_evidence(self):
        r = Harness(config={'ttgir_verdict_policy': 'interval'}).predict(request(), 'ttgir-only')
        self.assertEqual(r['pairwise_relations'][0]['relation'], 'insufficient_evidence')
        self.assertEqual(r['calls']['isa'], 0)

    def test_no_implicit_analysis_deadline(self):
        from cost_model_mix.budget import analysis_budget
        with patch('cost_model_mix.api.analysis_budget', wraps=analysis_budget) as budget:
            r = Harness().predict(request(), 'isa-only')
        budget.assert_called_once_with(None)
        self.assertEqual(r['pairwise_relations'][0]['relation'], 'right_better')

    def test_explicit_timeout_is_execution_incompleteness(self):
        row = Harness(TimeoutError('explicit execution budget')).predict(request(), 'isa-only')['pairwise_relations'][0]
        trace = row['traces'][0]
        self.assertEqual(trace['execution_status'], 'timed_out')
        self.assertEqual(trace['error_type'], 'TimeoutError')
        self.assertEqual(trace['relation'], 'insufficient_evidence')
        self.assertNotIn('evidence', trace)

    def test_cycle_review_preserves_original_isa_contract(self):
        def result(case):
            left = case['baseline']['kernels'][0]['id']
            right = case['candidate']['kernels'][0]['id']
            return 'candidate_better' if (left, right) == ('0', '2') else 'baseline_better'
        p = Harness(result)
        r = p.predict(request(3), 'isa-only')
        self.assertEqual(len(r['conflicts']), 1)
        for row in r['pairwise_relations']:
            self.assertEqual(row['decided_by'], 'isa_cycle_review')
            self.assertEqual(row['relation'], 'conflict')
            self.assertEqual(row['traces'][-1]['verdict_policy'], 'original-isa')

    def test_shipped_configs_have_no_model_or_worker_deadline(self):
        for name in ('local.json', 'local-v2.json'):
            c = json.loads((ROOT / 'configs' / name).read_text())
            self.assertIsNone(c['prediction']['analysis_timeout_seconds'])
            self.assertIsNone(c['suite']['per_group_timeout_seconds'])
