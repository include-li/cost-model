import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from cost_model_mix.stage_scoring import StageScoreMemo, score_stage
from cost_model_mix.scoring import Unscorable, score_plan
from cost_model_mix.budget import AnalysisTimeout
from cost_model_mix.storage import digest


class StageReuseTests(unittest.TestCase):
    def fixture(self, root):
        p=Path(root)/'kernel.ttgir';p.write_text('actual frozen compiler bytes')
        return {'ttgir':str(p)}, {str(p):digest(p)}

    def test_same_stage_reused_but_each_occurrence_still_contributes_in_order(self):
        for layer in ['ttgir','isa']:
            with self.subTest(layer=layer), tempfile.TemporaryDirectory() as tmp:
                record,closure=self.fixture(tmp);model=SimpleNamespace();memo=StageScoreMemo()
                stages=[(record,{'sizes':{'N':128}},[2,1,1])]*3
                stage=Mock(return_value=({'score':7.25},False) if layer=='ttgir' else {'score':7.25})
                with memo.activate(model,closure,'frozen-model'), patch('cost_model_mix.scoring._caller',return_value=(stages,[],[])), patch('cost_model_mix.scoring._'+('ttgir' if layer=='ttgir' else 'native')+'_stage',stage):
                    result=score_plan(model,{'kernels':[record]}, {}, layer)
                self.assertEqual(result['score'],21.75)
                self.assertEqual([r['score'] for r in result['stages']],[7.25]*3)
                self.assertEqual(stage.call_count,1)
                self.assertEqual(memo.stats['hits'],2)

    def test_full_instance_grid_closure_and_witness_are_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            record,closure=self.fixture(tmp);model=SimpleNamespace(backend_scenario='separate_dpp');memo=StageScoreMemo();compute=Mock(return_value={'score':1.})
            def run(instance=None,grid=(2,),files=None,conditions='model'):
                with memo.activate(model,closure if files is None else files,conditions):
                    return score_stage(model,record,instance or {'sizes':{'N':128}},grid,'ttgir',compute)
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
            for _ in range(2):score_stage(model,{'ttgir':'/undeclared/kernel.ttgir'}, {},(1,),'ttgir',compute)
        self.assertEqual(compute.call_count,2);self.assertEqual(sum(memo.stats.values()),0)

    def test_source_siblings_are_part_of_the_native_closure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);asm=p/'kernel.amdgcn';src=p/'kernel.source';asm.write_text('ISA');src.write_text('caller source')
            record={'amdgcn':str(asm)};closure={str(x):digest(x) for x in [asm,src]};model=SimpleNamespace();memo=StageScoreMemo();compute=Mock(return_value={'score':2})
            with memo.activate(model,closure,'model'):
                score_stage(model,record,{},None,'isa',compute)
            src.write_text('changed source');closure[str(src)]=digest(src)
            with memo.activate(model,closure,'model'):
                score_stage(model,record,{},None,'isa',compute)
            self.assertEqual(compute.call_count,2)
