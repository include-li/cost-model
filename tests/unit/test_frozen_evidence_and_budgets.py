import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cost_model_mix.evidence_cache import FrozenISAEvidenceCache,evidence_key
from cost_model_mix.storage import digest,identity,write_json
from test_isa_verdict_contract import Harness,request,StubModel


class FrozenEvidenceAndBudgetsTests(unittest.TestCase):
    def fixture(self,root):
        key='key';evidence={'result':'candidate_better','id':'case','delta_cost':-2.}
        path=root/'entry.json'
        write_json(path,{'key':key,'execution_status':'completed','evidence':evidence,'evidence_sha256':identity(evidence)})
        manifest=root/'manifest.json'
        write_json(manifest,{'schema':'mix-isa-evidence-cache.v1','isa_source_hash':'source','entries':{key:{'file':path.name,'sha256':digest(path)}}})
        return manifest,path,evidence

    def test_exact_completed_evidence_is_restored(self):
        with tempfile.TemporaryDirectory() as d:
            m,p,e=self.fixture(Path(d));c=FrozenISAEvidenceCache(m,digest(m),'source')
            self.assertEqual(c.get('key'),e)
            self.assertIsNone(c.get('another-input'))

    def test_payload_corruption_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            m,p,e=self.fixture(Path(d));c=FrozenISAEvidenceCache(m,digest(m),'source');p.write_text('{}')
            with self.assertRaises(ValueError):c.get('key')

    def test_different_isa_code_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            m,p,e=self.fixture(Path(d))
            with self.assertRaises(ValueError):FrozenISAEvidenceCache(m,digest(m),'changed-source')

    def test_key_binds_input_code_and_calibration(self):
        key=evidence_key({'id':'a','instance':{'n':1}},'source',{'price':'hash'})
        for case,source,cal in [({'id':'a','instance':{'n':2}},'source',{'price':'hash'}),
                                ({'id':'a','instance':{'n':1}},'changed',{'price':'hash'}),
                                ({'id':'a','instance':{'n':1}},'source',{'price':'changed'})]:
            self.assertNotEqual(key,evidence_key(case,source,cal))

    def test_ttgir_budget_does_not_cap_isa_fallback(self):
        from cost_model_mix.budget import analysis_budget
        p=Harness(config={'analysis_timeouts_by_layer':{'ttgir':.1,'isa':None}})
        p.models['ttgir'].result='insufficient_evidence'
        with patch('cost_model_mix.api.analysis_budget',wraps=analysis_budget) as budget:
            result=p.predict(request(),'mix')
        self.assertEqual([call.args[0] for call in budget.call_args_list],[.1,None])
        self.assertEqual(result['pairwise_relations'][0]['relation'],'right_better')

    def test_timed_out_ttgir_is_not_reexecuted_across_modes(self):
        p=Harness(config={'analysis_timeouts_by_layer':{'ttgir':.1,'isa':None}})
        old=StubModel(result=TimeoutError('explicit TT budget'));p.models['ttgir']=old
        ref=p.predict(request(),'reference-ttgir');mixed=p.predict(request(),'mix')
        self.assertEqual(old.calls,1)
        self.assertEqual(ref['pairwise_relations'][0]['traces'][0]['execution_status'],'timed_out')
        self.assertEqual(mixed['pairwise_relations'][0]['relation'],'right_better')
        self.assertEqual(mixed['pairwise_relations'][0]['traces'][-1]['execution_status'],'completed')

    def test_rejected_cache_recomputes_original_isa(self):
        class CorruptCache:
            def path_for(self,key):return None
            def get(self,key):raise ValueError('corrupted evidence')
        p=Harness();p.frozen_isa_cache=CorruptCache();p.isa_source_hash='source'
        r=p.predict(request(),'isa-only')
        self.assertEqual(r['pairwise_relations'][0]['relation'],'right_better')
        self.assertEqual(p.models['isa'].calls,1)
        self.assertEqual(p.cache_diagnostics[0]['fallback'],'live-original-isa')

    def test_execution_budget_cannot_be_swallowed_by_model_exception_handler(self):
        import time
        from cost_model_mix.budget import AnalysisTimeout,analysis_budget
        with self.assertRaises(AnalysisTimeout):
            with analysis_budget(.005):
                try:time.sleep(.03)
                except Exception:pass

    def test_rejected_cache_path_recomputes_original_isa(self):
        class CorruptCache:
            def path_for(self,key):raise ValueError('escaping cache path')
        p=Harness();p.frozen_isa_cache=CorruptCache();p.isa_source_hash='source'
        self.assertEqual(p.predict(request(),'isa-only')['pairwise_relations'][0]['relation'],'right_better')
        self.assertEqual(p.models['isa'].calls,1)
