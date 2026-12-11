"""Score and select complete TTGIR layout plans for one workload instance."""
from pathlib import Path
import time

from ._resources import PACKAGE_ROOT, code_files, prediction_config, primitive_root, reference_root
from .candidate_scoring import CandidateScoring
from .configuration import validate_prediction_config
from .core.source import SourceModel
from .inputs import InputError, read_guard, validate_request
from .models.primitive_calibration import PrimitiveCalibration
from .models.ttgir.calibration import Calibration
from .stage_scoring import StageScoreMemo
from .storage import digest, identity, read_json


class Predictor(CandidateScoring):
    """Single-owner scorer. Use a separate instance per concurrent caller."""
    def __init__(self, config=None, *, model_factory=SourceModel, score_observer=None):
        config = prediction_config(config)
        validate_prediction_config(config)
        if 'runtime_analysis' in config:
            from .analysis_policy import validate_policy
            config['runtime_analysis'] = validate_policy(config['runtime_analysis'])
        self.config = config
        self.score_observer = score_observer
        self.score_observer_errors = []
        self.candidate_score_cache = {}
        self.stage_score_memo = StageScoreMemo()

        primitive_tables = Path(config['calibration_root'])
        files = [p for root in (reference_root(), primitive_root()) for p in root.rglob('*') if p.is_file()]
        files.extend(primitive_tables.rglob('*.csv'))
        manifest = primitive_tables / 'manifest.json'
        if manifest.exists():
            with read_guard([manifest]):
                contract = read_json(manifest)
            if contract.get('schema') != 'zhiyuan-primitive-tables-v1':
                raise InputError('Unsupported primitive proof manifest')
            files.append(manifest)
            for name in contract.get('sources', {}):
                proof = (primitive_tables / name).resolve()
                if not proof.is_relative_to(primitive_tables):
                    raise InputError('Primitive proof escapes calibration root')
                files.append(proof)
        self._code_read_files = frozenset(str(p.resolve()) for p in code_files(include_bytecode=True))
        with read_guard([*files, *self._code_read_files]) as opened:
            calibration = Calibration(primitive_tables, read_json(reference_root() / 'calibration/hardware_profile.json'))
            primitive = PrimitiveCalibration(
                primitive_tables, read_json(primitive_root() / 'calibration/hardware_profile.json'),
                measurements=calibration.measurements,
            )
            calibration.attach_independent_calibration(primitive)
            model = model_factory(calibration)
            if 'runtime_analysis' in config:
                model.analysis_policy = dict(config['runtime_analysis'])
        self.model = model
        self.calibration = calibration
        self.initialization_reads = sorted(opened)
        self.calibration_files = {str(p.resolve()): digest(p) for p in files if str(p.resolve()) in opened}
        self._calibration_fingerprint = identity(self.calibration_files)
        self.code_hash = identity({'src/cost_model_ttgir/' + p.relative_to(PACKAGE_ROOT).as_posix(): digest(p)
                                   for p in code_files()})
        self.config_hash = identity(config)
        self._canonical_request = None
        self._canonical_contract = {}
        self._unique_ttgir_stages = frozenset()
        self._ttgir_executor = None

    def predict(self, request, *, diagnostics='full', output_mode='evidence', jobs=None):
        """Predict a layout; explicit jobs opt into the ordered TTGIR executor."""
        from .execution import execution_scope, fast_prediction
        with execution_scope(output_mode, selection_only=True):
            result = self._predict(request, diagnostics=diagnostics, jobs=jobs)
        if output_mode == 'shadow':
            from .decision_facts import shadow_comparison
            result['shadow_comparison'] = shadow_comparison(result)
        if output_mode in ('fast', 'shadow'):
            result = fast_prediction(result, output_mode)
            selected = result['selected_candidate']
            if selected is not None:
                result['selected_layout_identity'] = next(c['layout_identity'] for c in request['candidates']
                                                          if c['id'] == selected)
        return result

    def close(self):
        if self._ttgir_executor is not None:
            self._ttgir_executor.close()
            self._ttgir_executor = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def _predict(self, request, *, diagnostics='full', score_batch=None, jobs=None, deadline=None):
        from .selection import select

        start = time.monotonic()
        if diagnostics not in ('full', 'minimal'):
            raise ValueError('diagnostics must be full or minimal')
        if jobs is not None and (type(jobs) is not int or jobs < 1 or score_batch is not None):
            raise ValueError('jobs must be a positive integer and cannot be combined with external batch scoring')
        validate_request(request, verify_hashes=False)
        self.stage_score_memo.clear()
        previous = self._canonical_request, self._canonical_contract, self._unique_ttgir_stages
        duration = self.config.get('pool_deadline_seconds')
        expiry = deadline
        if duration is not None:
            expiry = start + duration if expiry is None else min(expiry, start + duration)

        def refine(candidate, stages, *, packed_stages=()):
            remaining = None if expiry is None else expiry - time.monotonic()
            if remaining is not None and remaining <= 0:
                return None
            return self.score_ttgir(request, candidate, remaining=remaining, refine_stages=stages,
                                        packed_stages=packed_stages)

        retry = refine if score_batch is None or expiry is not None else None
        try:
            if jobs is not None:
                from .execution import output_mode, selection_only
                from .ttgir_executor import TTGIRExecutor
                if self._ttgir_executor is None:
                    self._ttgir_executor = TTGIRExecutor()
                with self._ttgir_executor.open(self, request, jobs, output_mode(), selection_only(), expiry) as rows:
                    def take(candidate):
                        cid = candidate['id']
                        self._notify_score_event('score_requested', cid)
                        row = rows.take(candidate)
                        if row.get('analysis_invoked'):
                            self._notify_score_event('analysis_started', cid)
                        elif row.get('cache_hit'):
                            self._notify_score_event('score_cache_hit', cid)
                        self._notify_score_event('score_completed', cid, status=row['status'],
                                                 execution_status=row['execution_status'], reason_code=row.get('reason_code'))
                        return row

                    result = select(request, take, refine=retry, require_complete=True)
                    result['parallel_execution'] = dict(requested_jobs=jobs, slots=rows.slots,
                                                        peak_active=rows.peak, attempts=rows.attempts)
            else:
                self._prepare_request(request)

                def score(candidate):
                    remaining = None if expiry is None else max(0., expiry - time.monotonic())
                    return self.score_ttgir(request, candidate, remaining=remaining)

                result = select(request, score, score_batch=score_batch, refine=retry,
                                require_complete=duration is not None)
        finally:
            self._canonical_request, self._canonical_contract, self._unique_ttgir_stages = previous
        result.update(code_hash=self.code_hash, config_hash=self.config_hash,
                      effective_prediction_config=dict(self.config), effective_config_hash=identity(self.config),
                      calibration_hashes=self.calibration_files, calibration_identity=self._calibration_fingerprint,
                      analysis_seconds=time.monotonic() - start)
        if diagnostics == 'minimal':
            from .evidence import compact_prediction
            result = compact_prediction(result)
            result['analysis_seconds'] = time.monotonic() - start
        return result

    def score_candidate(self, request, candidate, *, output_mode='evidence'):
        """Score one declared candidate with the same input firewall as predict."""
        from .execution import execution_scope
        validate_request(request, verify_hashes=False)
        if candidate not in request['candidates']:
            raise InputError('Scored candidate is not part of the declared request')
        self.stage_score_memo.clear()
        with execution_scope(output_mode):
            return self.score_ttgir(request, candidate)


def predict(request, config=None, *, diagnostics='full', output_mode='evidence', jobs=None):
    with Predictor(config) as predictor:
        return predictor.predict(request, diagnostics=diagnostics, output_mode=output_mode, jobs=jobs)
