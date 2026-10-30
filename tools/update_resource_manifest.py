#!/usr/bin/env python3
"""Explicitly refresh immutable resource identities after an intentional edit."""
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT/'src/cost_model_mix'
ASSETS = PACKAGE/'_assets'
MANIFEST = ASSETS/'MANIFEST.json'
UPSTREAM = '2821c1fc2c9e52bdb26ed53c51fcd9ad5d9b832a'


def main():
    config = json.loads((ROOT/'configs/native-ranking-v1.json').read_text())
    (ASSETS/'configs/native-ranking-v1.json').write_text(json.dumps({'schema':config['schema'],'prediction':config['prediction']}, indent=2)+'\n')
    files = []
    for path in sorted(PACKAGE.rglob('*')):
        if not path.is_file() or path == MANIFEST or '__pycache__' in path.parts or path.suffix == '.pyc':
            continue
        if path.is_symlink():
            raise ValueError('Resource symlinks are forbidden: '+str(path))
        files.append({'path':path.relative_to(PACKAGE).as_posix(), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {'schema':'cost-model-resources.v1','target':{'arch':'gfx936','wave_size':64},
        'upstream_commit':UPSTREAM,'operator_timing_assets_copied':False,
        'license_status':'Preserve upstream and primitive asset provenance; no relicensing.', 'files':files}
    MANIFEST.write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'manifest':str(MANIFEST),'files':len(files)}))

if __name__ == '__main__':
    main()
