import unittest
from cost_model_mix.api import Predictor
from cost_model_mix.inputs import InputError,validate_independent_request
from cost_model_mix.configuration import resolve_strategy,validate_modes
from test_independent_selection import request,good
from cost_model_mix.selection import select


class IndependentContracts(unittest.TestCase):
    def test_strategy_is_explicit_not_an_implicit_model_mode(self):
        self.assertEqual(resolve_strategy({}),'pairwise')
        self.assertEqual(resolve_strategy({'selection_strategy':'independent-score'}),'independent-score')
        self.assertEqual(resolve_strategy({'selection_strategy':'independent-score'},'pairwise'),'pairwise')
        with self.assertRaises(ValueError):resolve_strategy({'selection_strategy':'auto'})
    def test_bad_and_duplicate_modes_rejected_before_workers(self):
        self.assertEqual(validate_modes('mix, isa-only','independent-score'),['mix','isa-only'])
        for modes in (['mix','mix'],['reference-isa'],[]):
            with self.assertRaises(ValueError):validate_modes(modes,'independent-score')
    def test_public_candidate_api_cannot_bypass_label_firewall(self):
        p=object.__new__(Predictor);r=request();r['instance']['winner']='0'
        with self.assertRaises(InputError):p.score_candidate(r,r['candidates'][0],'isa')
    def test_public_candidate_api_rejects_undeclared_layout(self):
        p=object.__new__(Predictor);r=request()
        with self.assertRaises(InputError):p.score_candidate(r,{'id':'foreign','layout_identity':'foreign','layers':{}},'isa')
    def test_new_candidate_ids_are_unambiguous_strings(self):
        r=request();r['candidates'][0]['id']=0
        with self.assertRaises(InputError):validate_independent_request(r)
    def test_boolean_is_not_a_valid_cost(self):
        r=request(1);p=select(r,lambda c,l:good(True),mode='isa-only')
        self.assertIsNone(p['selected_candidate'])
    def test_counters_distinguish_cache_and_actual_analysis(self):
        r=request(2)
        def scorer(c,l):return good(int(c['id']),analysis_invoked=False,cache_hit=True)
        p=select(r,scorer,'isa-only')
        self.assertEqual(p['analysis_counts']['isa']['score_requests'],2)
        self.assertEqual(p['analysis_counts']['isa']['live_analyses'],0)
        self.assertEqual(p['analysis_counts']['isa']['cache_hits'],2)
        self.assertEqual(p['candidate_dispositions']['0']['state'],'selected_execution_representative')

    def test_negative_or_nan_resource_is_not_hidden_by_a_positive_max(self):
        from types import SimpleNamespace
        from cost_model_mix.scoring import region_cost,Unscorable
        context=SimpleNamespace(incoming_blocks=1)
        for bad in (-1.,float('nan')):
            region=SimpleNamespace(critical_latency=4.,barrier_cycles=0.,resource_demand={},
                                   active_service_demand={'VALU':4.,'VMEM':bad})
            model=SimpleNamespace(_region_service=lambda *a:region.active_service_demand)
            with self.assertRaises(Unscorable):region_cost(model,region,context)

    def test_malformed_request_is_an_input_error_not_a_model_verdict(self):
        r=request();r['candidates'][0]['layers']=None
        with self.assertRaises(InputError):validate_independent_request(r)

    def test_observer_failure_cannot_change_model_state_or_escape(self):
        p=object.__new__(Predictor)
        def broken(event):raise RuntimeError('logger is unavailable')
        p.score_observer=broken
        p._notify_score_event('analysis_started','c0','isa')
        self.assertEqual(p.score_observer_errors[0]['error_type'],'RuntimeError')
