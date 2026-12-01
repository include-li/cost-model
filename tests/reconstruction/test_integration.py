"""Real parsing/pricing through the public API; no GPU or timing labels."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from cost_model_ttgir.api import Predictor
from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.core.hardware import Bandwidth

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
            with (patch('cost_model_ttgir.models.ttgir.ttgir_model.IRDependencyScheduler.schedule', side_effect=AssertionError('legacy source scheduler')),
                 patch('cost_model_ttgir.models.stream_cost.cost', side_effect=AssertionError('legacy cost'))):
                result = self.predictor.predict(request)
            self.assertTrue(all(row['status'] == 'scored' for row in result['candidate_scores'].values()))

    def test_fast_and_evidence_have_identical_independent_scores(self):
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            full = self.predictor.predict(request)
            fast = self.predictor.predict(request, output_mode='fast')
            self.assertEqual(full['selected_candidate'], fast['selected_candidate'])
            for cid, row in full['candidate_scores'].items():
                self.assertEqual(row['score'], fast['candidate_scores'][cid]['score'])
            singleton = copy.deepcopy(request)
            singleton['candidates'] = request['candidates'][:1]
            self.predictor.candidate_score_cache.clear()
            alone = self.predictor.predict(singleton)
            cid = singleton['candidates'][0]['id']
            self.assertEqual(alone['candidate_scores'][cid]['score'], full['candidate_scores'][cid]['score'])

    def test_same_path_new_contents_rebuild_program_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            request = materialize(directory)
            record = request['candidates'][0]['ttgir']['kernels'][0]
            model = self.predictor.model
            before = model.program(record)
            path = Path(record['ttgir'])
            path.write_text(path.read_text() + '\n// changed artifact content\n')
            after = model.program(record)
            self.assertIsNot(before, after)
            self.assertNotEqual(before.hashes, after.hashes)

    def test_parallel_workers_preserve_serial_scores(self):
        with tempfile.TemporaryDirectory() as directory, Predictor() as predictor:
            request = materialize(directory)
            before = predictor.predict(request, output_mode='fast')
            after = predictor.predict(request, output_mode='fast', jobs=2)
            self.assertEqual(after['ranking'], before['ranking'])
            for cid, expected in before['candidate_scores'].items():
                actual = after['candidate_scores'][cid]
                self.assertEqual((actual['status'], actual['score']), (expected['status'], expected['score']))
