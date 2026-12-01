import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from cost_model_ttgir.inputs import validate_request, read_guard, InputError
from cost_model_ttgir.storage import digest

class ContractTests(unittest.TestCase):
    def request(self):return {'schema':'ttgir-request.v1','id':'test','instance':{'sizes':{'n':32}},'read_contract':{},
        'candidates':[{'id':str(i),'layout_identity':str(i),'ttgir':{}} for i in range(2)]}
    def test_recursive_labels_rejected(self):
        for key in ['winner','timing','gap','observed-best','samples_us']:
            r=self.request();r['instance']['nested']={key:1}
            with self.assertRaises(InputError):validate_request(r)
    def test_duplicates_rejected(self):
        r=self.request();r['candidates'][1]['layout_identity']='0'
        with self.assertRaises(InputError):validate_request(r)
    def test_candidate_count(self):
        r=self.request();r['candidates']=r['candidates'][:1]
        validate_request(r)
        r['candidates'] = []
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
            p=Path(d)/'asset.ttgir';p.write_text('data');r=self.request();r['read_contract']={str(p):digest(p)}
            validate_request(r);p.write_text('changed')
            with self.assertRaises(InputError):validate_request(r)
    def test_ttgir_cannot_read_native(self):
        r=self.request();r['read_contract']={'/tmp/native.amdgcn':'anything'}
        with self.assertRaises(InputError):validate_request(r,False)
    def test_old_schema_and_layer_contracts_rejected(self):
        request = self.request()
        for unexpected in (dict(request, schema='mix-request.v1'),
                           dict(request, read_contract={'isa': {}}),
                           dict(request, baseline_id='0')):
            with self.assertRaises(InputError):
                validate_request(unexpected, verify_hashes=False)

    def test_candidate_backend_rejected_even_before_reading(self):
        r = self.request()
        r['candidates'][0]['ttgir'] = {'kernels': [{'amdgcn': '/tmp/example'}]}
        with self.assertRaises(InputError):
            validate_request(r, verify_hashes=False)

class ProofProjectionTests(unittest.TestCase):
    def test_json_proof_projection_retains_origin_but_not_timing(self):
        from cost_model_ttgir.projections import proof_bytes
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'protocol.json';p.write_text('{"source_identity":"a", "timing":{"median_us":3}, "seed":1}')
            data,removed=proof_bytes(p);value=json.loads(data)
            self.assertNotIn('timing',value);self.assertEqual(value['source_identity'],'a')
            self.assertEqual(value['ttgir_proof_projection']['original_content_sha256'],digest(p));self.assertTrue(removed)
    def test_performance_in_frozen_json_asset_is_rejected(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'proof.json';p.write_text('{"winner":"candidate"}')
            r=ContractTests().request();r['read_contract']={str(p):digest(p)}
            with self.assertRaises(InputError):validate_request(r)
