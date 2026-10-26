"""Independent prediction API. This module never imports benchmark code."""
from itertools import combinations
from pathlib import Path
import time, traceback
# The copied ISA parser lazily imports trusted stdlib modules from guarded code.
# Preload them so the firewall cannot turn a denied import into a false parse.
import difflib, posixpath, struct
import importlib
from .storage import read_json, digest, identity
from .inputs import InputError, validate_request, validate_independent_request, read_guard, case_for
from .bounds import BoundRegistry, decide, local_gap
from .ranking import cycles, derive
from .configuration import resolve_strategy
from .budget import analysis_budget, AnalysisTimeout
from .evidence_cache import FrozenISAEvidenceCache, evidence_key, isa_source_hash
from .models.ttgir.calibration import Calibration as TTCalibration
from .models.ttgir.ttgir_model import TTGIRDifferentialModel
from .models.isa_reference.calibration import Calibration as ISACalibration
from .models.isa_reference.model import DifferentialModel as ISADifferentialModel

# Backward-compatible public name; this is intentionally the reference snapshot.
DifferentialModel = ISADifferentialModel

ROOT=Path(__file__).resolve().parents[2]

class Predictor:
    def __init__(self,config,model_factories=None,score_observer=None):
        if set(config)-{'calibration_root','bound_contracts','candidate_limit','mode','numeric_resolution','analysis_timeout_seconds','analysis_timeouts_by_layer','isa_evidence_cache','ttgir_verdict_policy','selection_strategy'}:
            raise ValueError('Unknown prediction configuration (evaluation policy must remain separate)')
        if config.get('selection_strategy', 'pairwise') not in ('pairwise', 'independent-score'):
            raise ValueError('Unknown selection_strategy')
        policy=config.get('ttgir_verdict_policy','native')
        if policy not in ('native','interval'):
            raise ValueError('ttgir_verdict_policy must be native or interval')
        # Import trusted copied model modules before the artifact firewall. This
        # also works in a fresh -B process with no existing bytecode cache and
        # prevents denied import I/O from being swallowed by numeric parsing.
        for directory in ('ttgir','isa_reference'):
            for module in sorted((ROOT/'src/cost_model_mix/models'/directory).glob('*.py')):
                if module.stem.startswith('__'):continue
                importlib.import_module('cost_model_mix.models.'+directory+'.'+module.stem)
        self.score_observer=score_observer;self.score_observer_errors=[]
        self.config=dict(config);self.cache={};self.evidence_cache={};self.analysis_failures={};self.models={};self.bounds={};self.calibration_files={};self.initialization_reads={}
        self.config['ttgir_verdict_policy']=policy
        contracts=read_json(ROOT/config['bound_contracts']) if not Path(config['bound_contracts']).is_absolute() else read_json(config['bound_contracts'])
        for layer,cal_class,model_class in [('ttgir',TTCalibration,TTGIRDifferentialModel),('isa',ISACalibration,ISADifferentialModel)]:
            assets=ROOT/'data/prepared/reference'/layer
            files=[p for p in assets.rglob('*') if p.is_file()]+[p for p in Path(config['calibration_root']).rglob('*.csv')]
            files += [Path(c['evidence_file']) for c in contracts.get('contracts',{}).values()]
            # Late Python imports are confined to this package's code files.
            files += [p for p in (ROOT/'src/cost_model_mix').rglob('*') if p.is_file() and (p.suffix in ('.py','.pyc'))]
            with read_guard(files) as opened:
                cal=cal_class(config['calibration_root'],read_json(assets/'calibration/hardware_profile.json'))
                model=(model_factories or {}).get(layer,model_class)(cal)
            self.models[layer]=model;self.bounds[layer]=BoundRegistry(contracts,cal)
            self.initialization_reads[layer]=sorted(opened);self.calibration_files[layer]={str(p):digest(p) for p in files if str(p) in opened}
        self.isa_source_hash=isa_source_hash(ROOT)
        self.frozen_isa_cache=None
        self.cache_diagnostics=[]
        cached=config.get('isa_evidence_cache')
        if cached:
            try:
                if any(x in Path(cached['manifest']).resolve().parts for x in ('cost-model-isa','cost-model-ttgir')):
                    raise ValueError('Reference-project cache dependency')
                self.frozen_isa_cache=FrozenISAEvidenceCache(cached['manifest'],cached['sha256'],self.isa_source_hash)
            except (OSError,ValueError) as exc:
                # Optional reuse must not lower the baseline: reject and fully
                # recompute through the unchanged model, never call it missing.
                self.cache_diagnostics.append({'cache_rejected':str(exc),'fallback':'live-original-isa'})
        self.bound_files={'isa':{},'ttgir':{}}
        raw=contracts.get('raw_domain_manifest')
        if raw:
            paths=[Path(raw['path']),Path(raw['source_map'])]
            paths += [Path(row['source_file']) for row in read_json(raw['path'])['records']]
            self.bound_files['ttgir']={str(path.resolve()):digest(path) for path in paths}
        self.code_hash=identity({str(p.relative_to(ROOT)):digest(p) for p in (ROOT/'src/cost_model_mix').rglob('*.py')})
        self.config_hash=identity(self.config);self.bound_policy_hash=identity(contracts)
    def _layer(self,request,a,b,layer,reference=False):
        # Reference-point and production calls share raw evidence, so ISA-only,
        # reference-isa and Mix fallback cannot diverge through cache identity.
        raw_key=identity([identity(request),a['id'],b['id'],layer,
                          self.code_hash,self.config_hash,self.bound_policy_hash])
        policy=self.config.get('ttgir_verdict_policy','native')
        key=identity([raw_key,reference,policy])
        if key in self.cache:
            return dict(self.cache[key],cache_hit=True)
        start=time.monotonic();opened=set();budget=self.config.get('analysis_timeouts_by_layer',{}).get(layer,self.config.get('analysis_timeout_seconds'))
        analysis_source='live-model'
        verdict_policy=('original-isa' if layer == 'isa' else
                        'reference-ttgir-point' if reference else
                        'original-ttgir' if policy == 'native' else 'interval-gated-ttgir')
        point_only=layer == 'isa' or reference or policy == 'native'
        try:
            validate_request(request, layers={layer})
            case=case_for(request,a,b,layer)
            files=set(request['read_contract'].get(layer,{}))|set(self.calibration_files[layer])
            files|=set(getattr(self,'bound_files',{}).get(layer,{}))
            files|={str(p) for p in (ROOT/'src/cost_model_mix').rglob('*') if p.is_file() and p.suffix in ('.py','.pyc')}
            frozen_key=None
            frozen_cache=getattr(self,'frozen_isa_cache',None)
            if layer=='isa' and frozen_cache:
                frozen_key=evidence_key(case,self.isa_source_hash,self.calibration_files['isa'])
                try:
                    frozen_path=frozen_cache.path_for(frozen_key)
                    if frozen_path is not None:files.add(str(frozen_path))
                except (OSError,ValueError) as exc:
                    if not hasattr(self,'cache_diagnostics'):self.cache_diagnostics=[]
                    self.cache_diagnostics.append({'cache_rejected':str(exc),'fallback':'live-original-isa'})
                    frozen_key=None
            with read_guard(files) as opened:
                failures=getattr(self,'analysis_failures',{})
                if raw_key in failures:raise TimeoutError(failures[raw_key])
                if raw_key in self.evidence_cache:
                    analysis_source='in-process-evidence-cache'
                else:
                    cached=None
                    if frozen_key is not None:
                        try:cached=frozen_cache.get(frozen_key)
                        except (OSError,ValueError) as exc:
                            if not hasattr(self,'cache_diagnostics'):self.cache_diagnostics=[]
                            self.cache_diagnostics.append({'cache_rejected':str(exc),'fallback':'live-original-isa'})
                    if cached is not None:
                        analysis_source='frozen-original-isa-cache'
                        self.evidence_cache[raw_key]=cached
                    else:
                        with analysis_budget(budget):
                            self.evidence_cache[raw_key]=self.models[layer].compare(case)
                evidence=self.evidence_cache[raw_key]
                # ISA is the unchanged production baseline.  Do not pass it
                # through BoundRegistry: a new interval gap cannot downgrade
                # an original ISA verdict.
                if layer == 'isa':
                    relation={'baseline_better':'left_better','candidate_better':'right_better'}.get(
                        evidence.get('result'), evidence.get('result'))
                    bounds=None
                    verdict_policy='original-isa'
                    point_only=True
                elif reference or policy == 'native':
                    # Trust the native model's own eligibility and backend
                    # witness checks. Missing auxiliary primitive ranges do
                    # not veto a native directional verdict.
                    relation={'baseline_better':'left_better','candidate_better':'right_better'}.get(
                        evidence['result'], evidence['result'])
                    bounds=None
                else:
                    bounds=self.bounds[layer].analyze(evidence)
                    relation=decide(evidence,bounds,self.config.get('numeric_resolution',1e-9))
                    verdict_policy='interval-gated-ttgir'
                    point_only=False
            result={'layer':layer,'relation':relation,'reference_point_only':point_only,
                    'verdict_policy':verdict_policy,'execution_status':'completed','analysis_source':analysis_source,'explicit_budget_seconds':budget,'bounds':bounds,
                    'local_gap':local_gap(bounds) if bounds else None,'evidence':evidence,
                    'opened_files':sorted(opened),'analysis_seconds':time.monotonic()-start,'cache_hit':False}
        except (TimeoutError,AnalysisTimeout) as exc:
            # A failed raw analysis is shared across suite modes, and its model
            # instance is discarded so partially built caches cannot contaminate
            # a later case. ISA remains unlimited unless explicitly configured.
            if not hasattr(self,'analysis_failures'):self.analysis_failures={}
            self.analysis_failures[raw_key]=str(exc)
            self.models[layer]=type(self.models[layer])(self.bounds[layer].calibration)
            result={'layer':layer,'relation':'insufficient_evidence','reference_point_only':point_only,
                    'verdict_policy':verdict_policy,
                    'execution_status':'timed_out','explicit_budget_seconds':budget,'reason':str(exc),'error_type':'TimeoutError',
                    'opened_files':sorted(opened),'bounds':None,'analysis_seconds':time.monotonic()-start,
                    'cache_hit':False}
        except Exception as exc:
            result={'layer':layer,'relation':'insufficient_evidence','reference_point_only':point_only,
                    'verdict_policy':verdict_policy,
                    'execution_status':'failed','reason':str(exc),'error_type':type(exc).__name__,
                    'traceback':traceback.format_exc(),'opened_files':sorted(opened),'bounds':None,
                    'analysis_seconds':time.monotonic()-start,'cache_hit':False}
        self.cache[key]=result
        return result

    def _select_independent(self, request, mode=None):
        from .selection import select
        validate_independent_request(request)
        start=time.monotonic()
        mode=self.config.get('mode','mix') if mode is None else mode
        result=select(request,lambda candidate,layer:self._score_candidate(request,candidate,layer),
                      mode,self.config.get('numeric_resolution',1e-9))
        effective=dict(self.config,selection_strategy='independent-score',mode=mode)
        result.update(code_hash=self.code_hash,config_hash=self.config_hash,
                      effective_prediction_config=effective,effective_config_hash=identity(effective),
                      calibration_hashes=self.calibration_files,analysis_seconds=time.monotonic()-start)
        return result

    def score_candidate(self, request, candidate, layer):
        """Public timing-free scoring API; apply the same firewall as predict.

        Selection validates once and calls the private implementation, avoiding
        a repeated whole-pool validation for each of its k candidates.
        """
        from .inputs import InputError
        validate_independent_request(request)
        if candidate not in request['candidates']:
            raise InputError('Scored candidate is not part of the declared request')
        return self._score_candidate(request,candidate,layer)

    def _score_candidate(self, request, candidate, layer):
        """Guarded implementation; cache identity has no pool/opponent."""
        from .scoring import score_plan, Unscorable
        from .inputs import _walk
        import copy
        if layer not in ('ttgir','isa'):raise ValueError('Unknown inference layer')
        start=time.monotonic();opened=set()
        self._notify_score_event('score_requested',candidate['id'],layer)
        budget=self.config.get('analysis_timeouts_by_layer',{}).get(layer,self.config.get('analysis_timeout_seconds'))
        base={'layer':layer,'score':None,'status':'unscorable','execution_status':'completed',
              'explicit_budget_seconds':budget,'cache_hit':False,
              'analysis_invoked':False,'analysis_source':'candidate-input-validation'}
        try:
            spec=candidate['layers'].get(layer)
            if not spec or spec.get('error'):raise Unscorable('Missing prepared '+layer+' layer: '+str((spec or {}).get('error','')), 'missing_layer')
            contract={str(Path(p).resolve()):h for p,h in request.get('read_contract',{}).get(layer,{}).items()}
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
            with read_guard(contract) as opened:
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
            files|={str(p) for p in (ROOT/'src/cost_model_mix').rglob('*') if p.is_file() and p.suffix in ('.py','.pyc')}
            model=self.models[layer]
            self._notify_score_event('analysis_started',candidate['id'],layer)
            with read_guard(files) as analysis_opened:
                base.update(analysis_invoked=True,analysis_source='single-candidate-model')
                with analysis_budget(budget):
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
        base.update(opened_files=sorted(opened),analysis_seconds=time.monotonic()-start)
        self._notify_score_event('score_completed',candidate['id'],layer,status=base['status'],
                                 execution_status=base['execution_status'],reason_code=base.get('reason_code'))
        if 'key' in locals():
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
        return self.score_model_conditions.get(layer,{'available':False})

    def _reset_score_model(self,layer,diagnostic):
        """Do not let a cancelled/failed model contaminate later candidates."""
        model=self.models.get(layer)
        try:
            if model is None:raise RuntimeError('The previous model could not be reconstructed')
            kwargs={}
            if isinstance(model,TTGIRDifferentialModel):
                kwargs={'backend_scenario':model.backend_scenario,'assess_backend':model.assess_backend}
            self.models[layer]=type(model)(self.bounds[layer].calibration,**kwargs)
        except Exception as exc:
            self.models[layer]=None
            diagnostic['model_reset_error']=str(exc)

    def predict(self,request,mode=None,selection_strategy=None):
        strategy=resolve_strategy(self.config,selection_strategy)
        if strategy == 'independent-score':
            return self._select_independent(request, mode)
        if strategy != 'pairwise':raise ValueError('Unknown selection_strategy')
        validate_request(request, verify_hashes=False)
        mode=mode or self.config.get('mode','mix')
        if mode not in ('mix','ttgir-only','isa-only','reference-ttgir','reference-isa'):raise ValueError('Unknown prediction mode')
        start=time.monotonic();relations=[];calls={'ttgir':0,'isa':0};candidates=request['candidates']
        for a,b in combinations(candidates,2):
            traces=[]
            if mode in ('isa-only','reference-isa'):
                stage=self._layer(request,a,b,'isa',mode.startswith('reference'));calls['isa']+=1;traces.append(stage)
            else:
                stage=self._layer(request,a,b,'ttgir',mode.startswith('reference'));calls['ttgir']+=1;traces.append(stage)
                if mode=='mix' and stage['relation'] not in ('left_better','right_better'):
                    stage=self._layer(request,a,b,'isa');calls['isa']+=1;traces.append(stage)
                # Only directional TTGIR verdicts end Mix early. A native
                # indistinguishable result is not proof of backend equality.
            relation=stage['relation']
            if relation=='requires_isa':relation='insufficient_evidence'
            relations.append({'left':a['id'],'right':b['id'],'relation':relation,'decided_by':stage['layer'],'traces':traces})
        conflicts=cycles([c['id'] for c in candidates],relations)
        cycle_components=[]
        if conflicts:
            for r in relations:
                if any(r['left'] in component and r['right'] in component for component in conflicts):
                    a=next(c for c in candidates if c['id']==r['left']);b=next(c for c in candidates if c['id']==r['right'])
                    reviewed=self._layer(request,a,b,'isa');calls['isa']+=1;r['traces'].append(reviewed)
                    r.update(relation=reviewed['relation'],decided_by='isa_cycle_review')
            cycle_components=cycles([c['id'] for c in candidates],relations)
            for component in cycle_components:
                for r in relations:
                    if r['left'] in component and r['right'] in component:r['relation']='conflict'
        graph=derive([c['id'] for c in candidates],relations)
        # Preserve the reviewed SCC even after its directional edges are
        # relabeled as explicit conflicts.
        if cycle_components:
            graph['conflicts']=cycle_components
        return dict(graph,schema='mix-prediction.v1',selection_strategy='pairwise',request_id=request['id'],request_hash=identity(request),mode=mode,
                    pairwise_relations=relations,comparison_count=len(relations),candidate_count=len(candidates),calls=calls,
                    code_hash=self.code_hash,config_hash=self.config_hash,bound_policy_hash=self.bound_policy_hash,
                    calibration_hashes=self.calibration_files,analysis_seconds=time.monotonic()-start)

def predict(request,config,mode=None,selection_strategy=None):return Predictor(config).predict(request,mode,selection_strategy)
