from collections import Counter
from copy import deepcopy
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import time
import unittest

from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.api import Predictor
from cost_model_ttgir.core.source import SourceModel
from cost_model_ttgir.shared_stages import infrastructure_io
from cost_model_ttgir.storage import digest, read_text
from cost_model_ttgir.ttgir_executor import _admit

from test_artifact_semantics import END, HEADER, STORE, request_for
from test_compiler_graph_initializers import READ, graph_request


STORE_KERNEL = HEADER + '\n' + STORE + END


def semantics(result):
    rows = result['candidate_scores']
    return (
        {key: result.get(key) for key in ('selected_candidate', 'best_candidate_set', 'ranking',
                                         'operator_stop', 'winner_scope', 'unjudged_layouts')},
        [(cid, row['status'], row.get('reason_code'), row.get('comparability_key'),
          None if row['score'] is None else struct.pack('d', row['score'])) for cid, row in rows.items()],
    )


def bare_request(root, bodies):
    candidates, manifest = [], {}
    for i, body in enumerate(bodies):
        path = root / f'{i}.ttgir'
        path.write_text(body)
        manifest[str(path)] = digest(path)
        candidates.append(dict(id=str(i), layout_identity=str(len(bodies) - i),
                               ttgir={'kernels': [{'ttgir': str(path)}]}))
    request = request_for(candidates[0]['ttgir']['kernels'][0])
    request.update(candidates=candidates, read_contract=manifest)
    return request


class ScheduledSource(SourceModel):
    """Test-only source model that can block or exit from inside a real worker."""
    def program(self, record):
        if 'barrier' in record:
            with infrastructure_io():
                directory = Path(record['barrier'])
                (directory / str(os.getpid())).touch()
                deadline = time.monotonic() + 10
                while len(list(directory.iterdir())) < 3:
                    if time.monotonic() > deadline:
                        raise RuntimeError('Three workers did not arrive')
                    time.sleep(.01)
        if record.get('crash_once'):
            with infrastructure_io():
                try:
                    Path(record['crash_once']).touch(exist_ok=False)
                except FileExistsError:
                    pass
                else:
                    os._exit(70)
        if record.get('slow'):
            time.sleep(2)
        if record.get('cross_read'):
            # A caller adapter might otherwise swallow the firewall ValueError.
            try:
                read_text(Path(record['ttgir']).with_name('0.ttgir'))
            except ValueError:
                pass
        return super().program(record)



class TTGIRWorkers(unittest.TestCase):
    def test_repeated_stage_and_exact_ties_across_worker_counts(self):
        with TemporaryDirectory() as tmp, Predictor(prediction_config()) as predictor:
            root = Path(tmp)
            request = graph_request(root, ['write', 'read'], alias=False)
            base = request['candidates'][0]
            for i in range(1, 4):
                candidate = deepcopy(base)
                candidate.update(id=str(i), layout_identity=str(i))
                kernels = candidate['ttgir']['kernels']
                private = root / f'write-{i}.ttgir'
                private.write_bytes(Path(kernels[0]['ttgir']).read_bytes())
                kernels[0]['ttgir'] = str(private)
                request['read_contract'][str(private)] = digest(private)
                request['candidates'].append(candidate)
            baseline = predictor.predict(request)
            for jobs in (1, 2, 3, 4, 8, 1):
                actual = predictor.predict(request, jobs=jobs)
                self.assertEqual(semantics(actual), semantics(baseline))
                self.assertEqual(len(actual['best_candidate_set']), 4)
                self.assertEqual(actual['selected_candidate'], '1')
                reuse = Counter()
                for row in actual['candidate_scores'].values():
                    reuse.update(row['stage_reuse'])
                if actual['parallel_execution']['slots'] > 1:
                    self.assertEqual(reuse['shared_misses'], 1)
                    self.assertEqual(reuse['shared_hits'] + reuse['hits'], 3)
                else:
                    self.assertEqual((reuse['misses'], reuse['hits']), (1, 3))
                self.assertLessEqual(actual['parallel_execution']['peak_active'], min(jobs, 4))

    def test_freshness_and_candidate_local_missing_control(self):
        unknown = 'module {\n' + READ + '}\n'
        with TemporaryDirectory() as tmp, Predictor(prediction_config()) as predictor:
            root = Path(tmp)
            request = bare_request(root, [STORE_KERNEL, unknown, STORE_KERNEL])
            serial = predictor.predict(request, output_mode='fast')
            actual = predictor.predict(request, jobs=3, output_mode='fast')
            self.assertEqual(semantics(actual), semantics(serial))
            self.assertEqual(actual['candidate_scores']['1']['reason_code'], 'runtime_data_dependent_control')
            self.assertEqual(actual['analysis_counts']['score_requests'], 3)
            self.assertEqual(actual['winner_scope'], 'judged_subset')
            # Identical blocked inputs stop at the first witness even when the
            # candidate identities are distinct; none requires ISA arbitration.
            blocked = deepcopy(request)
            for candidate in blocked['candidates']:
                candidate['ttgir'] = blocked['candidates'][1]['ttgir']
            actual = predictor.predict(blocked, jobs=8)
            self.assertEqual(actual['operator_stop']['candidate'], '0')
            self.assertEqual(actual['analysis_counts']['score_requests'], 1)
            self.assertIsNone(actual['selected_candidate'])
            path = root / '1.ttgir'

            def change_file_after_freeze(event):
                if event['event'] == 'score_requested' and event['candidate_id'] == '0':
                    path.write_text(STORE_KERNEL)

            predictor.score_observer = change_file_after_freeze
            frozen = predictor.predict(request, jobs=3, output_mode='fast')
            predictor.score_observer = None
            self.assertEqual(semantics(frozen), semantics(serial))
            stale = predictor.predict(request, jobs=2, output_mode='fast')
            self.assertIsNone(stale['selected_candidate'])
            self.assertEqual(stale['execution_failure']['reason_code'], 'artifact_hash_mismatch')
            self.assertEqual(stale['candidate_scores']['2']['status'], 'not_requested')
            request['read_contract'][str(path)] = digest(path)
            fresh = predictor.predict(request, jobs=2, output_mode='fast')
            self.assertEqual(fresh['best_candidate_set'], ['2', '1', '0'])

    def test_another_candidates_blob_does_not_grant_read_permission(self):
        with TemporaryDirectory() as tmp, Predictor(prediction_config(), model_factory=ScheduledSource) as predictor:
            request = bare_request(Path(tmp), [STORE_KERNEL] * 2)
            request['candidates'][1]['ttgir']['kernels'][0]['cross_read'] = True
            result = predictor.predict(request, jobs=2)
            self.assertIsNone(result['selected_candidate'])
            self.assertEqual(result['execution_failure']['reason_code'], 'input_firewall_rejected')

    @unittest.skipUnless(_admit(3) >= 3, 'Three CPU slots are required')
    def test_three_real_workers_and_one_crash_retry(self):
        with TemporaryDirectory() as tmp, Predictor(prediction_config(), model_factory=ScheduledSource) as predictor:
            root = Path(tmp)
            request = bare_request(root, [STORE_KERNEL] * 3)
            barrier = root / 'arrivals'
            barrier.mkdir()
            for candidate in request['candidates']:
                candidate['ttgir']['kernels'][0]['barrier'] = str(barrier)
            result = predictor.predict(request, jobs=3)
            self.assertEqual(result['parallel_execution']['peak_active'], 3)
            self.assertEqual(len(list(barrier.iterdir())), 3)
            self.assertEqual(len(result['best_candidate_set']), 3)
            for candidate in request['candidates']:
                candidate['ttgir']['kernels'][0].pop('barrier')
            request['candidates'][1]['ttgir']['kernels'][0]['crash_once'] = str(root / 'crashed')
            replacement = predictor.predict(request, jobs=3)
            self.assertEqual(replacement['parallel_execution']['attempts'], 4)
            self.assertEqual(semantics(result), semantics(replacement))

    def test_required_timeout_cannot_publish_subset_winner(self):
        config = prediction_config()
        config['ttgir_timeout_seconds'] = .4
        with TemporaryDirectory() as tmp, Predictor(config, model_factory=ScheduledSource) as predictor:
            request = bare_request(Path(tmp), [STORE_KERNEL] * 3)
            request['candidates'][1]['ttgir']['kernels'][0]['slow'] = True
            for jobs in (1, 3):
                result = predictor.predict(request, jobs=jobs, output_mode='fast')
                self.assertEqual(result['execution_status'], 'incomplete')
                self.assertEqual(result['execution_failure']['candidate'], '1')
                self.assertEqual(result['execution_failure']['execution_status'], 'timed_out')
                self.assertIsNone(result['selected_candidate'])
                self.assertEqual(result['candidate_scores']['2']['status'], 'not_requested')
                self.assertEqual(result['analysis_counts']['score_requests'], 2)
