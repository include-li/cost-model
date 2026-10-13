#!/usr/bin/env python3
"""Prepare an unchanged ISA snapshot; never used or imported by prediction."""
from pathlib import Path
import argparse
import ast
import hashlib
import json

ROOT = Path(__file__).resolve().parents[1]

def sha(data):
    return hashlib.sha256(data).hexdigest()

def relocated(text):
    return text.replace(
        'Path(__file__).resolve().parents[2]',
        "(Path(__file__).resolve().parents[4]/'data/prepared/reference/isa')",
    ).replace('cost_model_op.', 'cost_model_mix.models.isa_reference.')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT.parent / 'cost-model-isa')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    package = args.source.resolve() / 'src/cost_model_op'
    target = ROOT / 'src/cost_model_mix/models/isa_reference'
    map_path = ROOT / 'docs/source-map.json'
    source_map = json.loads(map_path.read_text())
    pinned = {r['source']: r['source_sha256'] for r in source_map['records'] if r.get('source')}
    prepared = []
    # Copy the entire small source package, not an independently edited fork.
    for original in sorted(package.glob('*.py')):
        original_bytes = original.read_bytes()
        if str(original) in pinned and pinned[str(original)] != sha(original_bytes):
            raise ValueError('Pinned reference source drift: ' + str(original))
        migrated = relocated(original_bytes.decode()).encode()
        ast.parse(migrated)
        dest = target / original.name
        if dest.exists() and dest.read_bytes() != migrated:
            raise ValueError('Existing snapshot differs; refusing overwrite: ' + str(dest))
        if args.check and not dest.exists():
            raise ValueError('Missing snapshot: ' + str(dest))
        prepared.append((dest, migrated, {
            'mix_path': str(dest.relative_to(ROOT)), 'source': str(original),
            'source_sha256': sha(original_bytes), 'migrated_sha256': sha(migrated),
            'modification': 'unchanged original ISA algorithm; only package namespace and copied ISA asset root relocated',
        }))
    if not prepared:
        raise ValueError('No reference Python files')
    manifest = {
        'schema': 'mix-isa-reference-snapshot.v1',
        'model_version': 'causal-cfg-native-lds-complete-domain-layout-delta-v15',
        'algorithm_changes': [],
        'permitted_relocations': ['package namespace', 'copied ISA asset root'],
        'runtime_assets': 'data/prepared/reference/isa',
        'records': [record for _, _, record in prepared],
    }
    if not args.check:
        target.mkdir(parents=True, exist_ok=True)
        for dest, migrated, _ in prepared:
            dest.write_bytes(migrated)
        paths = {r['mix_path'] for _, _, r in prepared}
        source_map['records'] = [r for r in source_map['records'] if r['mix_path'] not in paths] + manifest['records']
        source_map['state'] = 'current mix code/assets; ISA verdict uses unchanged isa_reference snapshot; reference checkouts read-only'
        map_path.write_text(json.dumps(source_map, indent=2) + '\n')
        (ROOT / 'docs/isa-reference-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'snapshot_files': len(prepared), 'algorithm_changes': 0, 'checked_only': args.check}))

if __name__ == '__main__':
    main()
