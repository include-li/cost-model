#!/usr/bin/env python3
"""Frozen serial quality suite with a persistent, timing-blind Predictor.

This shares keyed parse/score caches across protocol groups; it does not reuse
old-code predictions or operator labels. Errors retain their actual states and
never prevent collecting later groups. No concurrent GPU work is performed.
"""
import argparse
import json
from contextlib import redirect_stdout,redirect_stderr
from pathlib import Path
import shutil
import time
import traceback
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json,write_json,digest
from cost_model_mix.benchmark.selection_evaluate import evaluate,baseline_preflight,read_bound_json
from cost_model_mix.configuration import validate_modes

ROOT=Path(__file__).resolve().parents[1]


def run(config_path,pool_path,output):
    output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable output already exists')
    config,config_hash=read_bound_json(config_path);pool,pool_hash=read_bound_json(pool_path)
    if config['prediction'].get('selection_strategy')!='independent-score':raise ValueError('Explicit independent-score config required')
    config['suite']['modes']=validate_modes(config['suite']['modes'],'independent-score')
    baseline_proof=baseline_preflight(pool,config['evaluation'])
    output.mkdir(parents=True)
    write_json(output/'config.json',config)
    shutil.copytree(ROOT/'src',output/'code'/'src',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(__file__,output/'code'/'run_independent_serial.py')
    freeze={str(p):digest(p) for p in (ROOT/'src').rglob('*.py')}
    freeze[str(Path(__file__).resolve())]=digest(__file__)
    freeze.update(baseline_proof['hashes'])
    freeze.update({str(p):digest(p) for p in (ROOT/'data/prepared/reference').rglob('*') if p.is_file()})
    freeze[str(Path(config_path).resolve())]=config_hash;freeze[str(Path(pool_path).resolve())]=pool_hash
    for g in pool['groups']:
        if g['status']!='ready':continue
        request,_=read_bound_json(g['request'],g['request_sha256'])
        freeze[g['request']]=g['request_sha256']
        for contract in request['read_contract'].values():
            for path,h in contract.items():
                if path in freeze and freeze[path]!=h:raise ValueError('Inconsistent input identity')
                freeze[path]=h
    for p in Path(config['prediction']['calibration_root']).rglob('*.csv'):freeze[str(p)]=digest(p)
    bounds=Path(config['prediction']['bound_contracts'])
    if not bounds.is_absolute():bounds=ROOT/bounds
    freeze[str(bounds)]=digest(bounds)
    contracts=read_json(bounds)
    for row in contracts.get('contracts',{}).values():freeze[row['evidence_file']]=digest(row['evidence_file'])
    raw=contracts.get('raw_domain_manifest')
    if raw:
        freeze[raw['path']]=digest(raw['path']);freeze[raw['source_map']]=digest(raw['source_map'])
        for row in read_json(raw['path'])['records']:freeze[row['source_file']]=row['source_sha256']
    if any(not Path(p).is_file() or digest(p)!=h for p,h in freeze.items()):raise ValueError('Input drift before run')
    manifest={'schema':'mix-run.v1','pool':str(Path(pool_path).resolve()),'pool_sha256':pool_hash,
        'configuration':config,'selection_strategy':'independent-score','status':'running',
        'execution_model':'persistent serial predictor; keyed cache reuse; no independent cold-mode time claim',
        'code_and_asset_hashes':freeze,'modes':config['suite']['modes']}
    write_json(output/'run_manifest.json',manifest)
    def observe(event):
        print('score_event='+json.dumps(dict(event,wall_clock=time.strftime('%Y-%m-%dT%H:%M:%S%z')),sort_keys=True),flush=True)
    predictor=Predictor(config['prediction'],score_observer=observe);statuses=[]
    for g in pool['groups']:
        if g['status']!='ready':continue
        start=time.monotonic();status={'group_id':g['id'],'modes':{},'exit_code':0}
        request,_=read_bound_json(g['request'],g['request_sha256']);log=output/'logs'/(g['id']+'.log');log.parent.mkdir(exist_ok=True)
        with log.open('w') as f,redirect_stdout(f),redirect_stderr(f):
            for mode in config['suite']['modes']:
                try:
                    p=predictor.predict(request,mode,'independent-score')
                    write_json(output/'predictions'/mode/(g['id']+'.json'),p)
                    status['modes'][mode]={'exit_code':0,'calls':p['calls'],'selected':p['selected_candidate']}
                except Exception:
                    traceback.print_exc();status['modes'][mode]={'exit_code':1};status['exit_code']=1
        status['elapsed_seconds']=time.monotonic()-start;statuses.append(status)
        write_json(output/'statuses.json',statuses)
        print('group='+g['id']+' exit_code='+str(status['exit_code'])+' elapsed='+str(round(status['elapsed_seconds'],3)),flush=True)
    changed=[p for p,h in freeze.items() if not Path(p).is_file() or digest(p)!=h]
    manifest.update(status='failed_input_mutation' if changed else 'finished',mutated_files=changed,
        prediction_hashes={str(p):digest(p) for p in (output/'predictions').rglob('*.json')},
        statuses_path=str(output/'statuses.json'))
    write_json(output/'run_manifest.json',manifest)
    if changed:raise ValueError('Frozen inputs mutated during run')
    evaluation=output/'evaluation'
    metrics=evaluate(pool_path,output/'predictions',evaluation,config['evaluation'])
    print('finished_groups='+str(len(statuses))+' quality_targets_met='+str(metrics['quality_targets_met']),flush=True)
    return int(any(s['exit_code'] for s in statuses))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',required=True);p.add_argument('--pool',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();raise SystemExit(run(a.config,a.pool,a.output))
