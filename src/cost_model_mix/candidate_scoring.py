"""Shared guarded candidate scoring; pool scheduling stays outside this module."""
from contextlib import nullcontext
from pathlib import Path
import pickle
import time

from . import candidate_inputs
from ._resources import code_files
from .budget import AnalysisTimeout, BudgetUnavailable, analysis_budget
from .core import plan as graph_replay
from .execution import output_mode, selection_only
from .inputs import InputError, read_guard
from .models.grid_domain import DomainError
from .models.ttgir.ttgir_ir import UnsupportedSyntax, UnsupportedTarget
from .plan_inputs import Unscorable
from .storage import VerifiedInputs, digest, identity, read_bound_json


class CandidateScoring:
    """The scoring state belongs to one process and one caller at a time."""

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

    def _score_candidate(self, request, candidate, layer, *, cache_result=True):
        if layer == 'ttgir':
            return self.score_ttgir(request, candidate, cache_result=cache_result)
        if layer != 'isa':
            raise ValueError('Unknown inference layer')
        return self._score_bound(request, candidate, layer, cache_result=cache_result)

    def score_ttgir(self, request, candidate, *, prepared=None, verified=None, repeated=None, cache_result=True):
        return self._score_bound(request, candidate, 'ttgir', prepared=prepared, verified=verified,
                                 repeated=repeated, cache_result=cache_result)

    def _score_bound(self, request, candidate, layer, *, cache_result, prepared=None, verified=None, repeated=None):
        """Guarded implementation; cache identity has no pool/opponent."""
        start=time.monotonic();opened=set();stage_memo=None;stage_before={}
        for memo in self.stage_score_memos.values(): memo.evidence_handles.clear()
        if prepared is None:  # The ordered executor reports only committed events.
            self._notify_score_event('score_requested',candidate['id'],layer)
        budget=self.config.get('analysis_timeouts_by_layer',{}).get(layer,self.config.get('analysis_timeout_seconds'))
        base={'layer':layer,'score':None,'status':'unscorable','execution_status':'completed',
              'explicit_budget_seconds':budget,'cache_hit':False,
              'analysis_invoked':False,'analysis_source':'candidate-input-validation'}
        try:
            spec=candidate['layers'].get(layer)
            if prepared is None:
                binding = candidate_inputs.Binding({}, opened)
                contract = (self._canonical_contracts.get(layer,{}) if getattr(self,'_canonical_request',None) is request else
                            {str(Path(p).resolve()):h for p,h in request.get('read_contract',{}).get(layer,{}).items()})
                verified = VerifiedInputs() if layer == 'ttgir' else None
                with verified.activate() if verified is not None else nullcontext():
                    candidate_inputs.bind(spec, request.get('input_facts'), layer, contract, verified, binding)
            else:
                binding, error = prepared
                opened.update(binding.opened)
                if error is not None:
                    raise error
            closure = binding.closure
            resolution=None
            resolver=getattr(self,'iteration_resolver',None)
            if prepared is None and resolver is not None:
                try:resolution=resolver.resolve(request,candidate)
                except (Unscorable,InputError,DomainError,KeyError,TypeError,ValueError) as exc:
                    base['iteration_resolution_gap']=str(exc)
                for current in self.models.values():current.iteration_resolution=resolution
                if resolution is not None:base['iteration_resolution']=resolution.evidence()
            conditions=self._score_model_conditions(layer)
            if resolution is not None:conditions=dict(conditions,iteration_contract=resolution.identity)
            calibration_key=getattr(self,'_calibration_fingerprints',{}).get(layer)
            if calibration_key is None:calibration_key=identity(self.calibration_files[layer])
            base['model_conditions']=conditions
            if prepared is None:
                key=identity([layer,spec,request['instance'],closure,self.code_hash,calibration_key,conditions,
                              output_mode(), selection_only()])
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
            if prepared is None:
                self._notify_score_event('analysis_started',candidate['id'],layer)
            with read_guard(files, canonical=True, strict=prepared is not None) as analysis_opened, (
                    verified.activate() if verified is not None else nullcontext()):
                base.update(analysis_invoked=True,analysis_source='single-candidate-model')
                remaining=max(0.,budget-(time.monotonic()-start)) if budget is not None else None
                if remaining is not None and remaining<=0:raise AnalysisTimeout('Iteration proof resolution exhausted the candidate analysis budget')
                unique = (getattr(self, '_unique_ttgir_stages', ())
                          if getattr(self, '_canonical_request', None) is request and selection_only() and layer == 'ttgir'
                          else ())
                with analysis_budget(remaining), stage_memo.activate(model,closure,stage_conditions,
                                                                     unique=unique, repeated=repeated):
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
        if prepared is None:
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
            if layer == 'ttgir':
                from .core import calendar
                self.score_model_conditions[layer].update(
                    analysis_policy=getattr(model, 'analysis_policy', None),
                    event_budgets=(calendar._EVENT_BUDGET, calendar._DEVICE_EVENT_BUDGET),
                )
        return dict(self.score_model_conditions.get(layer,{'available':False}), independent_score_policy='native-ranking',
                    ranking_version=getattr(model, 'VERSION', 'native-ranking.v1'), output_mode=output_mode())

    def _reset_score_model(self,layer,diagnostic):
        """Do not let a cancelled/failed model contaminate later candidates."""
        model=self.models.get(layer)
        try:
            if model is None:raise RuntimeError('The previous model could not be reconstructed')
            self.models[layer] = type(model)(self.calibrations[layer])
            if hasattr(model,'analysis_policy'):self.models[layer].analysis_policy=dict(model.analysis_policy)
            isa = self.models.get('isa')
            if isa is not None:
                from .models.native.model import NativeModel
                previous_isa = model if layer == 'isa' else isa
                if isinstance(isa, NativeModel) and hasattr(previous_isa, 'ttgir_model'):
                    isa.ttgir_model = self.models.get('ttgir')
            self.iteration_resolver=None
        except Exception as exc:
            self.models[layer]=None
            diagnostic['model_reset_error']=str(exc)
