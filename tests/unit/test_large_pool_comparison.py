import gzip
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


def load_tool():
    # The test works both in the isolated source batch and after integration.
    path = Path(__file__).resolve().parents[2]/'tools'/'run_large_pool_comparison.py'
    spec = importlib.util.spec_from_file_location('large_pool_comparison', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class FakePredictor:
    def __init__(self, cyclic=False, unresolved=False):
        self.calls = []; self.cyclic = cyclic; self.unresolved = unresolved
    def predict(self, request, mode, strategy):
        assert len(request['candidates']) == 2
        self.calls.append((request, mode, strategy))
        a, b = [c['id'] for c in request['candidates']]
        relation = 'insufficient_evidence' if self.unresolved else 'left_better'
        if self.cyclic and mode == 'mix' and (a, b) == ('a', 'c'): relation = 'right_better'
        return {'pairwise_relations': [{'left': a, 'right': b, 'relation': relation,
                'decided_by': 'isa' if mode == 'isa-only' else 'ttgir',
                'traces': [{'layer': 'isa', 'execution_status': 'completed', 'full_cost_evidence': [1,2,3]}]}],
            'calls': {'ttgir': int(mode=='mix'), 'isa': int(mode=='isa-only')},
            'code_hash': 'model', 'config_hash': 'config', 'bound_policy_hash': 'bounds', 'calibration_hashes': {}}


class LiftedLegacyTests(unittest.TestCase):
    def run_case(self, predictor, count=3):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        request = {'id': 'whole-pool', 'candidates': [{'id': chr(97+i)} for i in range(count)]}
        result = load_tool().lifted_pairwise(request, predictor, 'mix', Path(temporary.name)/'evidence')
        return result, Path(temporary.name)/'evidence'

    def test_full_graph_uses_only_legal_public_two_candidate_requests(self):
        p = FakePredictor(); result, folder = self.run_case(p, 6)
        self.assertEqual(result['comparison_count'], 15)
        self.assertEqual(len(p.calls), 15)
        self.assertEqual(result['best_candidate_set'], ['a'])
        self.assertTrue(result['legacy_input_contract_unchanged'])
        self.assertEqual(result['candidate_count'], 6)
        self.assertEqual(len(list(folder.glob('*.gz'))), 15)

    def test_complete_evidence_is_archived_not_discarded(self):
        result, folder = self.run_case(FakePredictor())
        evidence = result['pairwise_relations'][0]['evidence']
        with gzip.open(evidence['path'], 'rt') as f: full = json.load(f)
        self.assertEqual(full['pairwise_relations'][0]['traces'][0]['full_cost_evidence'], [1,2,3])
        self.assertEqual(result['pairwise_relations'][0]['traces'][0]['execution_status'], 'completed')

    def test_cycle_has_original_isa_review_before_derive(self):
        p = FakePredictor(cyclic=True); result, folder = self.run_case(p)
        self.assertEqual(len(p.calls), 6)
        self.assertEqual(result['calls'], {'ttgir': 3, 'isa': 3})
        self.assertEqual(result['best_candidate_set'], ['a'])
        self.assertFalse(result['conflicts'])
        self.assertTrue(all(r['decided_by']=='isa_cycle_review' for r in result['pairwise_relations']))

    def test_unknown_pairs_are_preserved(self):
        result, folder = self.run_case(FakePredictor(unresolved=True))
        self.assertEqual(len(result['unresolved_pairs']), 3)
        self.assertEqual(result['best_candidate_set'], ['a','b','c'])


if __name__ == '__main__': unittest.main()
