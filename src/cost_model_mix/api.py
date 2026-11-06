"""Native-ranking.v1 API. No two-layout comparator or strategy fallback."""
from contextlib import nullcontext
from pathlib import Path
import time, importlib
import difflib, posixpath, struct
from .storage import read_json, digest, identity
from .inputs import InputError, validate_request, read_guard
from .budget import analysis_budget, AnalysisTimeout
from .models.ttgir.calibration import Calibration as TTCalibration
from .models.ttgir.ttgir_model import TTGIRModel
from .models.native.calibration import Calibration as ISACalibration
from .models.native.model import NativeModel
from .configuration import MODES, validate_prediction_config
from ._resources import PACKAGE_ROOT, reference_root, prediction_config, code_files

class Predictor:
    def __init__(self, config, model_factories=None, score_observer=None):
        config = prediction_config(config)
        validate_prediction_config(config)
        for directory in ('ttgir','native'):
            for module in sorted((PACKAGE_ROOT/'models'/directory).glob('*.py')):
                if not module.stem.startswith('__'):
                    importlib.import_module(__package__+'.models.'+directory+'.'+module.stem)
        self.score_observer=score_observer; self.score_observer_errors=[]
        self.config=dict(config,selection_strategy='independent-score',independent_score_policy='native-ranking')
        self.models={}; self.calibrations={}; self.calibration_files={}; self.initialization_reads={}
        self.candidate_score_cache={}
        from .stage_scoring import StageScoreMemo
        self.stage_score_memos={layer:StageScoreMemo() for layer in ('ttgir','isa')}
        for layer,cal_class,model_class in [('ttgir',TTCalibration,TTGIRModel),('isa',ISACalibration,NativeModel)]:
            assets=reference_root(layer)
            files=[p for p in assets.rglob('*') if p.is_file()]+list(Path(config['calibration_root']).rglob('*.csv'))
            files += list(code_files(include_bytecode=True))
            with read_guard(files) as opened:
                cal=cal_class(config['calibration_root'],read_json(assets/'calibration/hardware_profile.json'))
                model=(model_factories or {}).get(layer,model_class)(cal)
                if 'runtime_analysis' in config:
                    from .analysis_policy import validate_policy
                    model.analysis_policy=validate_policy(config['runtime_analysis'])
            self.models[layer]=model; self.calibrations[layer]=cal
            self.initialization_reads[layer]=sorted(opened)
            self.calibration_files[layer]={str(Path(p).resolve()):digest(p) for p in files if str(Path(p).resolve()) in opened}
        if 'runtime_analysis' in config and isinstance(self.models['isa'],NativeModel):
            self.models['isa'].ttgir_model=self.models['ttgir']
        self.code_hash=identity({'src/cost_model_mix/'+p.relative_to(PACKAGE_ROOT).as_posix():digest(p) for p in code_files()})
        self.config_hash=identity(self.config)
        self._canonical_request=None;self._canonical_contracts={}


    def predict(self, request, mode=None, *, diagnostics="full", output_mode="evidence"):
        from .execution import execution_scope, fast_prediction
        with execution_scope(output_mode):
            result = self._predict(request, mode, diagnostics=diagnostics)
        if output_mode == 'fast':
            result=fast_prediction(result)
            selected=result.get('selected_candidate')
            if selected is not None:result['selected_layout_identity']=next(c['layout_identity'] for c in request['candidates'] if c['id']==selected)
        return result

    def _predict(self, request, mode=None, *, diagnostics="full"):
        from .selection import select
        start=time.monotonic()
        if diagnostics not in ('full', 'minimal'):
            raise ValueError('diagnostics must be full or minimal')
        validate_request(request, verify_hashes=False)
        for memo in getattr(self,'stage_score_memos',{}).values(): memo.clear()
        mode=self.config.get('mode','mix') if mode is None else mode
        previous=(getattr(self,'_canonical_request',None),getattr(self,'_canonical_contracts',{}))
        self._prepare_request(request)
        try:
            result=select(request,lambda candidate,layer:self._score_candidate(request,candidate,layer),
                          mode,self.config.get('numeric_resolution',1e-9),
                          prefer_runtime_estimates=self.config.get('runtime_analysis',{}).get('prefer_ttgir_runtime_estimates',False))
        finally:
            self._canonical_request,self._canonical_contracts=previous
        effective=dict(self.config,selection_strategy='independent-score',mode=mode)
        result.update(code_hash=self.code_hash,config_hash=self.config_hash,
                      effective_prediction_config=effective,effective_config_hash=identity(effective),
                      calibration_hashes=self.calibration_files,analysis_seconds=time.monotonic()-start)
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
        from .scoring import score_plan
        from .scoring import Unscorable
        from .inputs import _walk
        import copy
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
                        if digest(path)!=contract[path]:raise Unscorable('Frozen candidate input changed: '+path, 'artifact_hash_mismatch', {'path':path})
                        closure[path]=contract[path]
                        if Path(path).suffix=='.json':
                            data=read_json(path);_walk(data);walk(data)
            # Traverse only files reachable from THIS candidate. The firewall
            # denies undeclared primary assets instead of widening the closure.
            with read_guard(contract,canonical=True) as opened:
                walk(spec)
                for record in spec.get('kernels',[]):
                    if record.get('amdgcn'):
                        for name in ('kernel.py','kernel.source'):
                            walk(str(Path(record['amdgcn']).parent/name))
            conditions=self._score_model_conditions(layer)
            key=identity([layer,spec,request['instance'],closure,self.code_hash,self.calibration_files[layer],conditions])
            base['model_conditions']=conditions
            if not hasattr(self,'candidate_score_cache'):self.candidate_score_cache={}
            if key in self.candidate_score_cache:
                self._notify_score_event('score_cache_hit',candidate['id'],layer)
                return dict(copy.deepcopy(self.candidate_score_cache[key]),cache_hit=True,analysis_invoked=False,
                            analysis_source='candidate-score-cache',analysis_seconds=time.monotonic()-start,opened_files=sorted(opened))
            files=set(closure)|set(self.calibration_files[layer])
            files|={str(p) for p in code_files(include_bytecode=True)}
            model=self.models[layer]
            stage_memo=self.stage_score_memos[layer];stage_before=dict(stage_memo.stats)
            stage_conditions=identity((self.code_hash,self.config_hash,self.calibration_files[layer],conditions))
            self._notify_score_event('analysis_started',candidate['id'],layer)
            with read_guard(files) as analysis_opened:
                base.update(analysis_invoked=True,analysis_source='single-candidate-model')
                scope = getattr(model, 'analysis_scope', nullcontext)
                with analysis_budget(budget), scope(), stage_memo.activate(model,closure,stage_conditions):
                    nominal=score_plan(model,spec,request['instance'],layer)
                    policy=getattr(model,'backend_scenario','separate_dpp')
                    witnesses={policy:nominal['score']} if layer=='ttgir' else {}
                    if layer=='ttgir' and nominal['dpp_eligible'] and getattr(model,'assess_backend',False):
                        scenario=model.backend_scenario
                        try:
                            alternate='fused_dpp' if scenario=='separate_dpp' else 'separate_dpp'
                            model.backend_scenario=alternate
                            fused=score_plan(model,spec,request['instance'],layer)
                            witnesses[alternate]=fused['score']
                        finally:model.backend_scenario=scenario
                base.update(nominal,status='scored',witness_scores=witnesses)
            opened.update(analysis_opened)
        except (AnalysisTimeout,TimeoutError) as exc:
            base.update(execution_status='timed_out',reason=str(exc),reason_code='execution_timeout',error_type=type(exc).__name__)
            self._reset_score_model(layer,base)
        except Unscorable as exc:
            base.update(reason=str(exc),reason_code=exc.code,evidence_gaps=exc.details)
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
            if not hasattr(self,'candidate_score_cache'):self.candidate_score_cache={}
            self.candidate_score_cache[key]=copy.deepcopy(base)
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
        return dict(self.score_model_conditions.get(layer,{'available':False}), independent_score_policy='native-ranking', ranking_version='native-ranking.v1', output_mode=output_mode())

    def _reset_score_model(self,layer,diagnostic):
        """Do not let a cancelled/failed model contaminate later candidates."""
        model=self.models.get(layer)
        try:
            if model is None:raise RuntimeError('The previous model could not be reconstructed')
            kwargs={}
            if isinstance(model,TTGIRModel):
                kwargs={'backend_scenario':model.backend_scenario,'assess_backend':model.assess_backend}
            self.models[layer]=type(model)(self.calibrations[layer],**kwargs)
            if hasattr(model,'analysis_policy'):self.models[layer].analysis_policy=dict(model.analysis_policy)
            if isinstance(self.models[layer],NativeModel) and hasattr(model,'ttgir_model'):
                self.models[layer].ttgir_model=self.models.get('ttgir')
            elif layer=='ttgir' and isinstance(self.models.get('isa'),NativeModel) and hasattr(self.models['isa'],'ttgir_model'):
                self.models['isa'].ttgir_model=self.models[layer]
        except Exception as exc:
            self.models[layer]=None
            diagnostic['model_reset_error']=str(exc)

def predict(request,config,mode=None,*,diagnostics="full",output_mode="evidence"):
    return Predictor(config).predict(request,mode,diagnostics=diagnostics,output_mode=output_mode)
