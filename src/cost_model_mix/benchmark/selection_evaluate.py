"""Independent whole-pool selection quality; never imported by prediction.

The source-defined measured point ratios are reconstructed only inside one
frozen measurement-protocol group. Missing/disconnected or contradictory
measurements stay missing truth, rather than becoming fabricated timings.
"""
from collections import defaultdict
from pathlib import Path
import math
import statistics
import hashlib
import json
import re
from .truth import truth_for
from ..storage import read_json, write_json, digest, identity


def read_bound_json(path,expected=None):
    """Bind the bytes actually parsed, not a separate racy file read."""
    raw=Path(path).read_bytes();actual=hashlib.sha256(raw).hexdigest()
    if expected is not None and actual!=expected:raise ValueError('Frozen JSON input changed: '+str(path))
    return json.loads(raw),actual


def calibration_identity(prediction):
    """Same binding in full and compact evidence, never a fitted conversion."""
    hashes=prediction.get('calibration_hashes')
    compact=prediction.get('calibration_identity')
    if hashes:
        actual=identity(hashes)
        if compact is not None and compact!=actual:
            raise ValueError('Conflicting full/compact calibration identities')
        return actual
    if isinstance(compact,str) and re.fullmatch(r'[0-9a-f]{64}',compact) and compact!=identity({}):
        return compact
    return None


BASELINE_ROLES = {'pairwise-mix':'mix','pairwise-isa-only':'isa-only'}
ROLE_MODES = {'mix':{'mix'}, 'isa-only':{'isa-only','reference-isa'}}


def baseline_preflight(pool, config, strict=True):
    """Reject wrong-pool/wrong-mode references BEFORE a long quality run.

    No model is imported. Both approved baseline roles are needed to certify
    the relative target, even if the caller chooses different directory names.
    """
    sources=config.get('pairwise_baselines',{})
    roles=dict(BASELINE_ROLES,**config.get('pairwise_baseline_roles',{}))
    invalid_roles={name:role for name,role in roles.items() if name in sources and role not in ROLE_MODES}
    if invalid_roles:raise ValueError('Unsupported pairwise baseline role: '+repr(invalid_roles))
    hashes={};missing=[];present_roles={roles[name] for name in sources if name in roles}
    absent_roles=sorted(set(ROLE_MODES)-present_roles)
    if strict and absent_roles:raise ValueError('Both old Mix and original ISA-only baseline roles are required: '+repr(absent_roles))
    for group in pool['groups']:
        if group['status']!='ready':continue
        request,_=read_bound_json(group['request'],group['request_sha256']);request_hash=identity(request)
        nodes={c['id'] for c in request['candidates']}
        for name,directory in sources.items():
            path=Path(directory)/(group['id']+'.json')
            if not path.exists():
                missing.append({'model':name,'group_id':group['id'],'path':str(path)})
                continue
            prediction,prediction_hash=read_bound_json(path)
            if prediction.get('request_hash')!=request_hash:
                raise ValueError('Baseline/request mismatch before prediction: '+str(path))
            if prediction.get('selection_strategy','pairwise')!='pairwise':
                raise ValueError('Pairwise baseline points at an independent-score result: '+str(path))
            if name in roles and prediction.get('mode') not in ROLE_MODES[roles[name]]:
                raise ValueError('Baseline role/mode mismatch: '+str(path))
            if not set(prediction.get('best_candidate_set',[]))<=nodes:
                raise ValueError('Unknown candidate in baseline: '+str(path))
            hashes[str(path.resolve())]=prediction_hash
    if strict and missing:raise ValueError('Missing baseline predictions before long run: '+repr(missing[:3]))
    return {'hashes':hashes,'roles':roles,'missing_predictions':missing,
            'missing_required_roles':absent_roles,'complete':not missing and not absent_roles}


def measured_costs(group, truth):
    ids = group['candidate_ids']
    edges = []
    evidence = []
    for record in group['comparisons']:
        variants = record['variant_ids']
        if any(variants[s] not in ids for s in ('baseline','candidate')):
            continue
        t = truth(record)
        ratio = t.get('median_ratio_baseline_over_candidate')
        if ratio is None and t.get('median_improvement_percent') is not None:
            ratio = 1 + t['median_improvement_percent']/100
        if ratio is None or not math.isfinite(ratio) or ratio <= 0:
            raise ValueError('missing positive source point estimate')
        edges.append((ids[variants['baseline']],ids[variants['candidate']],ratio))
        evidence.append({'source_id':record['source_id'],'truth':t})
    nodes = set(ids.values())
    if not nodes:
        raise ValueError('empty candidate set')
    costs = {min(nodes):1.}
    changed = True
    while changed:
        changed = False
        for a,b,ratio in edges:
            if a in costs and b not in costs:
                costs[b] = costs[a]/ratio;changed=True
            elif b in costs and a not in costs:
                costs[a] = costs[b]*ratio;changed=True
    if costs.keys() != nodes:
        raise ValueError('incomplete candidate timing identity/connectedness')
    if any(not math.isfinite(v) or v<=0 for v in costs.values()):
        raise ValueError('nonfinite measured relative costs')
    for a,b,ratio in edges:
        if not math.isclose(costs[a]/costs[b],ratio,rel_tol=1e-8,abs_tol=1e-12):
            raise ValueError('inconsistent same-protocol measured point ratios')
    return costs,evidence


def _summary(rows):
    if not rows:
        return {'groups':0,'macro_success_rate':None,'micro_success_rate':None,'macro_strict_hit_rate':None,
                'macro_return_rate':None,'candidate_judged_rate':None,'regret':{},'per_operator':{}}
    ops = defaultdict(list)
    for row in rows:ops[row['operator']].append(row)
    per = {}
    for op,items in sorted(ops.items()):
        per[op] = {'groups':len(items),'success_rate':statistics.mean(x['success'] for x in items),
                   'strict_hit_rate':statistics.mean(x['strict_hit'] for x in items),
                   'return_rate':statistics.mean(x['selected_candidate'] is not None for x in items)}
    regrets=sorted(row['regret'] for row in rows if row['regret'] is not None)
    return {'groups':len(rows),'macro_success_rate':statistics.mean(v['success_rate'] for v in per.values()),
            'micro_success_rate':statistics.mean(r['success'] for r in rows),
            'macro_strict_hit_rate':statistics.mean(v['strict_hit_rate'] for v in per.values()),
            'macro_return_rate':statistics.mean(v['return_rate'] for v in per.values()),
            'candidate_judged_rate':statistics.mean(r['candidate_judged_rate'] for r in rows),
            'regret':{'returned_groups':len(regrets),'mean':statistics.mean(regrets) if regrets else None,
                      'p95':regrets[min(len(regrets)-1,math.ceil(.95*len(regrets))-1)] if regrets else None,
                      'worst':max(regrets) if regrets else None,
                      'no_selection_is_not_zero_regret':True},'per_operator':per,
            'analysis_seconds_total':sum(r['analysis_seconds'] for r in rows),
            'calls':{l:sum(r['calls'].get(l,0) for r in rows) for l in ('ttgir','isa')}}


def evaluate(pool_path,prediction_dir,output,config):
    output=Path(output)
    if output.exists():raise ValueError('Immutable selection evaluation output already exists')
    pool,pool_hash=read_bound_json(pool_path);prediction_dir=Path(prediction_dir)
    sources={p.name:p for p in prediction_dir.iterdir() if p.is_dir()}
    for name,path in config.get('pairwise_baselines',{}).items():
        if name in sources:raise ValueError('Duplicate model/baseline name')
        sources[name]=Path(path)
    if not sources:raise ValueError('No predictions found')
    baseline_proof=baseline_preflight(pool,config,strict=False)
    rows=[];missing_truth=[];truth_cache={};missing_predictions=defaultdict(int)
    integrity_checks={};execution_incomplete=defaultdict(int)
    roots={r['scope_key'] for r in pool['roots']}
    def truth(record):
        key=identity([record['source_id'],record['timing_source_hashes'],record['validation']])
        for path,expected in record['timing_source_hashes'].items():
            if path not in integrity_checks:
                if digest(path)!=expected:raise RuntimeError('Frozen timing source changed: '+path)
                integrity_checks[path]=expected
            elif integrity_checks[path]!=expected:raise RuntimeError('Conflicting timing source hashes: '+path)
        if key not in truth_cache:truth_cache[key]=truth_for(record,dict(config,relative_tolerance=config.get('relative_tolerance',.03)))
        return truth_cache[key]
    prediction_hashes={}
    for group in pool['groups']:
        if group['status']!='ready':continue
        request,_=read_bound_json(group['request'],group['request_sha256']);nodes={c['id'] for c in request['candidates']}
        stable={c['id']:c['layout_identity'] for c in request['candidates']}
        try:costs,evidence=measured_costs(group,truth)
        except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:
            missing_truth.append({'group_id':group['id'],'reason':str(exc)});continue
        best=min(costs.values())
        for name,directory in sources.items():
            path=directory/(group['id']+'.json');prediction=None
            if path.exists():
                prediction,ph=read_bound_json(path);prediction_hashes[str(path)]=ph
                if prediction.get('request_hash')!=identity(request):raise ValueError('Prediction/request mismatch: '+str(path))
            else:missing_predictions[name]+=1
            p=prediction or {}
            if prediction is None:
                selected=None;unknown=set(nodes)
            elif p.get('selection_strategy')=='independent-score':
                selected=p.get('selected_candidate');unknown=set(p.get('unjudged_layouts',{}))
                if not unknown<=nodes:raise ValueError('Unknown unjudged candidate')
                if selected is not None and (selected not in p.get('best_candidate_set',[]) or selected in unknown):
                    raise ValueError('Selected candidate is not in the judged best set')
                execution_incomplete[name]+=sum(row.get('execution_status') in ('timed_out','failed')
                    for layer in p.get('candidate_scores',{}).values() for row in layer.values())
            else:
                if name not in config.get('pairwise_baselines',{}):
                    raise ValueError('Non-independent prediction in independent prediction directory: '+str(path))
                best_set=p.get('best_candidate_set',[])
                if not set(best_set)<=nodes:raise ValueError('Unknown baseline candidate')
                selected=min(best_set,key=lambda cid:(stable[cid],cid)) if best_set else None
                unknown={c for pair in p.get('unresolved_pairs',[]) for c in (pair['left'],pair['right'])}
            if selected is not None and selected not in nodes:raise ValueError('Unknown selected candidate')
            if prediction is not None and name in config.get('pairwise_baselines',{}):
                # Same calibration is a prerequisite, not a fitted conversion.
                primary_path=sources.get('mix',Path('/nonexistent'))/(group['id']+'.json')
                if primary_path.is_file():
                    primary_prediction=read_json(primary_path)
                    baseline_identity=calibration_identity(p)
                    if baseline_identity is None or baseline_identity!=calibration_identity(primary_prediction):
                        raise ValueError('Baseline/current calibration identity mismatch: '+str(path))
                execution_incomplete[name]+=sum(bool(r.get('traces')) and r['traces'][-1].get('execution_status') in ('timed_out','failed')
                    for r in p.get('pairwise_relations',[]))
            regret=max(0.,costs[selected]/best-1) if selected is not None else None
            judged=nodes-unknown
            subset_best=min((costs[c] for c in judged),default=None)
            rows.append({'group_id':group['id'],'operator':group['operator'],'scope_key':group['scope_key'],
                         'main_scope':group['scope_key'] in roots,'model':name,
                         'selection_strategy':p.get('selection_strategy','pairwise'),'selected_candidate':selected,
                         'success':regret is not None and regret<=config.get('relative_tolerance',.03)+1e-12,
                         'strict_hit':regret is not None and regret<=1e-12,'regret':regret,
                         'within_judged_subset_regret':max(0.,costs[selected]/subset_best-1) if selected is not None and selected in judged and subset_best else None,
                         'candidate_judged_rate':len(judged)/len(nodes),
                         'measured_relative_costs':costs,'truth_evidence':evidence,
                         'analysis_seconds':p.get('analysis_seconds',0.),'calls':p.get('calls',{}),
                         'missing_prediction':prediction is None})
    models={name:_summary([r for r in rows if r['model']==name and r['main_scope']]) for name in sources}
    extensions={name:_summary([r for r in rows if r['model']==name and not r['main_scope']]) for name in sources}
    primary=models.get('mix',{})
    rate=primary.get('macro_success_rate')
    threshold=config.get('macro_selection_success_target',.9)
    absolute=rate is not None and rate>=threshold
    comparisons={}
    for name in config.get('pairwise_baselines',{}):
        ref=models[name].get('macro_success_rate')
        comparisons[name]={'baseline':ref,'delta':rate-ref if rate is not None and ref is not None else None,
                           'not_degraded':rate is not None and ref is not None and rate>=ref and missing_predictions[name]==0 and execution_incomplete[name]==0}
    truth_complete=not missing_truth
    target_met=(absolute and baseline_proof['complete'] and truth_complete and missing_predictions['mix']==0
                and all(v['not_degraded'] for v in comparisons.values()))
    metrics={'schema':'mix-selection-evaluation.v1','selection_strategy':'independent-score',
             'pool_sha256':pool_hash,'configuration':config,'models':models,'extensions':extensions,
             'absolute_target_met':absolute,'relative_to_pairwise':comparisons,'quality_targets_met':target_met,
             'missing_predictions':dict(missing_predictions),'truth_incomplete_groups':missing_truth,
             'required_baselines_complete':baseline_proof['complete'],
             'missing_baseline_roles':baseline_proof['missing_required_roles'],
             'truth_complete_for_ready_scope':truth_complete,
             'execution_incomplete_analyses':dict(execution_incomplete),
             'baseline_prediction_hashes':baseline_proof['hashes'],
             'timing_source_hashes':integrity_checks,
             'prediction_hashes':prediction_hashes,'data_preparation':{'ready_groups':sum(g['status']=='ready' for g in pool['groups']),
                    'truth_complete_groups':len({r['group_id'] for r in rows}),'roots':len(roots),
                    'ready_roots':sum(r.get('status')=='available' for r in pool['roots'])},
             'definitions':{'success':'selected measured source point cost <= 1.03 * full-pool best',
                 'no_selection':'counts as unsuccessful for every truth-complete group',
                 'macro':'equal-weight logical operators, then groups within each operator',
                 'truth_points':'same-protocol measured point ratios; normalized anchor, not invented absolute us',
                 'baselines':'old best set + frozen neutral layout-identity representative; original uncertainty retained',
                 'timing':'sequential suite may share caches; not independent compiler-time savings'}}
    end_contract={}
    for contract in (baseline_proof['hashes'],integrity_checks):
        for path,expected in contract.items():
            if path in end_contract and end_contract[path]!=expected:
                raise RuntimeError('Conflicting evaluation input identity: '+path)
            end_contract[path]=expected
    for path,expected in end_contract.items():
        if digest(path)!=expected:raise RuntimeError('Evaluation input changed during assessment: '+path)
    if digest(pool_path)!=pool_hash:raise RuntimeError('Pool changed during evaluation')
    for path,expected in prediction_hashes.items():
        if digest(path)!=expected:raise RuntimeError('Prediction changed during evaluation: '+path)
    output.mkdir(parents=True);write_json(output/'rows.json',rows);write_json(output/'metrics.json',metrics)
    return metrics
