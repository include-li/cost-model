"""Independent prediction API. This module never imports benchmark code."""
from itertools import combinations
from pathlib import Path
import time, traceback
# The copied ISA parser lazily imports trusted stdlib modules from guarded code.
# Preload them so the firewall cannot turn a denied import into a false parse.
import difflib, posixpath, struct
import importlib
from .storage import read_json, digest, identity
from .inputs import validate_request, read_guard, case_for
from .bounds import BoundRegistry, decide, local_gap
from .ranking import cycles, derive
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
    def __init__(self,config,model_factories=None):
        if set(config)-{'calibration_root','bound_contracts','candidate_limit','mode','numeric_resolution','analysis_timeout_seconds','analysis_timeouts_by_layer','isa_evidence_cache','ttgir_verdict_policy'}:
            raise ValueError('Unknown prediction configuration (evaluation policy must remain separate)')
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

    def predict(self,request,mode=None):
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
        return dict(graph,schema='mix-prediction.v1',request_id=request['id'],request_hash=identity(request),mode=mode,
                    pairwise_relations=relations,comparison_count=len(relations),candidate_count=len(candidates),calls=calls,
                    code_hash=self.code_hash,config_hash=self.config_hash,bound_policy_hash=self.bound_policy_hash,
                    calibration_hashes=self.calibration_files,analysis_seconds=time.monotonic()-start)

def predict(request,config,mode=None):return Predictor(config).predict(request,mode)
