"""Materialize real frozen artifacts at a new path, preserving source bytes.

Only JSON path/hash bindings are relocated. Original files and identities remain
in provenance.json; no timing labels or synthetic caller graphs are introduced.
"""
from pathlib import Path
import hashlib
import json

FIXTURE=Path(__file__).resolve().parents[1]/'fixtures/moe_sum'


def materialize(directory):
    root=Path(directory);manifest=json.loads((FIXTURE/'provenance.json').read_text());files=manifest['files']
    mapping={old:root/row['file'] for old,row in files.items()};done={};active=set()
    by_hash={row['sha256']:old for old,row in files.items()}
    def rewrite(value):
        if isinstance(value,dict):return {rewrite(k):rewrite(v) for k,v in value.items()}
        if isinstance(value,list):return [rewrite(v) for v in value]
        if isinstance(value,str):
            if value in mapping:write(value);return str(mapping[value])
            if value in by_hash:return write(by_hash[value])
        return value
    def write(old):
        if old in done:return done[old]
        if old in active:raise ValueError('Cyclic frozen proof inputs')
        active.add(old);row=files[old];data=(FIXTURE/row['file']).read_bytes()
        if hashlib.sha256(data).hexdigest()!=row['sha256']:raise ValueError('Frozen fixture drift')
        if old.endswith('.json'):data=json.dumps(rewrite(json.loads(data)),sort_keys=True).encode()
        path=mapping[old];path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        done[old]=hashlib.sha256(data).hexdigest();active.remove(old);return done[old]
    request=json.loads((FIXTURE/'request.json').read_text())
    for old in files:write(old)
    request=rewrite(request)
    request['read_contract']={layer:{str(mapping[old]):done[old] for old in contract} for layer,contract in json.loads((FIXTURE/'request.json').read_text())['read_contract'].items()}
    return request
