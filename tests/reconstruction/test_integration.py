"""Real parsing/pricing through the public API; no GPU or timing labels."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config
from cost_model_mix.core.hardware import Bandwidth

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tests/integration'))
from frozen_fixture import materialize


class PublicModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.predictor = Predictor(prediction_config())

    def test_new_core_does_not_call_legacy_schedulers_or_score(self):
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            with (patch('cost_model_mix.models.ttgir.ttgir_model.IRDependencyScheduler.schedule', side_effect=AssertionError('legacy source scheduler')),
                 patch('cost_model_mix.models.native.model.NativeModel._regions', side_effect=AssertionError('legacy machine scheduler')),
                 patch('cost_model_mix.models.stream_cost.cost', side_effect=AssertionError('legacy cost'))):
                result = self.predictor.predict(request, 'ttgir-only')
            self.assertTrue(all(row['status'] == 'scored' for row in result['candidate_scores']['ttgir'].values()))

    def test_fast_and_evidence_have_identical_independent_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            full = self.predictor.predict(request, 'ttgir-only')
            fast = self.predictor.predict(request, 'ttgir-only', output_mode='fast')
            self.assertEqual(full['selected_candidate'], fast['selected_candidate'])
            for cid, row in full['candidate_scores']['ttgir'].items():
                self.assertEqual(row['score'], fast['candidate_scores']['ttgir'][cid]['score'])
            singleton = copy.deepcopy(request)
            singleton['candidates'] = request['candidates'][:1]
            self.predictor.candidate_score_cache.clear()
            alone = self.predictor.predict(singleton, 'ttgir-only')
            cid = singleton['candidates'][0]['id']
            self.assertEqual(alone['candidate_scores']['ttgir'][cid]['score'], full['candidate_scores']['ttgir'][cid]['score'])

    def test_same_path_new_contents_rebuild_program_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            record = request['candidates'][0]['layers']['ttgir']['kernels'][0]
            model = self.predictor.models['ttgir']
            before = model.program(record)
            path = Path(record['ttgir'])
            path.write_text(path.read_text() + '\n// changed artifact content\n')
            after = model.program(record)
            self.assertIsNot(before, after)
            self.assertNotEqual(before.hashes, after.hashes)

    def test_parallel_workers_preserve_serial_scores(self):
        import importlib.util
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor
        path = ROOT / 'tools/reconstruction/run55.py'
        spec = importlib.util.spec_from_file_location('_reconstruction_run55', path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            predictor = Predictor(prediction_config())
            expected = predictor.predict(request, 'ttgir-only', output_mode='fast')['candidate_scores']['ttgir']
            predictor.candidate_score_cache.clear()
            with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context('fork'),
                                     initializer=module.initialize, initargs=(predictor, request)) as pool:
                tasks = [(candidate['id'], pool.submit(module.score, candidate, 'ttgir'))
                         for candidate in request['candidates']]
                for cid, future in tasks:
                    actual = future.result(timeout=30)
                    self.assertEqual(actual['status'], 'scored', actual.get('reason'))
                    self.assertEqual(actual['score'], expected[cid]['score'])
