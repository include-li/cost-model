import importlib.util
from pathlib import Path
import tempfile
import unittest

from cost_model_mix.storage import digest, write_json


def load_tool():
    path = Path(__file__).resolve().parents[2]/'tools'/'run_independent_parallel.py'
    spec = importlib.util.spec_from_file_location('independent_parallel', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


class ParallelRunnerTests(unittest.TestCase):
    def test_bad_worker_count_rejected_before_opening_or_creating_anything(self):
        module = load_tool()
        for workers in (0,3,True):
            with self.assertRaises(ValueError): module.run('missing','missing','missing',workers)

    def test_native_policy_selects_explicit_predictor_factory(self):
        from unittest.mock import patch
        module = load_tool()
        config = {'independent_score_policy': 'native-ranking'}
        with patch.object(module, 'Predictor') as factory:
            module._initialize(config)
        factory.assert_called_once()
        self.assertIs(module.PREDICTOR, factory.return_value)

    def test_group_failure_does_not_hide_other_modes(self):
        module = load_tool()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); (root/'logs').mkdir()
            request=root/'request.json'; write_json(request,{'id':'group','candidates':[]})
            class Fake:
                def predict(self, request, mode):
                    if mode=='mix': raise RuntimeError('intentional analysis failure')
                    return {'calls':{'isa':2,'ttgir':0},'selected_candidate':'b'}
            module.PREDICTOR=Fake()
            module.release_group_cache=lambda predictor: {'test_stub': True}
            group={'id':'group','request':str(request),'request_sha256':digest(request)}
            result=module._group(group,['mix','isa-only','ttgir-only'],root)
            self.assertEqual(result['exit_code'],1)
            self.assertEqual(result['modes']['mix']['exit_code'],1)
            self.assertEqual(result['modes']['isa-only']['exit_code'],0)
            self.assertTrue((root/'predictions'/'isa-only'/'group.json').is_file())
            self.assertIn('intentional analysis failure',(root/'logs'/'group.log').read_text())

    def test_changed_request_does_not_reach_predictor(self):
        module=load_tool()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); (root/'logs').mkdir()
            request=root/'request.json';write_json(request,{'id':'group'})
            expected=digest(request);write_json(request,{'id':'changed'})
            class Never:
                def predict(self,*args): raise AssertionError('must not be invoked')
            module.PREDICTOR=Never()
            module.release_group_cache=lambda predictor: {'test_stub': True}
            with self.assertRaises(ValueError):
                module._group({'id':'group','request':str(request),'request_sha256':expected},['mix'],root)


if __name__=='__main__':unittest.main()
