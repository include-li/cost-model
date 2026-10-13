"""Main-root identity and read-boundary regressions, not timing-fitted rules."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cost_model_mix.benchmark.pool import _root
from cost_model_mix.inputs import validate_request
from cost_model_mix.storage import digest, write_json


class ScopeAndExecutionTests(unittest.TestCase):
    def test_exact_measurement_root_can_identify_local_reexport(self):
        roots=[{'root':'/hard81/group1/op','scope_key':'group1/op'}]
        case={'baseline':{'kernels':[{'ttgir':'/reexport/a.ttgir'}]},
              'candidate':{'kernels':[{'ttgir':'/reexport/b.ttgir'}]}}
        with patch('cost_model_mix.benchmark.pool._source_hashes',return_value={'/hard81/group1/op/results/a.json':'digest'}):
            self.assertEqual(_root({'validation':{}},case,roots),'group1/op')

    def test_fuzzy_operator_names_do_not_assign_a_root(self):
        roots=[{'root':'/hard81/group1/op','scope_key':'group1/op'}]
        case={'baseline':{'kernels':[]},'candidate':{'kernels':[]}}
        with patch('cost_model_mix.benchmark.pool._source_hashes',return_value={}):
            self.assertIsNone(_root({'operator':'op','validation':{}},case,roots))

    def test_ambiguous_source_roots_are_not_silently_joined(self):
        roots=[{'root':'/hard81/group1/op','scope_key':'a'}, {'root':'/hard81/group2/op','scope_key':'b'}]
        case={'baseline':{'kernels':[{'ttgir':'/hard81/group1/op/a.ttgir'}]},'candidate':{'kernels':[]}}
        with patch('cost_model_mix.benchmark.pool._source_hashes',return_value={'/hard81/group2/op/results/a.json':'digest'}):
            with self.assertRaises(ValueError):_root({'validation':{}},case,roots)

    def test_ttgir_validation_does_not_open_isa_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend=Path(tmp)/'kernel.amdgcn';backend.write_text('s_endpgm')
            frontend=Path(tmp)/'kernel.ttgir';frontend.write_text('module {}')
            request={'schema':'mix-request.v1','id':'r','instance':{'sizes':{}},
                     'candidates':[{'id':str(i),'layout_identity':str(i),'layers':{}} for i in range(2)],
                     'read_contract':{'isa':{str(backend):digest(backend)},'ttgir':{str(frontend):digest(frontend)}}}
            from cost_model_mix.inputs import read_guard
            with read_guard([frontend]):
                validate_request(request,layers={'ttgir'})

    def test_returned_model_unresolved_is_not_an_execution_timeout(self):
        from test_isa_verdict_contract import Harness, request
        result=Harness('insufficient_evidence').predict(request(),'isa-only')
        self.assertEqual(result['pairwise_relations'][0]['traces'][0]['execution_status'],'completed')
