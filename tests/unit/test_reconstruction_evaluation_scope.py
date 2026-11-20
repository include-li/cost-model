"""The scored-candidate subset must not change a campaign's declared scope."""
import contextlib
import csv
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[2] / 'tools/reconstruction/evaluate55.py'
SPEC = importlib.util.spec_from_file_location('reconstruction_evaluation_scope', SCRIPT)
EVALUATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EVALUATOR)


class EvaluationScopeTests(unittest.TestCase):
    def evaluate(self, *, subset, count):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            campaign = root / 'evidence/campaign'
            campaign.mkdir(parents=True)
            truth = root / 'truth'
            truth.mkdir()
            index = []
            results = []
            labels = []
            for number in range(count):
                name = f'fixture{number}'
                index.append(dict(operator=name, candidates=1, request_sha256=name,
                                  baseline_id='a', missing_isa=0))
                results.append(dict(operator=name, exit_code=0, seconds=1.))
                folder = campaign / name
                folder.mkdir()
                prediction = dict(pool_identity=name, candidate_count=1,
                                  candidate_dispositions={'a': {}}, code_hash='same-code',
                                  workers=1, selected_candidate='a', selection_layer='isa',
                                  candidate_scores={'isa': {'a': {'status': 'scored'}}})
                (folder / 'prediction.json').write_text(json.dumps(prediction))
                labels.append(dict(operator=name, plan_id='a', status='passed',
                                   samples=40, warmups=8, mean_us=10., median_us=10.))
            complete = dict(operators=count, results=results, seconds=float(count),
                            requested_operators=[row['operator'] for row in results])
            (campaign / 'complete.json').write_text(json.dumps(complete))
            index_file = root / 'index.json'
            index_file.write_text(json.dumps(index))
            with (truth / 'results.csv').open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=tuple(labels[0]))
                writer.writeheader()
                writer.writerows(labels)
            destination = root / 'report'
            # Provenance is checked against real measurement receipts in the
            # campaign. This fixture isolates post-selection scope accounting.
            with patch.object(EVALUATOR, 'validate_truth', return_value={}), contextlib.redirect_stdout(io.StringIO()):
                EVALUATOR.evaluate(root / 'evidence', truth, index_file, destination, subset=subset)
            return json.loads((destination / 'summary.json').read_text())

    def test_full_campaign_keeps_all55_denominators_after_selection(self):
        summary = self.evaluate(subset=False, count=55)
        self.assertEqual(summary['scope'], 'complete frozen 55 pools')
        self.assertEqual(summary['top1_all55'], 1.)
        self.assertEqual(summary['near3_all55'], 1.)

    def test_focused_campaign_never_becomes_full_acceptance(self):
        summary = self.evaluate(subset=True, count=2)
        self.assertEqual(summary['scope'], 'focused complete pools; not full-55 acceptance')
        self.assertIsNone(summary['top1_all55'])
        self.assertIsNone(summary['near3_all55'])


if __name__ == '__main__':
    unittest.main()
