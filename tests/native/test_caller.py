"""Caller provenance is checked on one candidate, without a fake comparison."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from cost_model_mix.models.native.model import NativeModel
from cost_model_mix.models.ttgir.ttgir_model import TTGIRModel
from cost_model_mix.storage import digest, write_json


class SingleCallerTests(unittest.TestCase):
    def fixture(self, root):
        source = root/'program.py'; source.write_text('# automatic source')
        producer = root/'producer.py'; producer.write_text('# automatic producer')
        omitted = root/'common.ttgir'; omitted.write_text('module {}')
        caller = root/'caller.json'
        ir = {'dialect':'symbolic_python_caller.v1','handwritten_callgraph':False,
              'gpu_body_execution':False,'tensor_values_available':False,
              'source':str(source),'source_sha256':digest(source),
              'producer':str(producer),'producer_sha256':digest(producer),
              'operations':[{'op':'gpu.launch','kernel_symbol':'work','grid':[1]}], 'launches':[0],
              'automatic_scope_projection':{'serial_default_stream_required':True,
                  'omitted_ttgir_stages':[{'ttgir':str(omitted),'ttgir_sha256':digest(omitted),'launch':{'grid':[1]}}]}}
        write_json(caller, ir)
        return {'upper_ir':str(caller),'kernels':[{}]}, ir, omitted

    def test_ttgir_omitted_stage_uses_own_hash_no_opponent(self):
        with tempfile.TemporaryDirectory() as directory:
            spec, ir, omitted = self.fixture(Path(directory))
            model = object.__new__(TTGIRModel)
            model.program = lambda record: SimpleNamespace(symbol='work_123')
            self.assertIsNone(model.check_caller(spec, {}))
            omitted.write_text('changed')
            self.assertIn('changed', model.check_caller(spec, {}))

    def test_caller_launch_coverage_is_still_enforced_on_each_layer(self):
        with tempfile.TemporaryDirectory() as directory:
            spec, ir, _ = self.fixture(Path(directory))
            ir['launches'] = []
            write_json(spec['upper_ir'], ir)
            for cls in (NativeModel, TTGIRModel):
                model = object.__new__(cls)
                self.assertIn('coverage', model.check_caller(spec, {}).lower())

    def test_native_symbol_linkage_still_requires_own_compiler_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            spec, ir, _ = self.fixture(Path(directory))
            model = object.__new__(NativeModel)
            # Native omitted-stage proofs have a separate compiler contract;
            # this fixture checks ordinary caller/source identity only.
            ir.pop('automatic_scope_projection')
            write_json(spec['upper_ir'], ir)
            with patch('cost_model_mix.models.native.model.extract_kernel',
                       return_value=SimpleNamespace(metadata={'name':'work_123'})):
                self.assertIsNone(model.check_caller(spec, {}))
            with patch('cost_model_mix.models.native.model.extract_kernel',
                       return_value=SimpleNamespace(metadata={'name':'unrelated'})):
                self.assertIn('identity', model.check_caller(spec, {}))

    def test_source_tamper_is_a_caller_refusal_not_cross_candidate_data(self):
        with tempfile.TemporaryDirectory() as directory:
            spec, ir, _ = self.fixture(Path(directory))
            Path(ir['source']).write_text('changed')
            for cls in (NativeModel, TTGIRModel):
                self.assertIn('source', object.__new__(cls).check_caller(spec, {}).lower())


if __name__ == '__main__':
    unittest.main()
