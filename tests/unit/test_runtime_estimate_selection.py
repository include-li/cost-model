import unittest
from cost_model_ttgir.selection import select


class RuntimeEstimateSelection(unittest.TestCase):
    def request(self):
        return {'id':'runtime-estimate-test','candidates':[{'id':c,'layout_identity':c,'ttgir':{}} for c in ['a','b']]}

    def score(self,candidate,runtime=True,unsupported=False):
        cid=candidate['id']
        if unsupported and cid=='b':return {'status':'unscorable','score':None,'reason_code':'unsupported_primitive'}
        return {'status':'scored','score':1. if cid=='a' else 4.,'comparability_key':'same-domain',
            'witness_scores':{'separate':1. if cid=='a' else 4.,'fused':10. if cid=='a' else 5.},
            'analysis_approximations':[{'kind':'runtime-data loop bound'}] if runtime else []}

    def test_legacy_runtime_annotations_do_not_change_point_selection(self):
        result=select(self.request(),self.score)
        self.assertEqual(result['selected_candidate'],'a')
        self.assertEqual(result['analysis_counts']['score_requests'],2)
        self.assertNotIn('runtime_estimate_policy',result)

    def test_legacy_witnesses_are_diagnostic_only(self):
        result=select(self.request(),lambda c:self.score(c,runtime=False))
        self.assertEqual(result['selected_candidate'],'a')
        self.assertEqual(result['analysis_counts']['not_started'],0)

    def test_structural_address_estimate_uses_the_same_explicit_policy(self):
        def score(candidate):
            row=self.score(candidate)
            row['analysis_approximations']=[]
            row['analysis_semantics']={'runtime_data_estimates':True}
            return row
        result=select(self.request(),score)
        self.assertEqual(result['selected_candidate'],'a')
        self.assertEqual(result['analysis_counts']['not_started'],0)

    def test_unsupported_work_is_not_hidden_by_other_runtime_estimates(self):
        result=select(self.request(),lambda c:self.score(c,unsupported=True))
        self.assertEqual(result['unjudged_layouts']['b']['reason_code'],'unsupported_primitive')
        self.assertNotIn('runtime_estimate_policy',result)
