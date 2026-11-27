"""Native-ranking.v1 API. No two-layout comparator or strategy fallback."""
from pathlib import Path
import time
from .storage import read_json, digest, identity
from .inputs import InputError, validate_request, read_guard
from .budget import analysis_budget
from .models.ttgir.calibration import Calibration as TTCalibration
from .models.native.calibration import Calibration as ISACalibration
from .models.native.model import NativeModel
from .core.source import SourceModel
from .core.machine import MachineModel
from .plan_inputs import Unscorable
from .configuration import validate_prediction_config
from ._resources import PACKAGE_ROOT, reference_root, prediction_config, code_files
from .candidate_scoring import CandidateScoring


class Predictor(CandidateScoring):
    """Single-owner scorer. Serialize requests per instance or isolate workers by process."""
    def __init__(self, config, model_factories=None, score_observer=None):
        config = prediction_config(config)
        validate_prediction_config(config)
        if 'runtime_analysis' in config:
            from .analysis_policy import validate_policy
            config['runtime_analysis'] = validate_policy(config['runtime_analysis'])
        self.score_observer=score_observer; self.score_observer_errors=[]
        self.config=dict(config,selection_strategy='independent-score',independent_score_policy='native-ranking')
        self.models={}; self.calibrations={}; self.calibration_files={}; self.initialization_reads={}
        self.candidate_score_cache={}
        from .stage_scoring import StageScoreMemo
        self.stage_score_memos={layer:StageScoreMemo() for layer in ('ttgir','isa')}
        for layer,cal_class,model_class in [('ttgir',TTCalibration,SourceModel),('isa',ISACalibration,MachineModel)]:
            assets=reference_root(layer)
            files=[p for p in assets.rglob('*') if p.is_file()]+list(Path(config['calibration_root']).rglob('*.csv'))
            primitive_root=Path(config['calibration_root']).resolve()
            primitive_manifest=primitive_root/'manifest.json'
            if primitive_manifest.exists():
                # Declare the campaign's exact proof closure, including its
                # JSON schema/unit contract. Never permit arbitrary root reads.
                with read_guard([primitive_manifest]):
                    primitive_contract=read_json(primitive_manifest)
                if primitive_contract.get('schema')!='zhiyuan-primitive-tables-v1':
                    raise InputError('Unsupported primitive proof manifest')
                files.append(primitive_manifest)
                for name in primitive_contract.get('sources',{}):
                    proof=(primitive_root/name).resolve()
                    if not proof.is_relative_to(primitive_root):
                        raise InputError('Primitive proof escapes calibration root')
                    files.append(proof)
            files += list(code_files(include_bytecode=True))
            with read_guard(files) as opened:
                cal=cal_class(config['calibration_root'],read_json(assets/'calibration/hardware_profile.json'))
                model=(model_factories or {}).get(layer,model_class)(cal)
                if 'runtime_analysis' in config:
                    model.analysis_policy = dict(config['runtime_analysis'])
            self.models[layer]=model; self.calibrations[layer]=cal
            self.initialization_reads[layer]=sorted(opened)
            self.calibration_files[layer]={str(Path(p).resolve()):digest(p) for p in files if str(Path(p).resolve()) in opened}
        # Both models price the same target. The ISA calibration already
        # validates independent native issue/RAW/service probes and their full
        # raw/source/assembler closure. Sharing those immutable measurements
        # does not expose any candidate's ISA, resources, payload or timing.
        ttcal=self.calibrations.get('ttgir');nativecal=self.calibrations.get('isa')
        if isinstance(ttcal,TTCalibration) and isinstance(nativecal,ISACalibration):
            ttcal.attach_independent_calibration(nativecal)
            view=getattr(self.models.get('ttgir'),'cal',None)
            if view is not None and hasattr(view,'hashes'):view.hashes.update(ttcal.hashes)
            self.calibration_files['ttgir'].update(self.calibration_files['isa'])
        if 'runtime_analysis' in config and isinstance(self.models['isa'],NativeModel):
            self.models['isa'].ttgir_model=self.models['ttgir']
        self.code_hash=identity({'src/cost_model_mix/'+p.relative_to(PACKAGE_ROOT).as_posix():digest(p) for p in code_files()})
        self.config_hash=identity(self.config)
        self._calibration_fingerprints={layer:identity(files) for layer,files in self.calibration_files.items()}
        self._code_read_files = frozenset(str(p.resolve()) for p in code_files(include_bytecode=True))
        self._canonical_request=None;self._canonical_contracts={}
        self._unique_ttgir_stages=frozenset()
        self.iteration_resolver=None
        self._ttgir_executor = None


    def predict(self, request, mode=None, *, diagnostics="full", output_mode="evidence", jobs=None):
        """Predict a layout; explicit jobs opt into the ordered TTGIR executor."""
        from .execution import execution_scope, fast_prediction
        effective_mode = getattr(self, 'config', {}).get('mode', 'mix') if mode is None else mode
        options = {} if jobs is None else {'jobs': jobs}
        with execution_scope(output_mode, selection_only=effective_mode == 'ttgir-only'):
            result = self._predict(request, mode, diagnostics=diagnostics, **options)
        if output_mode == 'fast':
            result=fast_prediction(result)
            selected=result.get('selected_candidate')
            if selected is not None:result['selected_layout_identity']=next(c['layout_identity'] for c in request['candidates'] if c['id']==selected)
        return result

    def close(self):
        executor = getattr(self, '_ttgir_executor', None)
        if executor is not None:
            executor.close()
            self._ttgir_executor = None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def _predict(self, request, mode=None, *, diagnostics="full", score_batch=None, jobs=None):
        from .selection import select
        start=time.monotonic()
        if diagnostics not in ('full', 'minimal'):
            raise ValueError('diagnostics must be full or minimal')
        mode=self.config.get('mode','mix') if mode is None else mode
        managed = jobs is not None and score_batch is None
        if managed:
            if type(jobs) is not int or jobs < 1:
                raise ValueError('jobs must be a positive integer')
            if mode != 'ttgir-only':
                raise ValueError('jobs requires ttgir-only mode')
        validate_request(request, verify_hashes=False)
        for memo in getattr(self,'stage_score_memos',{}).values(): memo.clear()
        previous=(getattr(self,'_canonical_request',None),getattr(self,'_canonical_contracts',{}),
                  getattr(self,'_unique_ttgir_stages',frozenset()))
        if not managed:
            self._prepare_request(request)
        # The pool deadline is the same outer wall clock the driver already
        # enforces; honouring it inside selection keeps partial ISA evidence
        # and discloses unreached candidates instead of losing the whole pool.
        deadline=self.config.get('pool_deadline_seconds')
        pool_start=time.monotonic()
        def bounded_score(candidate,layer):
            if deadline is not None and layer=='isa':
                remaining=deadline-(time.monotonic()-pool_start)
                if remaining<=0:
                    try:
                        raise Unscorable('Pool deadline reached before this ISA analysis started','no_model_return_before_pool_deadline')
                    except Unscorable as exc:
                        return {'layer':layer,'score':None,'status':'unscorable',
                                'execution_status':'completed','reason_code':exc.code,'reason':str(exc),
                                'analysis_seconds':0.,'explicit_budget_seconds':None,'cache_hit':False,
                                'analysis_invoked':False,'analysis_source':'pool-deadline'}
                # The remaining pool wall clock bounds this analysis too, so a
                # long native refinement is cancelled (disclosed as timed out)
                # instead of losing the whole pool to the outer SIGTERM.
                with analysis_budget(remaining):
                    return self._score_candidate(request,candidate,layer)
            return self._score_candidate(request,candidate,layer)
        try:
            resolution = self.config.get('numeric_resolution', 1e-9)
            if managed:
                from .ttgir_executor import TTGIRExecutor
                from .execution import output_mode, selection_only
                if self._ttgir_executor is None:
                    self._ttgir_executor = TTGIRExecutor()
                expiry = start + deadline if deadline is not None else None
                with self._ttgir_executor.open(self, request, jobs, output_mode(), selection_only(), expiry) as rows:
                    def take(candidate, layer):
                        cid = candidate['id']
                        self._notify_score_event('score_requested', cid, layer)
                        row = rows.take(candidate, layer)
                        if row.get('analysis_invoked'):
                            self._notify_score_event('analysis_started', cid, layer)
                        elif row.get('cache_hit'):
                            self._notify_score_event('score_cache_hit', cid, layer)
                        self._notify_score_event('score_completed', cid, layer, status=row['status'],
                                                 execution_status=row['execution_status'], reason_code=row.get('reason_code'))
                        return row

                    result = select(request, take, mode, resolution, require_complete=True)
                    result['parallel_execution'] = dict(requested_jobs=jobs, slots=rows.slots,
                                                        peak_active=rows.peak, attempts=rows.attempts)
            else:
                result=select(request,bounded_score,mode,resolution,score_batch=score_batch)
        finally:
            self._canonical_request,self._canonical_contracts,self._unique_ttgir_stages=previous
        effective=dict(self.config,selection_strategy='independent-score',mode=mode)
        result.update(code_hash=self.code_hash,config_hash=self.config_hash,
                      effective_prediction_config=effective,effective_config_hash=identity(effective),
                      calibration_hashes=self.calibration_files,
                      calibration_identity={layer:identity(files) for layer,files in self.calibration_files.items()},
                      analysis_seconds=time.monotonic()-start)
        if diagnostics == 'minimal':
            from .evidence import compact_prediction
            result = compact_prediction(result)
            result['analysis_seconds'] = time.monotonic()-start
        return result

    def score_candidate(self, request, candidate, layer, *, output_mode="evidence"):
        """Public timing-free scoring API; apply the same firewall as predict.

        Selection validates once and calls the private implementation, avoiding
        a repeated whole-pool validation for each of its k candidates.
        """
        from .inputs import InputError
        validate_request(request, verify_hashes=False)
        for memo in getattr(self,'stage_score_memos',{}).values(): memo.clear()
        if candidate not in request['candidates']:
            raise InputError('Scored candidate is not part of the declared request')
        from .execution import execution_scope
        with execution_scope(output_mode):
            return self._score_candidate(request,candidate,layer)


def predict(request,config,mode=None,*,diagnostics="full",output_mode="evidence",jobs=None):
    with Predictor(config) as predictor:
        return predictor.predict(request,mode,diagnostics=diagnostics,output_mode=output_mode,jobs=jobs)
