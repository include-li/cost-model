import copy
import unittest
from collections import Counter
from types import SimpleNamespace
from cost_model_mix.selection import select
from cost_model_mix.scoring import region_cost
from cost_model_mix.inputs import validate_request, InputError


def request(n=3):
    return {'schema':'mix-request.v1','id':'pool','instance':{'sizes':{'N':64}},'read_contract':{},
            'candidates':[{'id':str(i),'layout_identity':str(i).zfill(4),'layers':{}} for i in range(n)]}


def good(score, domain='common', **kw):
    return dict(status='scored', score=score, comparability_key=domain, **kw)


def bad(reason='missing'):
    return dict(status='unscorable', score=None, reason=reason)


class SelectionTests(unittest.TestCase):
    def test_physical_service_overlap_refines_only_the_possible_frontier(self):
        table={('ttgir','0'):good(100,score_bounds={'lower':95,'upper':100}),
               ('ttgir','1'):good(102,score_bounds={'lower':90,'upper':103}),
               ('ttgir','2'):good(200,score_bounds={'lower':180,'upper':200}),
               ('isa','0'):good(20),('isa','1'):good(10)}
        result=self.run_case(table)
        self.assertEqual(result['selected_candidate'],'1')
        self.assertEqual(result['calls'],{'ttgir':3,'isa':2})
        self.assertNotIn(('isa','2'),self.counts)
        self.assertNotIn(['0','1'],result['partial_order']['edges'])

    def test_disjoint_physical_envelopes_keep_ttgir_early_exit(self):
        result=self.run_case({('ttgir',str(i)):good(100+100*i,
            score_bounds={'lower':90+100*i,'upper':110+100*i}) for i in range(3)})
        self.assertEqual(result['selected_candidate'],'0')
        self.assertEqual(result['calls']['isa'],0)

    def test_runtime_bounds_are_disclosed_without_inventing_a_payload_prior(self):
        result=self.run_case({('ttgir',str(i)):good(i,analysis_semantics={'runtime_data_bounds':True}) for i in range(3)})
        self.assertEqual(result['selected_candidate'],'0')
        self.assertFalse(result['full_pool_optimality_supported'])
        self.assertEqual(result['winner_scope'],'conditional_hardware_model')
        self.assertTrue(result['selection_proof_obligations'])

    def test_missing_opcode_bandwidth_is_not_certified_by_a_finite_score(self):
        result=self.run_case({('ttgir',str(i)):good(i,analysis_semantics={'unmatched_memory_service':True}) for i in range(3)})
        self.assertFalse(result['full_pool_optimality_supported'])
        self.assertTrue(result['not_proven_unique_winner'])

    def run_case(self, table, n=3, mode='mix'):
        self.counts=Counter()
        def scorer(c, layer):
            key=(layer,c['id']);self.counts[key]+=1
            return copy.deepcopy(table.get(key,bad()))
        return select(request(n),scorer,mode)

    def test_ttgir_early_unique(self):
        p=self.run_case({('ttgir',str(i)):good(i) for i in range(3)})
        self.assertEqual(p['selected_candidate'],'0');self.assertEqual(p['calls'],{'ttgir':3,'isa':0})
        self.assertEqual(p['comparison_count'],0)

    def test_only_best_plus_unknown_promoted(self):
        p=self.run_case({('ttgir','0'):good(1),('ttgir','1'):good(2),
                         ('isa','0'):good(10),('isa','2'):good(3)})
        self.assertEqual(p['selected_candidate'],'2');self.assertEqual(p['calls']['isa'],2)
        self.assertNotIn(('isa','1'),self.counts)
        self.assertIn('1',p['ttgir_pruned_candidates'])

    def test_all_ties_promoted(self):
        p=self.run_case({('ttgir','0'):good(1),('ttgir','1'):good(1),
                         ('isa','0'):good(5),('isa','1'):good(2),('isa','2'):good(3)})
        self.assertEqual(p['selected_candidate'],'1');self.assertEqual(p['calls']['isa'],3)

    def test_partial_refinement_keeps_upper_layer_winner(self):
        # An ISA score for a non-winner is a different comparability domain,
        # not a proved win over the unrefined upper-layer winner: the winner
        # keeps its rank and the missed refinement is disclosed.
        p=self.run_case({('ttgir','0'):good(1),('ttgir','1'):good(2),
                         ('isa','1'):good(2),('isa','2'):good(3)})
        self.assertEqual(p['selected_candidate'],'0')
        self.assertEqual(p['selection_layer'],'ttgir')
        self.assertNotIn('0',p['unjudged_layouts'])
        self.assertIn('2',p['unjudged_layouts'])
        self.assertEqual(p['candidate_dispositions']['0']['state'],'selected_execution_representative')
        self.assertEqual(p['candidate_dispositions']['0']['eligibility_reasons']['isa']['reason_code'],'insufficient_evidence')
        self.assertIn('0',p['selection_proof_obligations'])
        self.assertEqual(len(p['promotions']),1)
        self.assertTrue(all(c==1 for c in self.counts.values()))

    def test_partially_refined_tie_keeps_upper_layer_tie(self):
        # Only one member of the tied upper-layer frontier refined; the tie is
        # resolved by the upper layer, not by an uncovered cross-domain score.
        p=self.run_case({('ttgir','0'):good(1),('ttgir','1'):good(1),('ttgir','2'):good(2),
                         ('isa','1'):good(5)},mode='mix')
        self.assertEqual(p['selection_layer'],'ttgir');self.assertEqual(p['best_candidate_set'],['0','1'])
        self.assertEqual(p['calls']['isa'],2)

    def test_no_isa_score_no_manufactured_winner(self):
        p=self.run_case({})
        self.assertIsNone(p['selected_candidate']);self.assertEqual(len(p['unjudged_layouts']),3)
        self.assertFalse(p['full_pool_optimality_supported'])

    def test_isa_only_tie_and_unknown_separate(self):
        p=self.run_case({('isa','0'):good(1),('isa','1'):good(1)},mode='isa-only')
        self.assertEqual(p['best_candidate_set'],['0','1']);self.assertEqual(p['selected_candidate'],'0')
        self.assertEqual(list(p['unjudged_layouts']),['2'])

    def test_domains_not_mixed(self):
        p=self.run_case({('isa','0'):good(1,'one-launch'),('isa','1'):good(2,'two-launches')},mode='isa-only')
        self.assertIsNone(p['selected_candidate']);self.assertEqual(len(p['unjudged_layouts']),3)

    def test_sixty_worst_case_linear(self):
        p=self.run_case({('isa',str(i)):good(60-i) for i in range(60)},n=60)
        self.assertEqual(p['candidate_count'],60);self.assertEqual(p['selected_candidate'],'59')
        self.assertEqual(p['calls'],{'ttgir':60,'isa':60});self.assertTrue(all(c==1 for c in self.counts.values()))

    def test_sixty_unrefined_winner_keeps_upper_layer_rank(self):
        table={('ttgir',str(i)):good(i) for i in range(59)}
        table[('isa','58')]=good(1);table[('isa','59')]=good(2)
        p=self.run_case(table,n=60)
        self.assertEqual(p['selected_candidate'],'0');self.assertEqual(p['selection_layer'],'ttgir')
        self.assertTrue(all(c==1 for c in self.counts.values()))

    def test_request_large_is_native_default(self):
        validate_request(request(60))

    def test_witness_conflicting_winners_promoted(self):
        table={('ttgir','0'):good(1,witness_scores={'separate_dpp':1,'fused_dpp':5}),
               ('ttgir','1'):good(5,witness_scores={'separate_dpp':5,'fused_dpp':1}),
               ('ttgir','2'):good(10,witness_scores={'separate_dpp':10,'fused_dpp':10}),
               ('isa','0'):good(2),('isa','1'):good(1)}
        p=self.run_case(table)
        self.assertEqual(p['selected_candidate'],'1');self.assertEqual(p['calls']['isa'],2)

    def test_stream_cost_reuses_existing_formula(self):
        from cost_model_mix.models.native.model import NativeModel
        model=object.__new__(NativeModel)
        context=SimpleNamespace(incoming_blocks=5,effective_waves=4)
        region=SimpleNamespace(critical_latency=9,barrier_cycles=2,
                               resource_demand={'VALU':100},active_service_demand={'VALU':3})
        value,parts=region_cost(model,region,context)
        self.assertEqual(value,23)
        self.assertEqual(parts['service'],3)  # not divided by occupancy twice

class NativeLoopApplicabilityTests(unittest.TestCase):
    def test_unknown_upper_loop_does_not_reject_complete_native_dag(self):
        from unittest.mock import patch
        from cost_model_mix.scoring import score_plan
        from cost_model_mix.models.native.extract import parse_assembly
        instructions,blocks,_=parse_assembly('v_add_f32 v0,v0,v1\ns_endpgm\n',[])
        kernel=SimpleNamespace(loops=[{'trip_count':None}],warnings=['Symbolic loop bounds retained'],
            instructions=instructions,hashes={'amdgcn':'example'})
        context=SimpleNamespace(incoming_blocks=1,effective_waves=4)
        region=SimpleNamespace(unknown={},critical_latency=4,barrier_cycles=0,resource_demand={'VALU':4},geometry=[],lookups=[],warning=[])
        model=SimpleNamespace(context=lambda *a:context,_regions=lambda *a:[region],_service_capacity=lambda *a:4)
        # asdict expects the existing context dataclass, not an invented model.
        from cost_model_mix.models.native.model import Context
        context=Context(4,4,1,4,1,[])
        with patch('cost_model_mix.scoring.extract_kernel',return_value=kernel):
            result=score_plan(model,{'kernels':[{'amdgcn':'synthetic'}]},{},'isa')
        self.assertEqual(result['score'],4)
        self.assertFalse(result['stages'][0]['native_ranking']['recurrence_proofs'])

class HundredPlusSelectionTests(unittest.TestCase):
    def test_137_distinct_candidates_without_pair_prediction_or_cap(self):
        r=request(137);validate_request(r,verify_hashes=False)
        calls=Counter()
        def score(candidate,layer):
            calls[layer,candidate['id']]+=1
            return bad() if layer=='ttgir' else good(137-int(candidate['id']))
        result=select(r,score)
        self.assertEqual(result['candidate_count'],137)
        self.assertEqual(result['selected_candidate'],'136')
        self.assertEqual(result['calls'],{'ttgir':137,'isa':137})
        self.assertEqual(result['comparison_count'],0)
        self.assertEqual(set(calls.values()),{1})
