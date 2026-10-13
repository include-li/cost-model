#!/usr/bin/env python3
"""Prepare an immutable original-ISA evidence cache from a frozen run.

Only fully completed ISA traces qualify, even when the containing run was
interrupted later in TTGIR. No performance truth or timing source is opened.
"""
import argparse
from pathlib import Path
from itertools import combinations
import json
import sys

from cost_model_mix.evidence_cache import isa_source_hash,evidence_key
from cost_model_mix.inputs import case_for,validate_request
from cost_model_mix.models.isa_reference.output import compact_geometry,expand_geometry
from cost_model_mix.storage import read_json,write_json,digest,identity

ROOT=Path(__file__).resolve().parents[1]


def prepare(run,output):
    run=Path(run).resolve();output=Path(output).resolve()
    if output.exists():raise ValueError('Immutable ISA cache already exists')
    manifest=read_json(run/'run_manifest.json')
    # Validate the archived ISA snapshot, not the newly optimized TTGIR/API.
    archived=run/'code/cost_model_mix/models/isa_reference'
    for path in (ROOT/'src/cost_model_mix/models/isa_reference').glob('*.py'):
        if digest(path)!=digest(archived/path.name):raise ValueError('ISA algorithm changed since source run')
        expected=manifest['code_and_asset_hashes'].get(str(path))
        if expected!=digest(archived/path.name):raise ValueError('Archived ISA snapshot disagrees with frozen run')
    source_hash=isa_source_hash(ROOT)
    entries={};output.mkdir(parents=True)
    source_inputs=read_json(manifest['pool'])
    by_id={g['id']:g for g in source_inputs['groups'] if g['status']=='ready'}
    if digest(manifest['pool'])!=manifest['pool_sha256']:raise ValueError('Source pool changed')
    for prediction in sorted((run/'predictions/reference-isa').glob('*.json')):
        result=read_json(prediction);group=by_id[result['request_id']]
        request=read_json(group['request']);validate_request(request,layers={'isa'})
        if digest(group['request'])!=group['request_sha256'] or identity(request)!=result['request_hash']:
            raise ValueError('Source prediction/request identity mismatch')
        calibration=result['calibration_hashes']['isa']
        for path,expected in calibration.items():
            if digest(path)!=expected:raise ValueError('Source ISA calibration changed')
        for index,(left,right) in enumerate(combinations(request['candidates'],2)):
            trace=result['pairwise_relations'][index]['traces'][0]
            if trace.get('execution_status')!='completed' or trace.get('error_type'):continue
            if trace.get('verdict_policy')!='original-isa':raise ValueError('Not original ISA evidence')
            case=case_for(request,left,right,'isa')
            evidence=trace['evidence']
            if evidence.get('id')!=case['id']:raise ValueError('ISA evidence/case identity mismatch')
            key=evidence_key(case,source_hash,calibration);file=key+'.json'
            compact=compact_geometry(evidence)
            if expand_geometry(compact)!=evidence:raise ValueError('Non-lossless model evidence codec')
            payload={'schema':'mix-isa-evidence-entry.v1','key':key,'execution_status':'completed',
                     'evidence_sha256':identity(evidence),'evidence':compact,
                     'source_prediction':str(prediction),'source_prediction_sha256':digest(prediction)}
            write_json(output/file,payload)
            entries[key]={'file':file,'sha256':digest(output/file)}
    write_json(output/'manifest.json',{'schema':'mix-isa-evidence-cache.v1','isa_source_hash':source_hash,
               'source_run_manifest':str(run/'run_manifest.json'),'source_run_manifest_sha256':digest(run/'run_manifest.json'),
               'python':list(sys.version_info[:3]),'entries':entries,'operator_measurements_read':False})
    return {'cache_manifest':str(output/'manifest.json'),'cache_manifest_sha256':digest(output/'manifest.json'),'completed_comparisons':len(entries)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True);p.add_argument('--output',required=True)
    a=p.parse_args();print(json.dumps(prepare(a.run,a.output)))
