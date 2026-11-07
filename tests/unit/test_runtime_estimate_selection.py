import unittest
from cost_model_mix.selection import select


class RuntimeEstimateSelection(unittest.TestCase):
    def request(self):
        return {'id':'runtime-estimate-test','candidates':[{'id':c,'layout_identity':c} for c in ['a','b']]}

    def score(self,candidate,layer,runtime=True,unsupported=False):
        cid=candidate['id']
        if layer=='isa':return {'status':'scored','score':2. if cid=='a' else 3.,'comparability_key':'native'}
        if unsupported and cid=='b':return {'status':'unscorable','reason_code':'unsupported_primitive'}
        return {'status':'scored','score':1. if cid=='a' else 4.,'comparability_key':'same-domain',
            'witness_scores':{'separate':1. if cid=='a' else 4.,'fused':10. if cid=='a' else 5.},
            'analysis_approximations':[{'kind':'runtime-data loop bound'}] if runtime else []}

    def test_runtime_estimates_choose_disclosed_witness_envelope_in_ttgir(self):
        result=select(self.request(),self.score,prefer_runtime_estimates=True)
        self.assertEqual(result['selected_candidate'],'b')
        self.assertEqual(result['calls'],{'ttgir':2,'isa':0})
        self.assertEqual(result['selection_cost']['score'],5.)
        self.assertEqual(result['runtime_estimate_policy']['witness_reduction'],'conservative maximum over retained backend witnesses')

    def test_static_backend_ambiguity_still_uses_native_evidence(self):
        result=select(self.request(),lambda c,l:self.score(c,l,runtime=False),prefer_runtime_estimates=True)
        self.assertEqual(result['selected_candidate'],'a')
        self.assertEqual(result['calls']['isa'],2)

    def test_structural_address_estimate_uses_the_same_explicit_policy(self):
        def score(candidate,layer):
            row=self.score(candidate,layer)
            if layer=='ttgir':
                row['analysis_approximations']=[]
                row['analysis_semantics']={'runtime_data_estimates':True}
            return row
        result=select(self.request(),score,prefer_runtime_estimates=True)
        self.assertEqual(result['selected_candidate'],'b')
        self.assertEqual(result['calls']['isa'],0)

    def test_unsupported_work_is_not_hidden_by_other_runtime_estimates(self):
        result=select(self.request(),lambda c,l:self.score(c,l,unsupported=True),prefer_runtime_estimates=True)
        self.assertEqual(result['calls']['isa'],2)
        self.assertNotIn('runtime_estimate_policy',result)
