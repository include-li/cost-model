#!/usr/bin/env python3
"""Compare real k-layout pools without weakening the legacy 2..5 API.

Every legacy comparison is the unchanged public two-candidate API. The lifted
all-pairs graph and its ISA cycle review are exactly the existing policy. This
is a CPU cost-model benchmark; it does not compile or run additional GPU cases.
Full pair evidence is retained in compressed files, never discarded to a label.
"""
import argparse
import copy
import gzip
import itertools
import json
from pathlib import Path
import shutil
import time

from cost_model_mix.api import Predictor
from cost_model_mix.inputs import validate_request
from cost_model_mix.ranking import cycles, derive
from cost_model_mix.storage import digest, identity, read_json, write_json
from cost_model_mix.benchmark.selection_evaluate import evaluate, read_bound_json

ROOT = Path(__file__).resolve().parents[1]


def lifted_pairwise(request, predictor, mode, evidence_dir):
    """Original all-pairs/cycle policy, using legal 2-candidate subrequests."""
    evidence_dir = Path(evidence_dir)
    evidence_dir.mkdir(parents=True, exist_ok=False)
    relations = []
    calls = {'ttgir': 0, 'isa': 0}
    start = time.monotonic()
    candidates = request['candidates']
    metadata = {}
    pair_number = 0

    def compare(a, b, selected_mode, suffix=''):
        nonlocal metadata, pair_number
        pair = dict(request, id=identity([request['id'], a['id'], b['id'], suffix]), candidates=[a, b])
        result = predictor.predict(pair, selected_mode, 'pairwise')
        metadata = {k: result[k] for k in ('code_hash', 'config_hash', 'bound_policy_hash', 'calibration_hashes') if k in result}
        path = evidence_dir / (str(pair_number).zfill(5) + suffix + '.json.gz')
        pair_number += 1
        with gzip.open(path, 'wt', encoding='utf-8') as stream:
            json.dump(result, stream, ensure_ascii=False, sort_keys=True)
        for key, count in result['calls'].items():
            calls[key] += count
        relation = copy.deepcopy(result['pairwise_relations'][0])
        relation['traces'] = [{k: t[k] for k in ('layer', 'execution_status') if k in t}
                              for t in relation.get('traces', [])]
        relation['evidence'] = {'path': str(path), 'sha256': digest(path), 'compression': 'gzip',
                                'full_unchanged_public_prediction': True}
        return relation

    for index, (a, b) in enumerate(itertools.combinations(candidates, 2), 1):
        relations.append(compare(a, b, mode))
        if index % 100 == 0:
            print('legacy_pair_progress', mode, index, flush=True)
    nodes = [c['id'] for c in candidates]
    conflicts = cycles(nodes, relations)
    by_id = {c['id']: c for c in candidates}
    if conflicts:
        for index, relation in enumerate(relations):
            if any(relation['left'] in component and relation['right'] in component for component in conflicts):
                reviewed = compare(by_id[relation['left']], by_id[relation['right']], 'isa-only', '-cycle-review')
                reviewed['decided_by'] = 'isa_cycle_review'
                reviewed['initial_evidence'] = relation['evidence']
                relations[index] = reviewed
        conflicts = cycles(nodes, relations)
        for component in conflicts:
            for relation in relations:
                if relation['left'] in component and relation['right'] in component:
                    relation['relation'] = 'conflict'
    result = derive(nodes, relations)
    if conflicts:
        result['conflicts'] = conflicts
    return dict(result, **metadata, schema='mix-prediction.v1', selection_strategy='pairwise', mode=mode,
        request_id=request['id'], request_hash=identity(request), pairwise_relations=relations,
        comparison_count=len(relations), candidate_count=len(nodes), calls=calls,
        analysis_seconds=time.monotonic()-start, execution_model='unchanged 2-candidate API lifted to full graph',
        legacy_input_contract_unchanged=True)


def run(config_path, pool_path, output):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Immutable output already exists')
    config, config_hash = read_bound_json(config_path)
    pool, pool_hash = read_bound_json(pool_path)
    groups = [g for g in pool['groups'] if g['status'] == 'ready']
    if not groups:
        raise ValueError('No ready groups')
    frozen = {str(Path(config_path).resolve()): config_hash, str(Path(pool_path).resolve()): pool_hash}
    for group in groups:
        request, _ = read_bound_json(group['request'], group['request_sha256'])
        validate_request(request, verify_hashes=True, min_candidates=2, max_candidates=None)
        frozen[group['request']] = group['request_sha256']
        for files in request['read_contract'].values():
            for path, expected in files.items():
                if path in frozen and frozen[path] != expected:
                    raise ValueError('Conflicting artifact hash')
                frozen[path] = expected
    frozen.update({str(p): digest(p) for p in (ROOT/'src').rglob('*.py')})
    frozen[str(Path(__file__).resolve())] = digest(__file__)
    output.mkdir(parents=True)
    shutil.copytree(ROOT/'src', output/'code'/'src', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(__file__, output/'code'/Path(__file__).name)
    prediction = dict(config['prediction'], selection_strategy='independent-score')
    current = Predictor(prediction)
    legacy = Predictor(dict(prediction, selection_strategy='pairwise'))
    frozen.update(current.calibration_files['ttgir'])
    frozen.update(current.calibration_files['isa'])
    for p in (ROOT/'data/prepared/reference').rglob('*'):
        if p.is_file(): frozen[str(p)] = digest(p)
    bounds = Path(prediction['bound_contracts'])
    if not bounds.is_absolute(): bounds = ROOT/bounds
    frozen[str(bounds)] = digest(bounds)
    contracts = read_json(bounds)
    for row in contracts.get('contracts', {}).values():
        frozen[row['evidence_file']] = digest(row['evidence_file'])
    raw = contracts.get('raw_domain_manifest')
    if raw:
        for p in (raw['path'], raw['source_map']): frozen[p] = digest(p)
        for row in read_json(raw['path'])['records']:
            frozen[row['source_file']] = row['source_sha256']
    manifest = {'schema': 'large-layout-model-comparison.v1', 'status': 'running',
        'pool': str(Path(pool_path).resolve()), 'pool_sha256': pool_hash,
        'configuration': config, 'code_and_asset_hashes': frozen, 'hardware_work_performed': False,
        'scope': pool.get('scope', 'explicit candidate pool'), 'modes': ['mix', 'isa-only', 'ttgir-only']}
    write_json(output/'run_manifest.json', manifest)
    try:
        for group in groups:
            request, _ = read_bound_json(group['request'], group['request_sha256'])
            for mode in manifest['modes']:
                result = current.predict(request, mode, 'independent-score')
                write_json(output/'predictions'/mode/(group['id']+'.json'), result)
                print('independent_complete', mode, len(request['candidates']), result['selected_candidate'], flush=True)
            for mode, directory in [('mix', 'legacy-mix'), ('isa-only', 'legacy-isa-only')]:
                result = lifted_pairwise(request, legacy, mode, output/'pair-evidence'/directory/group['id'])
                write_json(output/'baselines'/directory/(group['id']+'.json'), result)
        mutated = [p for p, expected in frozen.items() if digest(p) != expected]
        if mutated:
            raise ValueError('Frozen code/assets drifted: '+repr(mutated[:3]))
        evaluation = dict(config['evaluation'], pairwise_baselines={
            'legacy-mix': str(output/'baselines'/'legacy-mix'),
            'legacy-isa-only': str(output/'baselines'/'legacy-isa-only')},
            pairwise_baseline_roles={'legacy-mix': 'mix', 'legacy-isa-only': 'isa-only'})
        write_json(output/'evaluation-config.json', evaluation)
        evaluate(pool_path, output/'predictions', output/'evaluation', evaluation)
        manifest['status'] = 'finished'
    except BaseException as exc:
        manifest.update(status='failed', error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        write_json(output/'run_manifest.json', manifest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    run(args.config, args.pool, args.output)
