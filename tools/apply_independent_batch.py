#!/usr/bin/env python3
"""Apply only reviewed source deltas after the old frozen quality run finishes.

No Git operation, deletion, symlink, or reference-model modification is used.
Every destination is checked against the saved pre-batch hash before writes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def apply(stage,run,commit=False):
    stage=Path(stage).resolve();run=Path(run).resolve()
    manifest=json.loads((run/'run_manifest.json').read_text())
    if manifest.get('status')!='finished' or manifest.get('mutated_files'):
        raise RuntimeError('Do not mutate the active/invalid frozen predictor source')
    if not (run/'evaluation'/'metrics.json').is_file():
        raise RuntimeError('Wait for independent assessment to finish as well')
    original=json.loads((stage/'original-hashes.json').read_text());changes=[]
    ready=json.loads((stage/'batch-ready.json').read_text())['changed_source_sha256']
    for folder in ('src','tools','tests','experiments'):
        for source in (stage/folder).rglob('*.py'):
            if source.is_symlink() or not source.resolve().is_relative_to(stage):raise ValueError('Symlink/out-of-stage source')
            relative=source.relative_to(stage);name=str(relative);new_hash=sha(source)
            if original.get(name)==new_hash:continue
            if ready.get(name)!=new_hash:raise RuntimeError('Source batch changed after review: '+name)
            if name.startswith('src/cost_model_mix/models/isa_reference/'):
                raise ValueError('The original ISA snapshot is immutable')
            target=ROOT/relative;old_hash=sha(target) if target.exists() else None
            if old_hash==new_hash:continue
            if old_hash!=original.get(name):raise RuntimeError('Concurrent source edit: '+name)
            changes.append({'path':name,'original_sha256':old_hash,'new_sha256':new_hash})
    if not commit:return {'ready':True,'changes':changes,'applied':False}
    for change in changes:
        target=ROOT/change['path'];source=stage/change['path']
        if (sha(target) if target.exists() else None)!=change['original_sha256']:
            raise RuntimeError('Concurrent edit while applying; preserve both versions: '+change['path'])
        target.parent.mkdir(parents=True,exist_ok=True)
        mode=stat.S_IMODE(target.stat().st_mode if target.exists() else source.stat().st_mode)
        fd,temp=tempfile.mkstemp(prefix=target.name+'.batch-',dir=target.parent)
        with os.fdopen(fd,'wb') as stream:stream.write(source.read_bytes())
        os.chmod(temp,mode);os.replace(temp,target)
    receipt=ROOT/'logs'/'independent-source-batch.json'
    receipt.write_text(json.dumps({'frozen_run':str(run),'applied':True,'changes':changes},indent=2)+'\n')
    return {'applied':True,'changed_files':len(changes),'receipt':str(receipt)}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stage',required=True);p.add_argument('--run',required=True);p.add_argument('--apply',action='store_true')
    args=p.parse_args();print(json.dumps(apply(args.stage,args.run,args.apply),indent=2))
