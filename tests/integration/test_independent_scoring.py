"""Actual native scoring for 60 distinct synthetic artifacts, not GPU evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json, digest

ROOT=Path(__file__).resolve().parents[2]


class IndependentScoringIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor=Predictor(read_json(ROOT/'configs/independent-score-v1.json')['prediction'])

    def test_sixty_real_native_analyses_and_pool_invariance(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            candidates=[];contract={}
            for i in range(60):
                folder=root/str(i);folder.mkdir()
                asm=folder/'kernel.amdgcn'
                asm.write_text('v_add_f32 v0, v0, v1\n'*(i+1)+'s_endpgm\n')
                tt=folder/'kernel.ttgir';tt.write_text('module attributes {"ttg.num-warps" = 4 : i32} {}')
                md=folder/'metadata.json';md.write_text(json.dumps({'name':'synthetic','num_warps':4,'shared':0,'n_regs':8}))
                spec={'kernels':[{'amdgcn':str(asm),'ttgir':str(tt),'metadata':str(md)}]}
                candidates.append({'id':str(i),'layout_identity':digest(asm),'layers':{'isa':spec}})
                for path in (asm,tt,md):contract[str(path)]=digest(path)
            req={'schema':'mix-request.v1','id':'synthetic-60','instance':{'sizes':{'N':64}},
                 'candidates':candidates,'read_contract':{'isa':contract}}
            p=self.predictor
            with patch.object(p.models['isa'],'compare',side_effect=AssertionError('No pairwise compare allowed')):
                result=p.predict(req,'isa-only','independent-score')
                self.assertEqual(result['calls'],{'ttgir':0,'isa':60})
                self.assertEqual(len(result['candidate_scores']['isa']),60)
                self.assertTrue(all(v['status']=='scored' for v in result['candidate_scores']['isa'].values()),str(result['unjudged_layouts']))
                alone=copy.deepcopy(req);alone['candidates']=[candidates[17]];alone['id']='singleton'
                again=p.predict(alone,'isa-only','independent-score')
                before=result['candidate_scores']['isa']['17']
                after=again['candidate_scores']['isa']['17']
                self.assertEqual(before['score'],after['score']);self.assertTrue(after['cache_hit'])
                # Mutation must be rejected even after a successful cached score.
                Path(candidates[17]['layers']['isa']['kernels'][0]['amdgcn']).write_text('s_endpgm\n')
                changed=p.predict(alone,'isa-only','independent-score')
                self.assertIsNone(changed['selected_candidate'])
                self.assertIn('changed',changed['unjudged_layouts']['17']['reason'])

    def test_actual_frozen_ttgir_score_no_backend_reads(self):
        pool=read_json(ROOT/'data/prepared/pools/hard81-restored-v2/manifest.json')
        group=next(g for g in pool['groups'] if g['status']=='ready' and g['operator']=='moe_sum')
        req=read_json(group['request']);p=self.predictor
        with patch.object(p.models['ttgir'],'compare',side_effect=AssertionError('No pairwise compare allowed')):
            result=p.predict(req,'ttgir-only','independent-score')
        self.assertIsNotNone(result['selected_candidate'])
        for row in result['candidate_scores']['ttgir'].values():
            self.assertEqual(row['status'],'scored',row.get('reason'))
            self.assertFalse(any(Path(path).suffix in ('.llir','.amdgcn','.hsaco') or Path(path).name=='metadata.json' for path in row['opened_files']))
