import unittest
from cost_model_mix.benchmark.relation_evaluate import audit_relations


def prediction(tiers, unknown=()):
    return {'selected_candidate':tiers[0][0],'best_candidate_set':tiers[0],'layer_rankings':{'ttgir':tiers},
        'candidate_scores':{'ttgir':{c:{'status':'scored','score':i,'comparability_key':'one'} for i,t in enumerate(tiers) for c in t},'isa':{}},
        'unjudged_layouts':{c:{} for c in unknown}}


class RelationAuditTests(unittest.TestCase):
    def test_transitive_edges_are_offline_and_layer_local(self):
        p=prediction([['a'],['b'],['c']]);r=audit_relations(p,{'a':1,'b':2,'c':4},{'a':[1,1.01],'b':[2,2.01],'c':[4,4.01]})
        self.assertEqual(r['layers']['ttgir']['relations']['sample_separated']['correct'],3)
        self.assertEqual(r['layers']['isa']['relations']['sample_separated']['judged'],0)

    def test_missing_and_close_truth_not_fabricated_significance(self):
        r=audit_relations(prediction([['a'],['b'],['c']]),{'a':1,'b':1.02,'c':2})
        self.assertEqual(r['pair_evidence_counts'],{'small_gap':1,'point_only':2,'sample_separated':0})

    def test_wrong_best_not_hidden_by_overall_accuracy(self):
        r=audit_relations(prediction([['b'],['a'],['c']]),{'a':1,'b':2,'c':4},{'a':[1],'b':[2],'c':[4]})
        self.assertEqual(r['ttgir_eliminated_true_best'],['a']);self.assertFalse(r['near_optimal_success'])
        self.assertEqual(r['layers']['ttgir']['true_best_incident_separated_relations']['direction_accuracy'],.5)

    def test_incomparable_domains_not_connected(self):
        p=prediction([['a'],['b']]);p['candidate_scores']['ttgir']['b']['comparability_key']='other'
        r=audit_relations(p,{'a':1,'b':2},{'a':[1],'b':[2]})
        self.assertEqual(r['layers']['ttgir']['relations']['sample_separated']['judged'],0)
