import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from cost_model_ttgir.stage_scoring import StageScoreMemo, score_stage
from cost_model_ttgir.scoring import Unscorable, score_plan
from cost_model_ttgir.budget import AnalysisTimeout
from cost_model_ttgir.storage import digest


class StageReuseTests(unittest.TestCase):
    def test_adjacent_cache_opportunities_use_stage_order_and_bound_storage(self):
        from cost_model_ttgir.core.plan import adjacent_access_opportunities

        caller = {'operations': [{'callsite': site} for site in ('init', 'consume', 'overwrite')],
                  'schedule': ['init', 'consume', 'fixed_effect', 'overwrite']}
        rows = [
            {'abi_access_spans': (('buffer', 'store', 64, 256),)},
            {'abi_access_spans': (('buffer', 'load', 192, 448), ('later', 'store', 0, 128))},
            {'abi_access_spans': (('later', 'load', 0, 64),)},
        ]
        self.assertEqual(adjacent_access_opportunities(caller, rows), [
            {'producer_stage': 0, 'consumer_stage': 1, 'storage': 'buffer', 'overlapping_span_bytes': 64},
        ])


    def fixture(self, root):
        p=Path(root)/'kernel.ttgir';p.write_text('actual frozen compiler bytes')
        return {'ttgir':str(p)}, {str(p):digest(p)}

    def test_same_stage_reused_but_each_occurrence_still_contributes_in_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            record, closure = self.fixture(tmp)
            model, memo = SimpleNamespace(), StageScoreMemo()
            stages = [(record, {'sizes': {'N': 128}}, [2, 1, 1])] * 3
            stage = Mock(return_value=({'score': 7.25}, False))
            with memo.activate(model, closure, 'frozen-model'), \
                    patch('cost_model_ttgir.scoring._caller', return_value=(stages, [], [])), \
                    patch('cost_model_ttgir.scoring._ttgir_stage', stage):
                result = score_plan(model, {'kernels': [record]}, {})
            self.assertEqual(result['score'], 21.75)
            self.assertEqual([row['score'] for row in result['stages']], [7.25] * 3)
            self.assertEqual(stage.call_count, 1)
            self.assertEqual(memo.stats['hits'], 2)

    def test_full_instance_grid_closure_and_witness_are_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            record,closure=self.fixture(tmp);model=SimpleNamespace(backend_scenario='separate_dpp');memo=StageScoreMemo();compute=Mock(return_value={'score':1.})
            def run(instance=None,grid=(2,),files=None,conditions='model'):
                with memo.activate(model,closure if files is None else files,conditions):
                    return score_stage(model,record,instance or {'sizes':{'N':128}},grid,compute)
            run();run();self.assertEqual(compute.call_count,1)
            run({'sizes':{'N':129}});run(grid=(3,));run(files={p:'different-content' for p in closure});run(conditions='different-calibration')
            model.backend_scenario='fused_dpp';run()
            self.assertEqual(compute.call_count,6)
            self.assertIsNone(model._stage_score_context)

    def test_no_shared_mutable_evidence_and_fresh_unscorable_details(self):
        memo=StageScoreMemo();original={'score':3.,'regions':[{'value':1}]}
        first=memo.resolve('ok',lambda:copy.deepcopy(original));first['regions'][0]['value']=99
        self.assertEqual(memo.resolve('ok',lambda:self.fail('recomputed')),original)
        def reject():raise Unscorable('missing','unpriced_or_unbound_work',{'unknown_work':{'x':1}})
        for i in range(2):
            with self.assertRaises(Unscorable) as caught:memo.resolve('gap',reject)
            self.assertNotIn('failed_stage_index',caught.exception.details)
            caught.exception.details['failed_stage_index']=i
        self.assertEqual(memo.stats['unscorable_hits'],1)

    def test_timeouts_and_execution_errors_never_cached(self):
        for error in [AnalysisTimeout('budget'),RuntimeError('worker failure')]:
            memo=StageScoreMemo();compute=Mock(side_effect=error)
            for _ in range(2):
                with self.assertRaises(type(error)):memo.resolve('bad',compute)
            self.assertEqual(compute.call_count,2);self.assertEqual(len(memo.entries),0)

    def test_bounded_lru_and_oversize_entry(self):
        memo=StageScoreMemo(capacity=2,max_entry_bytes=100)
        for i in range(3):memo.resolve(str(i),lambda i=i:{'score':i})
        self.assertNotIn('0',memo.entries);self.assertEqual(memo.stats['evictions'],1)
        memo.resolve('large',lambda:{'evidence':'x'*1000});self.assertNotIn('large',memo.entries)
        memo.clear();self.assertFalse(memo.entries);self.assertEqual(sum(memo.stats.values()),0)

    def test_unbound_or_undeclared_inputs_do_not_use_a_stage_cache(self):
        model=SimpleNamespace();memo=StageScoreMemo();compute=Mock(return_value={'score':1})
        with memo.activate(model,{},'model'):
            for _ in range(2):score_stage(model,{'ttgir':'/undeclared/kernel.ttgir'}, {},(1,),compute)
        self.assertEqual(compute.call_count,2);self.assertEqual(sum(memo.stats.values()),0)
