import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from cost_model_mix.storage import write_json,digest,identity
from cost_model_mix.benchmark.selection_evaluate import evaluate,baseline_preflight


class SelectionEvaluationCLITests(unittest.TestCase):
    def fixture(self,root,missing=False):
        source=root/'measurements.json';write_json(source,{'cases':[{'versions':{
            'a':{'samples_us':[9.,10.,11.]},'b':{'samples_us':[19.,20.,21.]}}}]})
        req={'schema':'mix-request.v1','id':'g','instance':{},'candidates':[
            {'id':'a','layout_identity':'aaa','layers':{}},{'id':'b','layout_identity':'bbb','layers':{}}],'read_contract':{}}
        rp=root/'request.json';write_json(rp,req)
        comp={'source_id':'ab','variant_ids':{'baseline':'va','candidate':'vb'},'timing_source_hashes':{str(source):digest(source)},
              'validation':{'source':str(source),'collection':'cases','index':0,'baseline':'a','candidate':'b','sample_container':'versions'}}
        group={'id':'g','operator':'op','scope_key':'r/op','status':'ready','request':str(rp),'request_sha256':digest(rp),
               'candidate_ids':{'va':'a','vb':'b'},'comparisons':[comp]}
        pool=root/'pool.json';write_json(pool,{'roots':[{'scope_key':'r/op','status':'available'}],'groups':[group]})
        predictions=root/'predictions';(predictions/'mix').mkdir(parents=True)
        calibration={'isa':{'fixture.csv':'fixture-hash'}}
        if not missing:write_json(predictions/'mix'/'g.json',{'schema':'mix-selection.v1',
            'selection_strategy':'independent-score','request_hash':identity(req),'mode':'mix',
            'selected_candidate':'a','best_candidate_set':['a'],'unjudged_layouts':{},'calls':{'ttgir':2,'isa':0},
            'calibration_hashes':calibration})
        baselines={}
        for name,mode in (('pairwise-mix','mix'),('pairwise-isa-only','isa-only')):
            old=root/name;old.mkdir();write_json(old/'g.json',{'schema':'mix-prediction.v1',
                'request_hash':identity(req),'mode':mode,'best_candidate_set':['b'],'calibration_hashes':calibration})
            baselines[name]=str(old)
        config={'relative_tolerance':.03,'macro_selection_success_target':.9,'bootstrap_repetitions':20,
                'pairwise_baselines':baselines}
        return pool,predictions,config

    def test_cli_explicit_strategy_and_selection_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,evaluation=self.fixture(root)
            cp=root/'config.json';write_json(cp,{'prediction':{'selection_strategy':'pairwise'},'evaluation':evaluation})
            log=root/'cli.log'
            with log.open('w') as f:
                result=subprocess.run([sys.executable,'-m','cost_model_mix','evaluate','--selection-strategy','independent-score',
                    '--config',str(cp),'--pool',str(pool),'--predictions',str(predictions),'--output',str(root/'evaluated')],stdout=f,stderr=subprocess.STDOUT)
            self.assertEqual(result.returncode,0,log.read_text()[-4000:])
            metrics=json.loads((root/'evaluated'/'metrics.json').read_text())
            self.assertEqual(metrics['models']['mix']['macro_success_rate'],1.)
            self.assertTrue(metrics['quality_targets_met'])
            self.assertTrue(metrics['required_baselines_complete'])

    def test_missing_prediction_has_zero_judgment_rate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,config=self.fixture(root,missing=True)
            metrics=evaluate(pool,predictions,root/'evaluation',config)
            self.assertEqual(metrics['models']['mix']['macro_success_rate'],0.)
            self.assertEqual(metrics['models']['mix']['candidate_judged_rate'],0.)
            self.assertFalse(metrics['quality_targets_met'])

    def test_one_baseline_cannot_certify_both_required_roles(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,config=self.fixture(root)
            config['pairwise_baselines'].pop('pairwise-isa-only')
            metrics=evaluate(pool,predictions,root/'evaluation',config)
            self.assertTrue(metrics['absolute_target_met']);self.assertFalse(metrics['quality_targets_met'])
            self.assertEqual(metrics['missing_baseline_roles'],['isa-only'])
            with self.assertRaises(ValueError):baseline_preflight(json.loads(pool.read_text()),config)

    def test_preflight_rejects_wrong_pool_before_inference(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,config=self.fixture(root)
            path=root/'pairwise-mix'/'g.json';p=json.loads(path.read_text());p['request_hash']='different';write_json(path,p)
            with self.assertRaises(ValueError):baseline_preflight(json.loads(pool.read_text()),config)

    def test_same_calibration_is_required(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,config=self.fixture(root)
            path=root/'pairwise-mix'/'g.json';p=json.loads(path.read_text());p['calibration_hashes']={'isa':{'fixture.csv':'changed'}};write_json(path,p)
            with self.assertRaises(ValueError):evaluate(pool,predictions,root/'evaluation',config)

    def test_frozen_timing_drift_is_not_deleted_as_missing_truth(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pool,predictions,config=self.fixture(root)
            (root/'measurements.json').write_text('{}')
            with self.assertRaises(RuntimeError):evaluate(pool,predictions,root/'evaluation',config)
