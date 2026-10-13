#!/usr/bin/env python3
"""Replay a new interval policy over hash-verified frozen model evidence.

This is a new prediction run through the public API, not a relabeling of old
predictions. Source algorithms, nominal calibration, and requests must match.
Only cost-range policy may change; operator timings are never opened here.
"""
import argparse
from itertools import combinations
from pathlib import Path
import shutil
import json
import time
import sys

from cost_model_mix.api import Predictor
from cost_model_mix.storage import digest,identity,read_json,write_json

ROOT=Path(__file__).resolve().parents[1]


class ReplayCacheMiss(BaseException):pass


def replay(source,config_path,output):
    source=Path(source).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable replay run exists')
    old=read_json(source/'run_manifest.json')
    if old['status']!='finished' or old.get('mutated_files'):raise ValueError('Source run is not a complete immutable run')
    for package in ('isa_reference','ttgir'):
        for path in (ROOT/'src/cost_model_mix/models'/package).glob('*.py'):
            archived=source/'code/cost_model_mix/models'/package/path.name
            if digest(path)!=digest(archived):raise ValueError('Model algorithm changed: '+str(path))
    if digest(old['pool'])!=old['pool_sha256']:raise ValueError('Source pool changed')
    config=read_json(config_path);pool=read_json(old['pool']);p=Predictor(config['prediction'])
    # Never accidentally recompute a missing replay case or substitute a new
    # opaque estimate. Missing evidence has an explicit incomplete status.
    def forbidden_compare(case):raise ReplayCacheMiss('Unverified replay evidence missing for '+case['id'])
    for model in p.models.values():model.compare=forbidden_compare
    output.mkdir(parents=True);shutil.copytree(ROOT/'src',output/'code',ignore=shutil.ignore_patterns('__pycache__'))
    write_json(output/'config.json',config)
    freeze={str(path):digest(path) for path in (ROOT/'src').rglob('*.py')}
    freeze.update({str(path):digest(path) for path in (ROOT/'data/prepared/reference').rglob('*') if path.is_file()})
    freeze.update({path:value for files in p.calibration_files.values() for path,value in files.items()})
    freeze.update({path:value for files in p.bound_files.values() for path,value in files.items()})
    bounds=Path(config['prediction']['bound_contracts']);bounds=bounds if bounds.is_absolute() else ROOT/bounds
    freeze[str(bounds)]=digest(bounds);freeze[str(Path(config_path).resolve())]=digest(config_path)
    statuses=[];started=time.monotonic();modes=config['suite']['modes']
    manifest={'schema':'mix-replay-run.v1','source_run_manifest':str(source/'run_manifest.json'),
              'source_run_manifest_sha256':digest(source/'run_manifest.json'),'pool':old['pool'],'pool_sha256':old['pool_sha256'],
              'configuration':config,'code_and_asset_hashes':freeze,'modes':modes,'status':'running',
              'operator_measurements_read':False,'execution_kind':'new bound policy over unchanged, hash-verified raw model evidence'}
    write_json(output/'run_manifest.json',manifest)
    for group in pool['groups']:
        if group['status']!='ready':continue
        request=read_json(group['request'])
        if digest(group['request'])!=group['request_sha256']:raise ValueError('Frozen request changed')
        freeze[group['request']]=group['request_sha256']
        for files in request['read_contract'].values():freeze.update(files)
        pairs=list(combinations(request['candidates'],2))
        p.evidence_cache.clear();p.cache.clear();p.analysis_failures.clear()
        for layer,mode in (('isa','reference-isa'),('ttgir','reference-ttgir')):
            path=source/'predictions'/mode/(group['id']+'.json')
            if digest(path)!=old['prediction_hashes'][str(path)]:raise ValueError('Source prediction hash changed')
            result=read_json(path)
            if result['request_hash']!=identity(request):raise ValueError('Source prediction has different request')
            if result['calibration_hashes'][layer]!=p.calibration_files[layer]:raise ValueError('Nominal calibration changed')
            for index,(left,right) in enumerate(pairs):
                raw_key=identity([identity(request),left['id'],right['id'],layer,p.code_hash,p.config_hash,p.bound_policy_hash])
                trace=result['pairwise_relations'][index]['traces'][0]
                if trace['execution_status']=='completed' and 'evidence' in trace:
                    p.evidence_cache[raw_key]=trace['evidence']
                elif trace['execution_status']=='timed_out':p.analysis_failures[raw_key]=trace['reason']
                else:raise ReplayCacheMiss('Unsupported source execution status')
        for mode in modes:
            result=p.predict(request,mode)
            write_json(output/'predictions'/mode/(group['id']+'.json'),result)
        statuses.append({'group_id':group['id'],'exit_code':0,'timed_out':False,'execution_kind':'frozen model-evidence replay'})
        write_json(output/'statuses.json',statuses)
        print('group='+group['id']+' exit_code=0',flush=True)
    changed=[path for path,value in freeze.items() if not Path(path).is_file() or digest(path)!=value]
    manifest.update(status='failed_input_mutation' if changed else 'finished',mutated_files=changed,
                    code_and_asset_hashes=freeze,prediction_hashes={str(path):digest(path) for path in (output/'predictions').rglob('*.json')},
                    statuses_path=str(output/'statuses.json'),analysis_seconds=time.monotonic()-started)
    write_json(output/'run_manifest.json',manifest)
    return {'groups':len(statuses),'mutated_files':changed,'finished':not changed,'analysis_seconds':manifest['analysis_seconds']}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--source',required=True);parser.add_argument('--config',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();print(json.dumps(replay(args.source,args.config,args.output)))
