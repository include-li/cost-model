"""Independent 3%-tolerance macro evaluation. No predictive imports."""
from collections import defaultdict, Counter
from contextlib import contextmanager
from functools import partial
from pathlib import Path
import itertools, math, statistics
from ..storage import digest, identity, read_json, write_json
from . import truth_adapters as adapters

@contextmanager
def repetitions(count):
    names=['independent_interval','paired_block_interval','independent_group_interval']
    saved={n:getattr(adapters,n) for n in names}
    for n,f in saved.items():setattr(adapters,n,partial(f,repetitions=count))
    try:yield
    finally:
        for n,f in saved.items():setattr(adapters,n,f)

def truth_for(record,config):
    for path,expected in record['timing_source_hashes'].items():
        if digest(path)!=expected:raise ValueError('Frozen timing source changed: '+path)
    with repetitions(config.get('bootstrap_repetitions',4000)):
        truth=adapters.truth_from_spec(record['validation'])
    ratio=truth.get('median_ratio_baseline_over_candidate')
    if ratio is None and truth.get('median_improvement_percent') is not None:ratio=1+truth['median_improvement_percent']/100
    if ratio is None or not math.isfinite(ratio) or ratio<=0:raise ValueError('No usable observed ratio for tolerance assessment')
    truth['relative_gap']=max(ratio,1/ratio)-1
    truth['main_direction_eligible']=truth.get('direction') in ('baseline_better','candidate_better') and truth['relative_gap']>config['relative_tolerance']
    truth['small_gap']=truth['relative_gap']<config['relative_tolerance']
    return truth

def evaluate(pool_path,prediction_dir,output,config):
    pool=read_json(pool_path);prediction_dir=Path(prediction_dir);modes=sorted(p.name for p in prediction_dir.iterdir() if p.is_dir())
    canonical_roots={r['scope_key'] for r in pool['roots']}
    extension_stats={mode:defaultdict(lambda:{'N':0,'P':0,'C':0}) for mode in modes}
    stats={mode:defaultdict(lambda:{'N':0,'P':0,'C':0}) for mode in modes};diagnostics={m:Counter() for m in modes}
    rows=[];best_rows={m:[] for m in modes};timings={m:[] for m in modes};truth_cache={}
    for group in pool['groups']:
        if group['status']!='ready':continue
        main_scope=group['scope_key'] in canonical_roots
        predictions={}
        for mode in modes:
            path=prediction_dir/mode/(group['id']+'.json')
            if path.exists():
                p=read_json(path)
                request=read_json(group['request'])
                if digest(group['request'])!=group['request_sha256']:raise ValueError('Frozen request changed')
                if p.get('request_hash')!=identity(request):raise ValueError('Prediction/request identity mismatch')
                nodes={c['id'] for c in request['candidates']}
                pairs=[frozenset((r['left'],r['right'])) for r in p.get('pairwise_relations',[])]
                if len(pairs)!=len(nodes)*(len(nodes)-1)//2 or len(set(pairs))!=len(pairs):
                    raise ValueError('Prediction omitted/duplicated pairwise comparisons')
                if any(len(pair)!=2 or not pair<=nodes for pair in pairs):raise ValueError('Unknown prediction candidate')
                if not set(p.get('best_candidate_set',[]))<=nodes:raise ValueError('Unknown best-set candidate')
                predictions[mode]=p;timings[mode].append(p.get('analysis_seconds',0))
            else:diagnostics[mode]['missing_prediction_groups']+=1
        known_pairs={};true_edges=[];all_truth_valid=True
        for record in group['comparisons']:
            vids=record['variant_ids'];ids=group['candidate_ids']
            if vids['baseline'] not in ids or vids['candidate'] not in ids:continue
            left,right=ids[vids['baseline']],ids[vids['candidate']]
            try:
                if record['source_id'] not in truth_cache:truth_cache[record['source_id']]=truth_for(record,config)
                truth=truth_cache[record['source_id']];error=None
            except (OSError,ValueError,KeyError,TypeError,IndexError) as exc:truth=None;error=str(exc);all_truth_valid=False
            pair=frozenset((left,right))
            if pair in known_pairs:continue # same measurement relation, not duplicate credit
            known_pairs[pair]=truth
            if truth and truth['main_direction_eligible']:
                better,worse=(left,right) if truth['direction']=='baseline_better' else (right,left)
                true_edges.append((better,worse))
            row={'group_id':group['id'],'operator':group['operator'],'scope_key':group['scope_key'],'source_id':record['source_id'],
                 'left':left,'right':right,'main_scope':main_scope,'truth':truth,'truth_error':error,'models':{}}
            for mode in modes:
                prediction=predictions.get(mode);relations=prediction.get('pairwise_relations',[]) if prediction else []
                rel=next((r for r in relations if {r['left'],r['right']}=={left,right}),None)
                direction=rel['relation'] if rel else 'insufficient_evidence'
                if rel and rel['left']!=left:direction={'left_better':'right_better','right_better':'left_better'}.get(direction,direction)
                clear=direction in ('left_better','right_better')
                correct=truth is not None and direction=={'baseline_better':'left_better','candidate_better':'right_better'}.get(truth['direction'])
                row['models'][mode]={'relation':direction,'correct':correct,'decided_by':rel.get('decided_by') if rel else None}
                diagnostics[mode]['all_evaluated_pairs']+=1;diagnostics[mode][direction]+=1
                if rel:
                    for trace in rel.get('traces',[]):
                        if trace.get('execution_status')=='timed_out':diagnostics[mode][trace['layer']+'_timed_out_traces']+=1
                        if trace.get('execution_status')=='failed':diagnostics[mode][trace['layer']+'_failed_traces']+=1
                        if trace.get('analysis_source')=='frozen-original-isa-cache':diagnostics[mode]['frozen_isa_cache_traces']+=1
                    traces=rel.get('traces',[])
                    if traces and traces[-1].get('execution_status') in ('timed_out','failed'):
                        diagnostics[mode]['final_execution_incomplete_pairs']+=1
                    diagnostics[mode]['ttgir_direct_pairs']+=int(rel['decided_by']=='ttgir' and mode=='mix')
                    diagnostics[mode]['isa_trigger_pairs']+=int(any(t.get('layer')=='isa' for t in rel.get('traces',[])))
                if not truth:diagnostics[mode]['truth_missing']+=1;continue
                if truth['small_gap']:
                    diagnostics[mode]['small_gap_pairs']+=1
                    diagnostics[mode]['small_gap_direction_outputs']+=int(clear)
                    diagnostics[mode]['small_gap_indistinguishable_outputs']+=int(direction=='indistinguishable')
                if truth['direction']=='indistinguishable' and clear:diagnostics[mode]['false_certainty_pairs']+=1
                if truth['main_direction_eligible']:
                    scope_stats=stats if main_scope else extension_stats
                    item=scope_stats[mode][group['operator']];item['N']+=1;item['P']+=int(clear);item['C']+=int(clear and correct)
            rows.append(row)
        # A sparse truth graph cannot establish strict best-set precision/recall.
        n=len(group['candidate_ids']);complete_truth=all_truth_valid and len(known_pairs)==n*(n-1)//2
        truth_best=set(group['candidate_ids'].values())-{b for a,b in true_edges}
        for mode,p in predictions.items():
            result=set(p['best_candidate_set'])
            if complete_truth:
                hit=bool(result&truth_best);precision=len(result&truth_best)/len(result) if result else 0.;recall=len(result&truth_best)/len(truth_best) if truth_best else 0.
                best_rows[mode].append({'operator':group['operator'],'group_id':group['id'],'main_scope':main_scope,'hit':float(hit),'precision':precision,'recall':recall,
                                        'strict_recall':float(truth_best<=result),'size':len(result),'truth_size':len(truth_best),
                                        'truth_definition':'nondominated in complete statistically-supported >tolerance direction graph'})
            else:diagnostics[mode]['best_set_truth_incomplete_groups']+=1
    metrics={}
    def macro_best(records,key):
        by=defaultdict(list)
        for r in records:
            if r.get('main_scope',True):by[r['operator']].append(r[key])
        return statistics.mean(statistics.mean(v) for v in by.values()) if by else None
    for mode in modes:
        per=[]
        for op,s in sorted(stats[mode].items()):
            per.append(dict(s,operator=op,accuracy=s['C']/s['P'] if s['P'] else 0.,coverage=s['P']/s['N']))
        accuracy=statistics.mean(r['accuracy'] for r in per) if per else None
        coverage=statistics.mean(r['coverage'] for r in per) if per else None
        n=sum(r['N'] for r in per);p=sum(r['P'] for r in per);c=sum(r['C'] for r in per)
        counts=dict(diagnostics[mode]);all_pairs=counts.get('all_evaluated_pairs',0)
        ext_rows=[dict(x,operator=op,accuracy=x['C']/x['P'] if x['P'] else 0.,coverage=x['P']/x['N']) for op,x in sorted(extension_stats[mode].items())]
        metrics[mode]={'extension_unmapped_metrics':{'per_operator':ext_rows,'macro_accuracy':statistics.mean(x['accuracy'] for x in ext_rows) if ext_rows else None,'macro_coverage':statistics.mean(x['coverage'] for x in ext_rows) if ext_rows else None},'macro_accuracy':accuracy,'macro_coverage':coverage,'per_operator':per,
                       'micro':{'N':n,'P':p,'C':c,'accuracy':c/p if p else 0.,'coverage':p/n if n else None},
                       'diagnostics':counts,'ttgir_direct_rate':counts.get('ttgir_direct_pairs',0)/all_pairs if all_pairs else None,
                       'isa_trigger_rate':counts.get('isa_trigger_pairs',0)/all_pairs if all_pairs else None,
                       'best_set':{k:macro_best(best_rows[mode],k) for k in ['hit','precision','recall','strict_recall','size']},
                       'best_set_evaluated_groups':len(best_rows[mode]),'analysis_seconds_total':sum(timings[mode]),
                       'quality_targets_met':accuracy is not None and accuracy>=config['macro_accuracy_target'] and coverage>=config['macro_coverage_target'] and counts.get('final_execution_incomplete_pairs',0)==0,
                       'execution_budget_incomplete':counts.get('final_execution_incomplete_pairs',0)>0,'point_reference_not_interval_acceptance':mode.startswith('reference-')}
    canonical_roots={r['scope_key'] for r in pool['roots']}
    ready_roots={g['scope_key'] for g in pool['groups'] if g['status']=='ready'} & canonical_roots
    unmapped_groups=[g['id'] for g in pool['groups'] if g['status']=='ready' and g['scope_key'] not in canonical_roots]
    baseline=metrics.get('isa-only',{})
    mixed=metrics.get('mix',{})
    relative={'comparison_scope':'same frozen canonical prepared groups and assessment protocol','baseline':'isa-only','accuracy_delta':None,'coverage_delta':None,'not_lower':False}
    if mixed.get('macro_accuracy') is not None and baseline.get('macro_accuracy') is not None:
        relative.update(accuracy_delta=mixed['macro_accuracy']-baseline['macro_accuracy'],coverage_delta=mixed['macro_coverage']-baseline['macro_coverage'])
        relative['not_lower']=relative['accuracy_delta']>=0 and relative['coverage_delta']>=0
    output=Path(output)
    if output.exists():raise ValueError('Immutable evaluation output exists')
    result={'schema':'mix-metrics.v2','relative_to_isa_only':relative,'complete_target_root_coverage':len(ready_roots)==len(canonical_roots),'configuration':config,'pool_sha256':digest(pool_path),'models':metrics,
            'data_preparation':{'ready_roots':len(ready_roots),'total_roots':len(pool['roots']),
                                'root_coverage':len(ready_roots)/len(pool['roots']),'unmapped_group_count':len(unmapped_groups),'unmapped_group_ids':unmapped_groups,'status_counts':pool['status_counts'],
                                'scope':pool['scope']},
            'quality_targets_met':mixed.get('quality_targets_met',False) and relative['not_lower'],
            'definitions':{'macro':'equal-weight mean of logical-operator C/P and P/N for N>0; P=0 gives accuracy=0',
                           'main_direction':'canonical-root groups: independent statistically clear direction AND point relative gap > evaluation tolerance; unmapped/extensions separately reported',
                           'model_coverage_is_not_data_coverage':True,'analysis_timing':'actual sequential-suite time with shared raw model-evidence caches; not independent cold-mode time, and not compiler-time savings','no_eligible_operators':None,
                           'best_set_thresholds_confirmed':config.get('best_set_thresholds_confirmed',False)}}
    write_json(Path(output)/'metrics.json',result);write_json(Path(output)/'rows.json',rows);write_json(Path(output)/'best_sets.json',best_rows)
    return result
