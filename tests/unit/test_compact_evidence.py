import unittest
from cost_model_mix.evidence import compact_prediction


class CompactEvidenceTests(unittest.TestCase):
    def test_scores_decisions_and_provenance_kept_without_geometry(self):
        full={'selected_candidate':'a','best_candidate_set':['a'],'partial_order':{'edges':[['a','b']]},
            'request_hash':'req','code_hash':'code','calibration_hashes':{'isa':{'asset':'hash'}},
            'candidate_scores':{'ttgir':{'a':{'status':'scored','score':4,'comparability_key':'domain',
                'witness_scores':{'one':4},'stages':[{'artifact_hashes':{'kernel':'digest'},'regions':[{'geometry':['large']}]}]},
                'b':{'status':'unscorable','reason_code':'missing','evidence_gaps':{'unknown_work':{'x':1},'completed_stages':['large']}}},'isa':{}}}
        small=compact_prediction(full)
        for key in ('selected_candidate','best_candidate_set','partial_order','request_hash','code_hash'):
            self.assertEqual(small[key],full[key])
        self.assertNotIn('stages',small['candidate_scores']['ttgir']['a'])
        self.assertEqual(small['candidate_scores']['ttgir']['a']['stage_artifacts'],[{'kernel':'digest'}])
        self.assertIn('evidence_gaps_identity',small['candidate_scores']['ttgir']['b'])
        self.assertIn('calibration_identity',small)
        self.assertIn('regions',full['candidate_scores']['ttgir']['a']['stages'][0])
