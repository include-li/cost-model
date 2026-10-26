"""Actual timing-blind Q18 scores, no compilation or GPU activity."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cost_model_mix.ranking_api import RankingPredictor
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json, digest
from cost_model_mix.budget import AnalysisTimeout

ROOT = Path(__file__).resolve().parents[2]


class NativeRankingIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = read_json(ROOT/'configs/native-ranking-v1.json')['prediction']
        cls.predictor = RankingPredictor(cls.config)

    def make_request(self, directory, count=60, loop=False):
        candidates, contract = [], {}
        for i in range(count):
            folder = Path(directory)/str(i)
            folder.mkdir()
            asm = folder/'kernel.amdgcn'
            body = 'v_add_f32 v0, v0, v1\n'*(i+1)
            if loop:
                body = '.LBB0_0:\n' + body + 's_cbranch_scc1 .LBB0_0\n.LBB0_1:\ns_endpgm\n'
            else:
                body += 's_endpgm\n'
            asm.write_text(body)
            tt = folder/'kernel.ttgir'
            tt.write_text('module attributes {"ttg.num-warps" = 4 : i32} {}')
            md = folder/'metadata.json'
            md.write_text(json.dumps({'name': 'synthetic', 'num_warps': 4, 'shared': 0, 'n_regs': 8}))
            spec = {'kernels': [{'amdgcn': str(asm), 'ttgir': str(tt), 'metadata': str(md)}]}
            candidates.append({'id': str(i), 'layout_identity': digest(asm), 'layers': {'isa': spec}})
            contract.update({str(p): digest(p) for p in (asm, tt, md)})
        return {'schema': 'mix-request.v1', 'id': 'native-rank-test',
                'instance': {'sizes': {'N': 64}}, 'candidates': candidates,
                'read_contract': {'isa': contract, 'ttgir': {}}}

    def test_sixty_actual_independent_scores_cache_and_pool_invariance(self):
        with tempfile.TemporaryDirectory() as directory:
            req = self.make_request(directory)
            p = self.predictor
            with patch.object(p.models['isa'], 'compare', side_effect=AssertionError('pairwise forbidden')):
                result = p.predict(req, 'isa-only', 'independent-score')
            self.assertEqual(result['selected_candidate'], '0')
            self.assertEqual(result['calls']['isa'], 60)
            self.assertEqual(result['analysis_counts']['isa']['live_analyses'], 60)
            self.assertEqual(result['comparison_count'], 0)
            self.assertEqual(result['effective_prediction_config']['independent_score_policy'], 'native-ranking')
            for s in result['candidate_scores']['isa'].values():
                self.assertEqual(s['status'], 'scored', s.get('reason'))
                self.assertTrue(s['not_a_complete_elapsed_time_prediction'])
            smaller = copy.deepcopy(req)
            smaller['candidates'] = [req['candidates'][17]]
            smaller['id'] = 'singleton'
            again = p.predict(smaller, 'isa-only', 'independent-score')
            before = result['candidate_scores']['isa']['17']
            after = again['candidate_scores']['isa']['17']
            self.assertEqual(before['score'], after['score'])
            self.assertTrue(after['cache_hit'])
            # Verify with a live, empty-cache analysis as well, not only reuse.
            p.candidate_score_cache.clear()
            live = p.predict(smaller, 'isa-only', 'independent-score')
            self.assertEqual(before['score'], live['candidate_scores']['isa']['17']['score'])
            self.assertFalse(live['candidate_scores']['isa']['17']['cache_hit'])

    def test_q18_native_loop_is_not_mislabelled_strict_full_cost(self):
        with tempfile.TemporaryDirectory() as directory:
            req = self.make_request(directory, count=2, loop=True)
            result = self.predictor.predict(req, 'isa-only', 'independent-score')
            self.assertEqual(result['selected_candidate'], '0')
            for row in result['candidate_scores']['isa'].values():
                self.assertTrue(row['stages'][0]['native_ranking']['approximations'])
            strict = RankingPredictor(dict(self.config, independent_score_policy='strict-complete'))
            diagnostic = strict.predict(req, 'isa-only', 'independent-score')
            self.assertIsNone(diagnostic['selected_candidate'])
            self.assertTrue(all(x['reason_code'] == 'unbound_native_recurrence'
                                for x in diagnostic['candidate_scores']['isa'].values()))

    def test_timeout_is_execution_status_not_missing_model_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            req = self.make_request(directory, count=1)
            with patch('cost_model_mix.ranking_scoring.score_plan', side_effect=AnalysisTimeout('unit budget')):
                result = self.predictor.predict(req, 'isa-only', 'independent-score')
            row = result['candidate_scores']['isa']['0']
            self.assertEqual(row['execution_status'], 'timed_out')
            self.assertEqual(row['reason_code'], 'execution_timeout')
            self.assertIsNone(result['selected_candidate'])

    def test_unknown_policy_rejected(self):
        with self.assertRaises(ValueError):
            RankingPredictor(dict(self.config, independent_score_policy='relax-everything'))

    def test_timing_firewall_remains_inherited(self):
        from cost_model_mix.inputs import InputError
        with tempfile.TemporaryDirectory() as directory:
            req = self.make_request(directory, count=1)
            req['instance']['winner'] = '0'
            with self.assertRaises(InputError):
                self.predictor.predict(req, 'isa-only', 'independent-score')

    def test_old_public_predictor_remains_strict_and_pairwise_default(self):
        self.assertNotIn('native-ranking', Predictor.__module__)
        legacy_config = dict(self.config)
        legacy_config.pop('independent_score_policy')
        legacy = Predictor(legacy_config)
        with tempfile.TemporaryDirectory() as directory:
            req = self.make_request(directory, count=1, loop=True)
            result = legacy.predict(req, 'isa-only', 'independent-score')
            self.assertIsNone(result['selected_candidate'])


if __name__ == '__main__':
    unittest.main()
