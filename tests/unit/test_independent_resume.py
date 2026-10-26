import copy
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from cost_model_mix.storage import identity

ROOT = Path(__file__).resolve().parents[2]


def load_tool():
    sys.path.insert(0, str(ROOT/'tools'))
    try:
        spec = importlib.util.spec_from_file_location('resume_independent_run', ROOT/'tools'/'resume_independent_run.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.pop(0)


class ResumeContracts(unittest.TestCase):
    def setUp(self):
        self.tool = load_tool()
        self.request = {'candidates': [{'id': 'a'}]}
        self.config = {'selection_strategy': 'independent-score', 'independent_score_policy': 'native-ranking', 'mode': 'mix'}
        effective = dict(self.config, mode='isa-only')
        self.prediction = {'schema': 'mix-selection.v1', 'request_hash': identity(self.request),
            'code_hash': 'frozen-code', 'mode': 'isa-only', 'selection_strategy': 'independent-score',
            'candidate_count': 1, 'best_candidate_set': ['a'], 'effective_prediction_config': effective,
            'effective_config_hash': identity(effective)}

    def validate(self, prediction):
        return self.tool.validate_prediction(prediction, self.request, 'isa-only', self.config, 'frozen-code')

    def test_same_run_contract_is_restorable(self):
        self.assertIs(self.validate(self.prediction), self.prediction)
        # Omitted fixed identity metadata still denotes the sole native model.
        self.config.pop('independent_score_policy')
        self.config.pop('selection_strategy')
        self.assertIs(self.validate(self.prediction), self.prediction)

    def test_changed_request_code_strategy_and_policy_are_rejected(self):
        for key, value in [('request_hash', 'other'), ('code_hash', 'other'), ('selection_strategy', 'pairwise'),
                           ('effective_config_hash', 'other'), ('candidate_count', 60), ('mode', 'mix')]:
            p = copy.deepcopy(self.prediction); p[key] = value
            with self.assertRaises(ValueError): self.validate(p)

    def test_unknown_candidate_is_rejected(self):
        p = copy.deepcopy(self.prediction); p['best_candidate_set'] = ['foreign']
        with self.assertRaises(ValueError): self.validate(p)

    def test_bad_worker_counts_fail_before_opening_anything(self):
        for count in (0, 3, True):
            with self.assertRaises(ValueError): self.tool.run('does-not-exist', count)

    def test_source_inventory_additions_are_not_silently_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); (root/'src').mkdir(); (root/'src'/'new.py').write_text('pass')
            with patch.object(self.tool, 'ROOT', root):
                with self.assertRaises(ValueError): self.tool.frozen_check({})

    def test_group_cache_release_clears_evidence_and_reconstructs_both_models(self):
        from types import SimpleNamespace
        calls = []
        p = SimpleNamespace(candidate_score_cache={'large': object()},  models={'ttgir': object(), 'isa': object()},
                            _reset_score_model=lambda layer, diagnostic: calls.append(layer))
        receipt = self.tool.release_group_cache(p)
        self.assertEqual(receipt['cached_scores_evicted'], 1)
        self.assertEqual(calls, ['ttgir', 'isa'])
        for name in ('candidate_score_cache',):
            self.assertEqual(getattr(p,name), {})

    def test_cache_release_occurs_after_group_locals_are_destroyed(self):
        with patch.object(self.tool, '_resume_group_work', return_value={'exit_code': 0}) as work:
            with patch.object(self.tool, 'release_group_cache', return_value={'scope': 'group'}) as release:
                result = self.tool.resume_group('group')
        work.assert_called_once_with('group')
        release.assert_called_once()
        self.assertEqual(result['group_cache_release'], {'scope': 'group'})

    def test_original_source_hash_is_independent_of_controller_script(self):
        base = {str(ROOT/'src/cost_model_mix/example.py'): 'same'}
        a = self.tool.code_hash(base)
        self.assertEqual(a, self.tool.code_hash(dict(base, **{str(ROOT/'tools/new-controller.py'): 'different'})))


if __name__ == '__main__': unittest.main()
