import copy
import unittest
from cost_model_mix.api import Predictor
from cost_model_mix.execution import execution_scope, evidence_enabled, fast_prediction


class OutputPolicyTests(unittest.TestCase):
    def test_scope_validation_and_exception_restore(self):
        self.assertTrue(evidence_enabled())
        with execution_scope('fast'):
            self.assertFalse(evidence_enabled())
            with execution_scope('evidence'):self.assertTrue(evidence_enabled())
            self.assertFalse(evidence_enabled())
        with self.assertRaises(ValueError):
            with execution_scope('unknown'):pass
        self.assertTrue(evidence_enabled())

    def test_fast_public_result_preserves_decision_and_omits_bulk(self):
        row={'schema':'mix-selection.v1','selected_candidate':'a','selection_layer':'ttgir',
             'best_candidate_set':['a'],'candidate_count':2,'calls':{'ttgir':2,'isa':0},
             'unjudged_layouts':{},'candidate_scores':{'ttgir':{'a':{'score':4.,'witness_scores':{'x':4.}}}},
             'calibration_hashes':{'huge':'proof'},'partial_order':{'edges':[['a','b']]}}
        predictor=Predictor.__new__(Predictor)
        states=[]
        def predict(request,mode=None,diagnostics='full'):
            states.append(evidence_enabled());return copy.deepcopy(row)
        predictor._predict=predict
        request={'candidates':[{'id':'a','layout_identity':'layout-a'}]}
        full=predictor.predict(request,output_mode='evidence');fast=predictor.predict(request,output_mode='fast')
        self.assertEqual(states,[True,False]);self.assertEqual(fast['selected_candidate'],full['selected_candidate'])
        self.assertEqual(fast['selected_layout_identity'],'layout-a');self.assertEqual(fast['selected_score']['score'],4.)
        self.assertEqual(fast['candidate_scores']['ttgir']['a']['score'], 4.)
        self.assertNotIn('partial_order',fast)
        self.assertIn('candidate_scores',full)


class RetryableAnalysisTests(unittest.TestCase):
    def test_timeout_and_execution_failure_are_not_candidate_negative_cache(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from cost_model_mix._resources import prediction_config
        from cost_model_mix.budget import AnalysisTimeout
        from cost_model_mix.storage import digest
        predictor=Predictor(prediction_config())
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'kernel.ttgir';path.write_text('module {}')
            candidate={'id':'a','layout_identity':'a','layers':{'ttgir':{'kernels':[{'ttgir':str(path)}]}}}
            request={'schema':'mix-request.v1','id':'retry','instance':{},'candidates':[candidate],
                     'read_contract':{'ttgir':{str(path):digest(path)}}}
            for error in (AnalysisTimeout('budget'),RuntimeError('transient failure')):
                predictor.candidate_score_cache.clear()
                with patch('cost_model_mix.core.plan.score_plan',side_effect=[error,{'score':1.,'dpp_eligible':False}]) as compute:
                    first=predictor.score_candidate(request,candidate,'ttgir')
                    second=predictor.score_candidate(request,candidate,'ttgir')
                self.assertNotEqual(first['execution_status'],'completed')
                self.assertEqual(second['status'],'scored');self.assertEqual(compute.call_count,2)
