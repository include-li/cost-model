#!/usr/bin/env python3
"""Same-pool quality gates against the immutable saved native Mix run."""
import argparse,json
from pathlib import Path
from cost_model_mix.storage import read_json,write_json


def main():
    p=argparse.ArgumentParser();p.add_argument('--metrics',required=True);p.add_argument('--output',required=True)
    p.add_argument('--baseline',default='predictions/hard81-native-ranking-v1/evaluation/metrics.json');a=p.parse_args()
    old=read_json(a.baseline);new=read_json(a.metrics);b=old['models']['mix'];n=new['models']['mix']
    gates={'same_pool':old['pool_sha256']==new['pool_sha256'],'same_main_group_count':b['groups']==n['groups'],
        'relative_success_floor':n['macro_success_rate']+1e-12>=.95*b['macro_success_rate'],
        'full_return_rate':n['macro_return_rate']==1,
        'no_p95_regret_increase':n['regret']['p95']<=b['regret']['p95']+1e-12,
        'no_worst_regret_increase':n['regret']['worst']<=b['regret']['worst']+1e-12,
        'truth_complete':new['truth_complete_for_ready_scope']}
    degraded={op:{'baseline':v['success_rate'],'new':n['per_operator'].get(op,{}).get('success_rate')}
        for op,v in b['per_operator'].items() if n['per_operator'].get(op,{}).get('success_rate',-1)<v['success_rate']}
    report={'schema':'mix-latency-hard81-quality.v1','baseline':{k:b[k] for k in ('groups','macro_success_rate','macro_return_rate','regret')},
        'optimized':{k:n[k] for k in ('groups','macro_success_rate','macro_return_rate','regret')},'gates':gates,
        'strict_no_success_loss':n['macro_success_rate']+1e-12>=b['macro_success_rate'],'per_operator_success_degradations':degraded,
        'original_90_percent_target_met':n['macro_success_rate']>=.9,
        'baseline_metrics':str(Path(a.baseline).resolve()),'optimized_metrics':str(Path(a.metrics).resolve())}
    write_json(a.output,report);print(json.dumps(report))
    if not all(gates.values()):raise SystemExit(2)

if __name__=='__main__':main()
