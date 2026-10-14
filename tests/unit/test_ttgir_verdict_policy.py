"""Native TTGIR eligibility is sufficient; auxiliary intervals are optional."""
import unittest
from unittest.mock import patch

from cost_model_mix.api import Predictor
from test_isa_verdict_contract import Bounds, Harness, request


class TTGIRVerdictPolicyTests(unittest.TestCase):
    def harness(self, raw='candidate_better', policy=None):
        p = Harness(config={} if policy is None else {'ttgir_verdict_policy': policy})
        p.models['ttgir'].result = raw
        p.bounds['ttgir'] = Bounds(forbidden=True)
        return p

    def test_native_direction_ends_mix_without_interval_or_isa(self):
        for raw, expected in [('candidate_better', 'right_better'),
                              ('baseline_better', 'left_better')]:
            for policy in (None, 'native'):
                with self.subTest(raw=raw, policy=policy):
                    p = self.harness(raw, policy)
                    with patch('cost_model_mix.api.decide', side_effect=AssertionError('Interval veto')):
                        r = p.predict(request(), 'mix')
                    row = r['pairwise_relations'][0]
                    self.assertEqual(row['relation'], expected)
                    self.assertEqual(row['decided_by'], 'ttgir')
                    self.assertEqual(r['calls'], {'ttgir': 1, 'isa': 0})
                    self.assertEqual(p.models['isa'].calls, 0)
                    trace = row['traces'][0]
                    self.assertEqual(trace['verdict_policy'], 'original-ttgir')
                    self.assertTrue(trace['reference_point_only'])
                    self.assertIsNone(trace['bounds'])
                    self.assertIsNone(trace['local_gap'])
                    self.assertEqual(trace['evidence']['result'], raw)

    def test_cross_zero_auxiliary_range_does_not_veto_native(self):
        p = self.harness()
        with patch.object(p.bounds['ttgir'], 'analyze', return_value={
                'difference_interval': [-100., 100.], 'missing_bound_evidence': []}) as analyze:
            r = p.predict(request(), 'mix')
        analyze.assert_not_called()
        self.assertEqual(r['pairwise_relations'][0]['relation'], 'right_better')

    def test_indistinguishable_and_native_refusals_fall_back(self):
        for raw in ('indistinguishable', 'insufficient_evidence', 'requires_isa'):
            with self.subTest(raw=raw):
                r = self.harness(raw).predict(request(), 'mix')
                row = r['pairwise_relations'][0]
                self.assertEqual(row['traces'][0]['relation'], raw)
                self.assertEqual(row['relation'], 'right_better')
                self.assertEqual(row['decided_by'], 'isa')
                self.assertEqual(row['traces'][-1]['verdict_policy'], 'original-isa')
                self.assertEqual(r['calls'], {'ttgir': 1, 'isa': 1})

    def test_failure_and_timeout_remain_execution_states(self):
        for exc, expected in [(ValueError('invalid caller'), 'failed'),
                              (TimeoutError('explicit budget'), 'timed_out')]:
            with self.subTest(expected=expected):
                r = self.harness(exc).predict(request(), 'mix')
                row = r['pairwise_relations'][0]
                trace = row['traces'][0]
                self.assertEqual(trace['execution_status'], expected)
                self.assertEqual(trace['verdict_policy'], 'original-ttgir')
                self.assertTrue(trace['reference_point_only'])
                self.assertNotIn('evidence', trace)
                self.assertEqual(row['decided_by'], 'isa')

    def test_ttgir_only_does_not_fallback_on_native_refusal(self):
        for raw in ('indistinguishable', 'insufficient_evidence', 'requires_isa'):
            with self.subTest(raw=raw):
                r = self.harness(raw).predict(request(), 'ttgir-only')
                expected = 'insufficient_evidence' if raw == 'requires_isa' else raw
                self.assertEqual(r['pairwise_relations'][0]['relation'], expected)
                self.assertEqual(r['calls']['isa'], 0)

    def test_explicit_interval_retains_veto(self):
        p = Harness(config={'ttgir_verdict_policy': 'interval'})
        r = p.predict(request(), 'mix')
        trace = r['pairwise_relations'][0]['traces'][0]
        self.assertEqual(trace['verdict_policy'], 'interval-gated-ttgir')
        self.assertEqual(trace['relation'], 'insufficient_evidence')
        self.assertFalse(trace['reference_point_only'])
        self.assertTrue(trace['bounds']['missing_bound_evidence'])
        self.assertEqual(r['calls']['isa'], 1)

    def test_reference_raw_evidence_is_shared_and_unmodified(self):
        p = self.harness()
        ref = p.predict(request(), 'reference-ttgir')['pairwise_relations'][0]
        native = p.predict(request(), 'ttgir-only')['pairwise_relations'][0]
        self.assertEqual(ref['relation'], native['relation'])
        self.assertEqual(ref['traces'][0]['evidence'], native['traces'][0]['evidence'])
        self.assertEqual(ref['traces'][0]['verdict_policy'], 'reference-ttgir-point')
        self.assertEqual(p.models['ttgir'].calls, 1)

    def test_reference_does_not_use_explicit_interval_policy(self):
        r = self.harness(policy='interval').predict(request(), 'reference-ttgir')
        self.assertEqual(r['pairwise_relations'][0]['relation'], 'right_better')

    def test_effective_policy_isolates_final_cache(self):
        p = Harness()
        native = p.predict(request(), 'ttgir-only')
        p.config['ttgir_verdict_policy'] = 'interval'
        interval = p.predict(request(), 'ttgir-only')
        p.config['ttgir_verdict_policy'] = 'native'
        restored = p.predict(request(), 'ttgir-only')
        self.assertEqual(native['pairwise_relations'][0]['relation'], 'right_better')
        self.assertEqual(interval['pairwise_relations'][0]['relation'], 'insufficient_evidence')
        self.assertTrue(restored['pairwise_relations'][0]['traces'][0]['cache_hit'])
        self.assertEqual(p.models['ttgir'].calls, 1)

    def test_unknown_policy_is_rejected_before_initialization(self):
        for policy in ('lenient', '', None, 1):
            with self.subTest(policy=policy):
                with self.assertRaisesRegex(ValueError, 'ttgir_verdict_policy'):
                    Predictor({'ttgir_verdict_policy': policy})

    @staticmethod
    def cyclic_result(case):
        left = case['baseline']['kernels'][0]['id']
        right = case['candidate']['kernels'][0]['id']
        return 'candidate_better' if (left, right) == ('0', '2') else 'baseline_better'

    def test_native_cycle_is_reviewed_by_original_isa(self):
        p = self.harness(self.cyclic_result)
        p.models['isa'].result = 'indistinguishable'
        r = p.predict(request(3), 'mix')
        self.assertEqual(r['calls'], {'ttgir': 3, 'isa': 3})
        self.assertEqual(r['conflicts'], [])
        for row in r['pairwise_relations']:
            self.assertEqual(row['decided_by'], 'isa_cycle_review')
            self.assertEqual(row['relation'], 'indistinguishable')
            self.assertEqual(row['traces'][-1]['verdict_policy'], 'original-isa')

    def test_persistent_native_cycle_is_not_published_as_order(self):
        p = self.harness(self.cyclic_result)
        p.models['isa'].result = self.cyclic_result
        r = p.predict(request(3), 'mix')
        self.assertEqual(len(r['conflicts']), 1)
        self.assertTrue(all(row['relation'] == 'conflict' for row in r['pairwise_relations']))


if __name__ == '__main__':
    unittest.main()
