import tempfile
import unittest
from pathlib import Path

from cost_model_mix._resources import prediction_config
from cost_model_mix.api import Predictor
from cost_model_mix.storage import digest


HEADER = 'module {\n  tt.func public @main(%x: f32, %p: !tt.ptr<f32>) {'
STORE = 'tt.store %p, %x : !tt.ptr<f32>'
END = '\n    tt.return\n  }\n}\n'


def request_for(record, *paths):
    return {'schema': 'mix-request.v1', 'id': 'probe', 'instance': {'sizes': {'total_items': 1}},
            'candidates': [{'id': 'one', 'layout_identity': 'one',
                            'layers': {'ttgir': {'kernels': [record]}}}],
            'read_contract': {'ttgir': {str(path): digest(path) for path in paths}}}


def score(predictor, request):
    return predictor.predict(request, 'ttgir-only', output_mode='evidence')['candidate_scores']['ttgir']['one']


class ArtifactSemantics(unittest.TestCase):
    def test_store_is_charged_or_reported_as_unsupported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'main.ttgir'
            predictor = Predictor(prediction_config())

            def predict(body):
                path.write_text(HEADER + body + END)
                return score(predictor, request_for({'ttgir': str(path)}, path))

            flat = predict('\n    ' + STORE)
            inline = predict(' ' + STORE)
            self.assertEqual(flat['status'], 'scored', flat.get('reason'))
            self.assertGreater(flat['score'], 0)
            self.assertEqual(inline['score'], flat['score'])
            for key in ('inferred_dynamic_instructions_per_CTA', 'cache_service_bytes'):
                self.assertEqual(inline['stages'][0][key], flat['stages'][0][key])
            for body, reason in [('\n    scf.execute_region {\n      ' + STORE + '\n    }', 'unsupported_ttgir_syntax'),
                                 ('\n    ' + STORE.replace('%x', '%absent'), 'unsupported_ttgir_syntax'),
                                 ('\n    ' + STORE + ' ' + STORE, 'unsupported_ttgir_syntax'),
                                 ('\n    test.side_effect', 'missing_primitive')]:
                with self.subTest(body=body):
                    row = predict(body)
                    self.assertEqual(row['reason_code'], reason, row.get('reason'))
                    self.assertEqual(row['evidence_gaps']['line'], 3)
