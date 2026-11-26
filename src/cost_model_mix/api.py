"""Native-ranking.v1 API. No two-layout comparator or strategy fallback."""
from pathlib import Path
import time
import pickle
import difflib, posixpath, struct
from .storage import read_json, read_bound_json, digest, identity, VerifiedInputs
from .inputs import InputError, validate_request, read_guard
from .budget import analysis_budget, AnalysisTimeout, BudgetUnavailable
from .models.ttgir.calibration import Calibration as TTCalibration
from .models.native.calibration import Calibration as ISACalibration
from .models.native.model import NativeModel
from .core.source import SourceModel
from .core.machine import MachineModel
from .core import plan as graph_replay
from .plan_inputs import Unscorable
from .configuration import MODES, validate_prediction_config
from .models.ttgir.ttgir_ir import UnsupportedSyntax, UnsupportedTarget
from .models.grid_domain import DomainError
from ._resources import PACKAGE_ROOT, reference_root, prediction_config, code_files

class Predictor:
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
        from .iterations import IterationResolver
        self.iteration_resolver=None


    def predict(self, request, mode=None, *, diagnostics="full", output_mode="evidence"):
        from .execution import execution_scope, fast_prediction
        effective_mode = getattr(self, 'config', {}).get('mode', 'mix') if mode is None else mode
        with execution_scope(output_mode, selection_only=effective_mode == 'ttgir-only'):
            result = self._predict(request, mode, diagnostics=diagnostics)
        if output_mode == 'fast':
            result=fast_prediction(result)
            selected=result.get('selected_candidate')
            if selected is not None:result['selected_layout_identity']=next(c['layout_identity'] for c in request['candidates'] if c['id']==selected)
        return result

    def _predict(self, request, mode=None, *, diagnostics="full", score_batch=None):
        from .selection import select
        start=time.monotonic()
        if diagnostics not in ('full', 'minimal'):
            raise ValueError('diagnostics must be full or minimal')
        validate_request(request, verify_hashes=False)
        for memo in getattr(self,'stage_score_memos',{}).values(): memo.clear()
        mode=self.config.get('mode','mix') if mode is None else mode
        previous=(getattr(self,'_canonical_request',None),getattr(self,'_canonical_contracts',{}),
                  getattr(self,'_unique_ttgir_stages',frozenset()))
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
            result=select(request,bounded_score,
                          mode,self.config.get('numeric_resolution',1e-9), score_batch=score_batch)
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

    def _prepare_request(self, request):
        """Index immutable request declarations, NEVER memoize input contents."""
        self._canonical_request=request
        self._canonical_contracts={layer:{str(Path(p).resolve()):h for p,h in paths.items()}
                                   for layer,paths in request.get('read_contract',{}).items()}
        # An exact memo key contains the record. Unique primary paths cannot
        # hit a request-local stage memo, regardless of binding or grid.
        seen, unique = set(), set()
        for candidate in request.get('candidates', ()):
            records = candidate.get('layers', {}).get('ttgir', {}).get('kernels')
            if not isinstance(records, (list, tuple)):
                continue
            for record in records:
                if not isinstance(record, dict):
                    continue
                primary = record.get('ttgir')
                if isinstance(primary, str):
                    if primary in seen:
                        unique.discard(primary)
                    else:
                        seen.add(primary)
                        unique.add(primary)
        self._unique_ttgir_stages = frozenset(unique)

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

    def _score_candidate(self, request, candidate, layer, *, cache_result=True):
        """Guarded implementation; cache identity has no pool/opponent."""
        from .inputs import _walk
        from .execution import output_mode, selection_only
        from contextlib import nullcontext
        if layer not in ('ttgir','isa'):raise ValueError('Unknown inference layer')
        start=time.monotonic();opened=set();stage_memo=None;stage_before={}
        for memo in self.stage_score_memos.values(): memo.evidence_handles.clear()
        self._notify_score_event('score_requested',candidate['id'],layer)
        budget=self.config.get('analysis_timeouts_by_layer',{}).get(layer,self.config.get('analysis_timeout_seconds'))
        base={'layer':layer,'score':None,'status':'unscorable','execution_status':'completed',
              'explicit_budget_seconds':budget,'cache_hit':False,
              'analysis_invoked':False,'analysis_source':'candidate-input-validation'}
        try:
            spec=candidate['layers'].get(layer)
            if not spec or spec.get('error'):raise Unscorable('Missing prepared '+layer+' layer: '+str((spec or {}).get('error','')), 'missing_layer')
            contract=(self._canonical_contracts.get(layer,{}) if getattr(self,'_canonical_request',None) is request else
                      {str(Path(p).resolve()):h for p,h in request.get('read_contract',{}).get(layer,{}).items()})
            closure={};visited=set()
            verified = VerifiedInputs() if layer == 'ttgir' else None
            def walk(value):
                if isinstance(value,dict):
                    for v in value.values():walk(v)
                elif isinstance(value,(list,tuple)):
                    for v in value:walk(v)
                elif isinstance(value,str):
                    if value in contract:path=value
                    else:
                        if '/' not in value or '\n' in value:return
                        try:path=str(Path(value).resolve())
                        except (OSError,ValueError):return
                    if path in contract and path not in visited:
                        visited.add(path)
                        matches = (verified.verify(path, contract[path]) if verified is not None else digest(path)==contract[path])
                        if not matches:raise Unscorable('Frozen candidate input changed: '+path, 'artifact_hash_mismatch', {'path':path})
                        closure[path]=contract[path]
                        if Path(path).suffix=='.json':
                            data=read_bound_json(path);_walk(data);walk(data)
            # Traverse only files reachable from THIS candidate. The firewall
            # denies undeclared primary assets instead of widening the closure.
            with read_guard(contract,canonical=True) as opened, (verified.activate() if verified is not None else nullcontext()):
                walk(spec)
                if request.get('input_facts'):walk(request['input_facts'])
                for record in spec.get('kernels',[]):
                    if record.get('amdgcn'):
                        for name in ('kernel.py','kernel.source'):
                            walk(str(Path(record['amdgcn']).parent/name))
            resolution=None
            resolver=getattr(self,'iteration_resolver',None)
            if resolver is not None:
                try:resolution=resolver.resolve(request,candidate)
                except (Unscorable,InputError,DomainError,KeyError,TypeError,ValueError) as exc:
                    base['iteration_resolution_gap']=str(exc)
                for current in self.models.values():current.iteration_resolution=resolution
                if resolution is not None:base['iteration_resolution']=resolution.evidence()
            conditions=self._score_model_conditions(layer)
            if resolution is not None:conditions=dict(conditions,iteration_contract=resolution.identity)
            calibration_key=getattr(self,'_calibration_fingerprints',{}).get(layer)
            if calibration_key is None:calibration_key=identity(self.calibration_files[layer])
            key=identity([layer,spec,request['instance'],closure,self.code_hash,calibration_key,conditions,
                          output_mode(), selection_only()])
            base['model_conditions']=conditions
            if not hasattr(self,'candidate_score_cache'):self.candidate_score_cache={}
            if key in self.candidate_score_cache:
                self._notify_score_event('score_cache_hit',candidate['id'],layer)
                return dict(pickle.loads(self.candidate_score_cache[key]),cache_hit=True,analysis_invoked=False,
                            analysis_source='candidate-score-cache',analysis_seconds=time.monotonic()-start,opened_files=sorted(opened))
            files=set(closure)|set(self.calibration_files[layer])
            code_read_files = getattr(self, '_code_read_files', None)
            if code_read_files is None:
                code_read_files = (str(p.resolve()) for p in code_files(include_bytecode=True))
            files.update(code_read_files)
            model=self.models[layer]
            stage_memo=self.stage_score_memos[layer];stage_before=dict(stage_memo.stats)
            shared_conditions={name:value for name,value in conditions.items() if name!='iteration_contract'}
            stage_conditions=identity((self.code_hash,self.config_hash,calibration_key,shared_conditions))
            self._notify_score_event('analysis_started',candidate['id'],layer)
            with read_guard(files, canonical=True) as analysis_opened, (verified.activate() if verified is not None else nullcontext()):
                base.update(analysis_invoked=True,analysis_source='single-candidate-model')
                remaining=max(0.,budget-(time.monotonic()-start)) if budget is not None else None
                if remaining is not None and remaining<=0:raise AnalysisTimeout('Iteration proof resolution exhausted the candidate analysis budget')
                unique = (getattr(self, '_unique_ttgir_stages', ())
                          if getattr(self, '_canonical_request', None) is request and selection_only() and layer == 'ttgir'
                          else ())
                with analysis_budget(remaining), stage_memo.activate(model,closure,stage_conditions, unique=unique):
                    bound_instance=request['instance']
                    if request.get('input_facts'):
                        facts=read_bound_json(request['input_facts'])
                        if (facts.get('schema')!='source-initializer-facts.v1' or facts.get('tensor_payload_read') is not False
                                or facts.get('gpu_execution') is not False or facts.get('operator_timings_used') is not False
                                or facts.get('compiler_graph_id')!=request['instance'].get('provenance',{}).get('compiler_graph_id')):
                            raise InputError('Invalid source-only initializer fact contract')
                        proof=facts.get('producer',{})
                        if digest(proof['path'])!=proof['sha256']:raise InputError('Initializer producer source changed')
                        bound_instance=dict(bound_instance,source_constant_buffers=facts['buffers'])
                    nominal = graph_replay.score_plan(model, spec, bound_instance, layer)
                base.update(nominal, status='scored', witness_scores={})
            opened.update(analysis_opened)
        except BudgetUnavailable as exc:
            base.update(execution_status='failed', reason=str(exc), reason_code='budget_unavailable',
                        failure_scope='candidate')
        except (AnalysisTimeout,TimeoutError) as exc:
            base.update(execution_status='timed_out',reason=str(exc),reason_code='execution_timeout',error_type=type(exc).__name__)
            self._reset_score_model(layer,base)
        except Unscorable as exc:
            base.update(reason=str(exc),reason_code=exc.code,evidence_gaps=exc.details,
                        failure_scope='stage' if 'failed_stage_index' in exc.details else 'candidate')
        except UnsupportedTarget as exc:
            base.update(reason=str(exc), reason_code='unsupported_target', failure_scope='stage')
        except UnsupportedSyntax as exc:
            base.update(reason=str(exc),reason_code='unsupported_ttgir_syntax',evidence_gaps={'line':exc.line})
        except DomainError as exc:
            base.update(reason=str(exc),reason_code='unproved_launch_domain')
        except InputError as exc:
            base.update(execution_status='failed',reason=str(exc),reason_code='input_firewall_rejected',error_type=type(exc).__name__)
        except Exception as exc:
            base.update(execution_status='failed',reason=str(exc),reason_code='execution_failure',error_type=type(exc).__name__)
            if base['analysis_invoked']:self._reset_score_model(layer,base)
        if 'analysis_opened' in locals():opened.update(analysis_opened)
        if stage_memo is not None:
            base['stage_reuse']={key:value-stage_before.get(key,0) for key,value in stage_memo.stats.items()}
        base.update(opened_files=sorted(opened),analysis_seconds=time.monotonic()-start)
        self._notify_score_event('score_completed',candidate['id'],layer,status=base['status'],
                                 execution_status=base['execution_status'],reason_code=base.get('reason_code'))
        if cache_result and 'key' in locals() and base.get('execution_status') == 'completed':
            payload = pickle.dumps(base, protocol=5)
            if len(payload) <= 1 << 20:
                if len(self.candidate_score_cache) >= 64:
                    self.candidate_score_cache.pop(next(iter(self.candidate_score_cache)))
                self.candidate_score_cache[key] = payload
        return base

    def _notify_score_event(self,event,candidate_id,layer,**fields):
        observer=getattr(self,'score_observer',None)
        if observer is None:return
        try:
            observer(dict(event=event,candidate_id=candidate_id,layer=layer,**fields))
        except Exception as exc:
            if not hasattr(self,'score_observer_errors'):self.score_observer_errors=[]
            self.score_observer_errors.append({'event':event,'candidate_id':candidate_id,
                'error_type':type(exc).__name__,'message':str(exc)[:400]})

    def _score_model_conditions(self,layer):
        if not hasattr(self,'score_model_conditions'):self.score_model_conditions={}
        model=self.models.get(layer)
        if model is not None:
            self.score_model_conditions[layer]={
                'class':type(model).__module__+'.'+type(model).__qualname__,
                'version':getattr(model,'VERSION',None),
                'backend_scenario':getattr(model,'backend_scenario',None),
                'assess_backend':getattr(model,'assess_backend',None)}
        from .execution import output_mode
        return dict(self.score_model_conditions.get(layer,{'available':False}), independent_score_policy='native-ranking',
                    ranking_version=getattr(model, 'VERSION', 'native-ranking.v1'), output_mode=output_mode())

    def _reset_score_model(self,layer,diagnostic):
        """Do not let a cancelled/failed model contaminate later candidates."""
        model=self.models.get(layer)
        try:
            if model is None:raise RuntimeError('The previous model could not be reconstructed')
            self.models[layer] = type(model)(self.calibrations[layer])
            if hasattr(model,'analysis_policy'):self.models[layer].analysis_policy=dict(model.analysis_policy)
            if isinstance(self.models[layer],NativeModel) and hasattr(model,'ttgir_model'):
                self.models[layer].ttgir_model=self.models.get('ttgir')
            elif layer=='ttgir' and isinstance(self.models.get('isa'),NativeModel) and hasattr(self.models['isa'],'ttgir_model'):
                self.models['isa'].ttgir_model=self.models[layer]
            from .iterations import IterationResolver
            self.iteration_resolver=None
        except Exception as exc:
            self.models[layer]=None
            diagnostic['model_reset_error']=str(exc)

def predict(request,config,mode=None,*,diagnostics="full",output_mode="evidence"):
    return Predictor(config).predict(request,mode,diagnostics=diagnostics,output_mode=output_mode)
