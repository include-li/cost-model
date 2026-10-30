#!/usr/bin/env python3
"""Compare immutable first-query runs and separately audit relationship quality."""
import argparse,json,statistics,math
from pathlib import Path
from collections import defaultdict
from cost_model_mix.storage import read_json,digest,write_json
from cost_model_mix.benchmark.relation_evaluate import audit_relations,layer_edges,reachability


def load_run(path):
    root=Path(path);out={}
    for row in read_json(root/'summary.json'):
        if row['status']!='completed':raise ValueError('Incomplete benchmark: '+str(path))
        out[row['group_id']]=(row,read_json(root/row['group_id']/'prediction.json'))
    return out


def truth(group):
    evidence=group['comparisons'][0]
    for path,h in evidence['timing_source_hashes'].items():
        if digest(path)!=h:raise ValueError('Changed measurement source: '+path)
    v=evidence['validation'];raw=read_json(v['source']);versions=raw[v['collection']][v['index']][v['sample_container']]
    samples={cid:row['samples_us'] for cid,row in versions.items() if cid in group['candidate_ids'].values()}
    return {cid:statistics.median(xs) for cid,xs in samples.items()},samples


def directed(prediction):
    return {(layer,a,b) for layer in ('ttgir','isa') for a,bs in reachability(layer_edges(prediction,layer)).items() for b in bs}


def quality(rows):
    byop=defaultdict(list)
    for row in rows:byop[row['operator']].append(row)
    per={op:{'near_optimal_success':statistics.mean(r['near_optimal_success'] for r in rs),
                'return_rate':statistics.mean(r['returned'] for r in rs)} for op,rs in byop.items()}
    regrets=sorted(r['selected_regret'] for r in rows if r['selected_regret'] is not None)
    return {'macro_near_optimal_success':statistics.mean(r['near_optimal_success'] for r in per.values()),
        'macro_return_rate':statistics.mean(r['return_rate'] for r in per.values()),'per_operator':per,
        'p95_regret':regrets[max(0,math.ceil(.95*len(regrets))-1)] if regrets else None,
        'max_regret':max(regrets) if regrets else None}


def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline',action='append',required=True);p.add_argument('--optimized',required=True)
    p.add_argument('--pool',action='append',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    before={}
    for path in a.baseline:before.update(load_run(path))
    after=load_run(a.optimized);rows=[];quality_rows={'baseline':[],'optimized':[]}
    for pool_path in a.pool:
        pool=read_json(pool_path)
        for g in pool['groups']:
            if g['status']!='ready':continue
            gid=g['id'];bt,b=before[gid];nt,n=after[gid];costs,samples=truth(g)
            audits={name:dict(audit_relations(pred,costs,samples),operator=g['operator']) for name,pred in [('baseline',b),('optimized',n)]}
            for key in audits:quality_rows[key].append(audits[key])
            changed=[];common=0;newly_scored=[]
            for layer,old in b['candidate_scores'].items():
                for cid,score in old.items():
                    new=n['candidate_scores'].get(layer,{}).get(cid,{})
                    if score.get('status')=='scored' and new.get('status')=='scored':
                        common+=1
                        if any(score.get(k)!=new.get(k) for k in ('score','comparability_key','witness_scores')):changed.append([layer,cid])
                    elif score.get('status')!='scored' and new.get('status')=='scored':newly_scored.append([layer,cid,score.get('reason_code')])
            old_edges=directed(b);new_edges=directed(n)
            reversed_edges=[e for e in old_edges if (e[0],e[2],e[1]) in new_edges]
            rows.append({'group_id':gid,'operator':g['operator'],'workload':g.get('workload_id'),
                'candidate_count':n['candidate_count'],'baseline_seconds':bt['end_to_end_seconds'],
                'optimized_seconds':nt['end_to_end_seconds'],'speedup':bt['end_to_end_seconds']/nt['end_to_end_seconds'],
                'selected_unchanged':b['selected_candidate']==n['selected_candidate'],'common_scored_layers':common,
                'changed_common_scores':changed,'newly_scored_layers':newly_scored,
                'reversed_previous_layer_relations':reversed_edges,
                'baseline':audits['baseline'],'optimized':audits['optimized']})
    bq,nq=(quality(quality_rows[key]) for key in ('baseline','optimized'))
    gates={'no_selection_success_loss':nq['macro_near_optimal_success']>=bq['macro_near_optimal_success'],
        'full_return_rate':nq['macro_return_rate']==1,
        'no_p95_regret_increase':nq['p95_regret']<=bq['p95_regret']+1e-12,
        'no_max_regret_increase':nq['max_regret']<=bq['max_regret']+1e-12,
        'common_numeric_scores_exact':not any(r['changed_common_scores'] for r in rows),
        'no_previous_relation_reversal':not any(r['reversed_previous_layer_relations'] for r in rows)}
    report={'schema':'mix-first-selection-latency-audit.v1','groups':rows,'baseline_quality':bq,'optimized_quality':nq,
        'gates':gates,'geomean_speedup':math.exp(statistics.mean(math.log(r['speedup']) for r in rows)),
        'relation_numerical_acceptance_thresholds_not_silently_invented':True,
        'no_GPU_timing_or_compilation_in_latency_scope':True}
    write_json(a.output,report)
    print(json.dumps({k:v for k,v in report.items() if k not in ('groups',)}))
    if not all(gates.values()):raise SystemExit(2)

if __name__=='__main__':main()
