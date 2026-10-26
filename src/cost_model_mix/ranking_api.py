"""Opt-in Q18 predictor; the concurrently frozen legacy API is left unchanged.

Use RankingPredictor for the new native-ranking policy. strict-complete is an
explicit diagnostic alternative. Pairwise selection always delegates to the
unchanged Predictor; original ISA snapshots and prices are never patched.
"""
import time
from pathlib import Path

from .api import Predictor, ROOT
from .budget import analysis_budget, AnalysisTimeout
from .inputs import InputError, read_guard
from .storage import read_json, digest, identity

POLICIES = ('native-ranking', 'strict-complete')


class RankingPredictor(Predictor):
    def __init__(self, config, **kwargs):
        config = dict(config)
        policy = config.pop('independent_score_policy', 'native-ranking')
        if policy not in POLICIES:
            raise ValueError('independent_score_policy must be native-ranking or strict-complete')
        super().__init__(config, **kwargs)
        self.independent_score_policy = policy
        self.config['independent_score_policy'] = policy
        self.config_hash = identity(self.config)

    def _score_model_conditions(self, layer):
        result = dict(super()._score_model_conditions(layer))
        result['independent_score_policy'] = self.independent_score_policy
        result['ranking_version'] = 'native-ranking.v1'
        return result

    def _score_candidate(self, request, candidate, layer):
        if self.independent_score_policy == 'strict-complete':
            return super()._score_candidate(request, candidate, layer)
        return self._native_score_candidate(request, candidate, layer)

    def _native_score_candidate(self, request, candidate, layer):
        """Guarded implementation; cache identity has no pool/opponent."""
        from .ranking_scoring import score_plan
        from .scoring import Unscorable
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


def main():
    """Explicit new entrypoint while the legacy module stays snapshot-stable."""
    import argparse
    import json
    from .storage import write_json
    parser = argparse.ArgumentParser(description='Q18 native-ranking predictor (no GPU/timing inputs)')
    parser.add_argument('--config', required=True)
    parser.add_argument('--request', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('mix', 'isa-only', 'ttgir-only'))
    parser.add_argument('--policy', choices=POLICIES)
    args = parser.parse_args()
    output = Path(args.output)
    if output.exists():
        parser.error('immutable prediction output already exists')
    config = dict(read_json(args.config)['prediction'])
    config['selection_strategy'] = 'independent-score'
    if args.policy:
        config['independent_score_policy'] = args.policy
    predictor = RankingPredictor(config)
    result = predictor.predict(read_json(args.request), args.mode, 'independent-score')
    write_json(output, result)
    print(json.dumps({k: result[k] for k in ('selected_candidate', 'selection_layer', 'calls', 'analysis_seconds')}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
