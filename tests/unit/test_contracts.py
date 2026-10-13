import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from cost_model_mix.inputs import validate_request, read_guard, InputError
from cost_model_mix.bounds import Interval, BoundRegistry, decide, local_gap
from cost_model_mix.storage import digest

class ContractTests(unittest.TestCase):
    def request(self):return {'schema':'mix-request.v1','id':'test','instance':{'sizes':{'n':32}},'read_contract':{},
        'candidates':[{'id':str(i),'layout_identity':str(i),'layers':{}} for i in range(2)]}
    def test_interval_difference(self):self.assertEqual(Interval(5,7).subtract(Interval(2,4)).as_list(),[1,5])
    def test_invalid_interval(self):
        for args in [(2,1),(0,float('inf')),(float('nan'),1)]:
            with self.assertRaises(ValueError):Interval(*args)
    def test_recursive_labels_rejected(self):
        for key in ['winner','timing','gap','observed-best','samples_us']:
            r=self.request();r['instance']['nested']={key:1}
            with self.assertRaises(InputError):validate_request(r)
    def test_duplicates_rejected(self):
        r=self.request();r['candidates'][1]['layout_identity']='0'
        with self.assertRaises(InputError):validate_request(r)
    def test_candidate_count(self):
        r=self.request();r['candidates']=r['candidates'][:1]
        with self.assertRaises(InputError):validate_request(r)
    def test_unknown_manifest_fields_rejected(self):
        r=self.request();r['original_candidate']='0'
        with self.assertRaises(InputError):validate_request(r)
    def test_file_guard_covers_builtin_path_and_os_open(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'secret';p.write_text('data')
            for reader in [lambda:p.read_text(),lambda:open(p),lambda:os.open(p,os.O_RDONLY)]:
                with read_guard([]):
                    with self.assertRaises(InputError):reader()
            with read_guard([p]) as reads:self.assertEqual(p.read_text(),'data')
            self.assertEqual(reads,{str(p.resolve())})
    def test_hash_drift(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'asset.ttgir';p.write_text('data');r=self.request();r['read_contract']={'ttgir':{str(p):digest(p)}}
            validate_request(r);p.write_text('changed')
            with self.assertRaises(InputError):validate_request(r)
    def test_ttgir_cannot_read_native(self):
        r=self.request();r['read_contract']={'ttgir':{'/tmp/native.amdgcn':'anything'}}
        with self.assertRaises(InputError):validate_request(r,False)
    def test_reference_path_dependency_rejected(self):
        r=self.request();r['read_contract']={'isa':{'/home/li/dcu/cost-model-isa/cases/one.json':'anything'}}
        with self.assertRaises(InputError):validate_request(r,False)
    def test_missing_bounds_never_point_certainty(self):
        r=BoundRegistry({'independent_of_operator_timings':True},SimpleNamespace(tables={},hashes={}))
        self.assertIsNone(r.factor({'source':'unmeasured','evidence':'scenario_assumed'}))
        b={'difference_interval':[-2,-1],'missing_bound_evidence':[{'source':'unmeasured'}]}
        self.assertEqual(decide({'result':'candidate_better'},b),'insufficient_evidence')
    def test_cross_zero_is_indistinguishable(self):
        b={'difference_interval':[-1,1],'missing_bound_evidence':[]}
        self.assertEqual(decide({'result':'candidate_better'},b),'indistinguishable')
    def test_interval_direction_not_point_guess(self):
        for interval,expected in [([-3,-1],'right_better'),([1,4],'left_better')]:
            self.assertEqual(decide({'result':'candidate_better'},{'difference_interval':interval,'missing_bound_evidence':[]}),expected)
    def test_missing_runtime_not_repaired_by_bound(self):
        b={'difference_interval':[1,2],'missing_bound_evidence':[]}
        self.assertEqual(decide({'result':'insufficient_evidence'},b),'insufficient_evidence')
    def test_primitive_p5_is_not_hard_interval(self):
        cal=SimpleNamespace(tables={'t.csv':[{'median_ticks':'10','p5_ticks':'9','p95_ticks':'11'}]},hashes={'t.csv':'h'})
        r=BoundRegistry({'independent_of_operator_timings':True},cal)
        self.assertIsNone(r.factor({'source':'t.csv','evidence':'measured'}))
    def test_primitive_min_max(self):
        cal=SimpleNamespace(tables={'t.csv':[{'median_ticks':'10','min_ticks':'8','max_ticks':'12'}]},hashes={'t.csv':'h'})
        r=BoundRegistry({'independent_of_operator_timings':True},cal)
        self.assertEqual(r.factor({'source':'t.csv','evidence':'measured'}),(.8,1.2))
    def test_zero_cost_percentage_is_undefined(self):
        self.assertFalse(local_gap({'baseline_interval':[0,0],'candidate_interval':[1,2]})['defined'])
    def test_gap_is_symmetric_and_local(self):
        a=local_gap({'baseline_interval':[2,2],'candidate_interval':[4,4]});b=local_gap({'baseline_interval':[4,4],'candidate_interval':[2,2]})
        self.assertEqual(a['value'],b['value']);self.assertEqual(a['value'],1.)

class ProofProjectionTests(unittest.TestCase):
    def test_json_proof_projection_retains_origin_but_not_timing(self):
        from cost_model_mix.projections import proof_bytes
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'protocol.json';p.write_text('{"source_identity":"a", "timing":{"median_us":3}, "seed":1}')
            data,removed=proof_bytes(p);value=json.loads(data)
            self.assertNotIn('timing',value);self.assertEqual(value['source_identity'],'a')
            self.assertEqual(value['mix_proof_projection']['original_content_sha256'],digest(p));self.assertTrue(removed)
    def test_performance_in_frozen_json_asset_is_rejected(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'proof.json';p.write_text('{"winner":"candidate"}')
            r=ContractTests().request();r['read_contract']={'isa':{str(p):digest(p)}}
            with self.assertRaises(InputError):validate_request(r)
