"""The saved native version is the only executable predictor, not a toggle."""
import ast
import importlib.util
import inspect
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from cost_model_mix.api import Predictor, predict
from cost_model_mix.configuration import validate_prediction_config, validate_modes
from cost_model_mix.inputs import InputError, validate_request
from cost_model_mix.models.native.model import NativeModel
from cost_model_mix.models.ttgir.ttgir_model import TTGIRModel
from cost_model_mix.ranking_api import RankingPredictor
from cost_model_mix.storage import write_json

ROOT = Path(__file__).resolve().parents[2]


class NativeOnlyContractTests(unittest.TestCase):
    def test_one_predictor_no_runtime_strategy_parameter(self):
        self.assertIs(RankingPredictor, Predictor)
        self.assertEqual(tuple(inspect.signature(Predictor.predict).parameters), ('self','request','mode','diagnostics','output_mode','jobs'))
        self.assertEqual(tuple(inspect.signature(predict).parameters), ('request','config','mode','diagnostics','output_mode','jobs'))
        self.assertEqual(inspect.signature(Predictor.predict).parameters['diagnostics'].kind, inspect.Parameter.KEYWORD_ONLY)
        for cls in (Predictor, NativeModel, TTGIRModel):
            for name in ('compare','compare_kernels','compare_witness','check_upper','stream_delta','changed_stage'):
                self.assertFalse(hasattr(cls, name), (cls, name))

    def test_retired_packages_and_modules_are_absent(self):
        for module in ('models.isa','models.isa_reference','bounds','evidence_cache','primitive_ranges',
                       'ranking','ranking_scoring','benchmark.evaluate'):
            self.assertIsNone(importlib.util.find_spec('cost_model_mix.'+module), module)

    def test_defaults_are_native_only(self):
        self.assertEqual(validate_prediction_config({}), {})
        self.assertEqual(validate_modes('mix,isa-only,ttgir-only'), ['mix','isa-only','ttgir-only'])

    def test_old_configs_fail_before_calibration_or_model_initialization(self):
        for setting in ({'selection_strategy':'pairwise'}, {'independent_score_policy':'strict-complete'},
                        {'mode':'reference-isa'}, {'mode':'reference-ttgir'}, {'candidate_limit':[2,5]},
                        {'ttgir_verdict_policy':'native'}, {'bound_contracts':'old.json'}, {'isa_evidence_cache':{}}):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                Predictor(setting)

    def test_native_request_sizes_include_singleton_two_and_sixty(self):
        for count in (1,2,60):
            request = {'schema':'mix-request.v1','id':'test','instance':{},'read_contract':{},
                       'candidates':[{'id':str(i),'layout_identity':str(i),'layers':{}} for i in range(count)]}
            self.assertIs(validate_request(request), request)
        request['candidates'] = []
        with self.assertRaises(InputError):
            validate_request(request)

    def test_cli_rejects_deleted_flags_and_reference_modes(self):
        for options in (['--selection-strategy','pairwise'], ['--selection-strategy','independent-score'],
                        ['--mode','reference-isa'], ['--mode','reference-ttgir']):
            args = [sys.executable,'-m','cost_model_mix','predict','--config','missing',
                    '--request','missing','--output','missing'] + options
            result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 2, result.stderr.decode()[-2000:])
        result = subprocess.run([sys.executable,'-m','cost_model_mix.ranking_api','--config','missing',
            '--request','missing','--output','missing','--policy','strict-complete'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(result.returncode, 2)

    def test_all_commands_reject_legacy_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory)/'old.json'
            write_json(config, {'prediction':{'selection_strategy':'pairwise'}})
            result = subprocess.run([sys.executable,'-m','cost_model_mix','evaluate','--config',str(config),
                '--output',str(Path(directory)/'new'),'--pool','missing','--predictions','missing'],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Only native', result.stderr.decode())
            self.assertFalse((Path(directory)/'new').exists())

    def test_active_tools_do_not_restore_retired_models(self):
        for name in ('run_large_pool_comparison.py','freeze_isa_reference.py','migrate_references.py',
                     'prepare_isa_evidence_cache.py','replay_bound_policy.py','audit_isa_equivalence.py'):
            self.assertFalse((ROOT/'tools'/name).exists(), name)
        for path in (ROOT/'src').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn('isa_reference', node.module or '', path)
                    self.assertNotIn('ranking_scoring', node.module or '', path)


if __name__ == '__main__':
    unittest.main()
