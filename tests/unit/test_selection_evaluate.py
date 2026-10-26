import unittest
from cost_model_mix.benchmark.selection_evaluate import measured_costs,_summary

class SelectionEvaluationTests(unittest.TestCase):
    def test_connected_measured_points_not_missing_pair_fabrication(self):
        group={'candidate_ids':{'a':'0','b':'1','c':'2'},'comparisons':[
            {'source_id':'ab','variant_ids':{'baseline':'a','candidate':'b'}},
            {'source_id':'ac','variant_ids':{'baseline':'a','candidate':'c'}}]}
        costs,evidence=measured_costs(group,lambda r:{'median_ratio_baseline_over_candidate':2 if r['source_id']=='ab' else 4})
        self.assertEqual(costs,{'0':1.,'1':.5,'2':.25});self.assertEqual(len(evidence),2)
    def test_incomplete_truth_not_silently_removed(self):
        group={'candidate_ids':{'a':'0','b':'1'},'comparisons':[]}
        with self.assertRaises(ValueError):measured_costs(group,lambda r:{})
    def test_no_selection_is_a_failure_not_zero_regret(self):
        result=_summary([{'operator':'x','success':False,'strict_hit':False,'selected_candidate':None,
            'regret':None,'candidate_judged_rate':0.,'analysis_seconds':1.,'calls':{}}])
        self.assertEqual(result['macro_success_rate'],0.);self.assertIsNone(result['regret']['mean'])
