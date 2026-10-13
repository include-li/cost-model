#!/usr/bin/env python3
"""Read-only baseline equivalence audit, outside the prediction subsystem.

This deliberately imports the source checkout only as an audit oracle. The
prediction API uses its independent snapshot. No operator timing is read.
"""
from pathlib import Path
import argparse
import hashlib
import importlib
import importlib.util
from itertools import combinations
import json
import sys
import time

from cost_model_mix.api import Predictor
from cost_model_mix.inputs import case_for, validate_request
from cost_model_mix.storage import digest, identity, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT.parent / 'cost-model-isa')
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--request', type=Path, action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Immutable audit output exists')
    source = args.source.resolve()
    snapshot = read_json(ROOT / 'docs/isa-reference-manifest.json')
    for row in snapshot['records']:
        original = source / 'src/cost_model_op' / Path(row['mix_path']).name
        if digest(original) != row['source_sha256']:
            raise ValueError('Reference source changed: ' + str(original))
        if digest(ROOT / row['mix_path']) != row['migrated_sha256']:
            raise ValueError('Copied snapshot changed: ' + row['mix_path'])
    # Isolated package name prevents collision with the snapshot package.
    name = '_mix_audit_original_isa'
    package = source / 'src/cost_model_op'
    spec = importlib.util.spec_from_file_location(name, package / '__init__.py', submodule_search_locations=[str(package)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    original_calibration = importlib.import_module(name + '.calibration').Calibration
    original_model = importlib.import_module(name + '.model').DifferentialModel
    config = read_json(args.config)['prediction']
    if config.get('analysis_timeout_seconds') or config.get('analysis_timeouts_by_layer',{}).get('isa'):
        raise ValueError('Equivalence audit requires complete, unbounded analysis')
    predictor = Predictor(config)
    original = original_model(original_calibration(
        config['calibration_root'], read_json(source / 'calibration/hardware_profile.json')))
    # Only audited copied calibration assets may differ in spelling/hash after
    # relocation. Costs, reasons, geometry and full causal evidence must match.
    rewrites = []
    for row in read_json(ROOT / 'docs/source-map.json')['records']:
        if row['mix_path'].startswith('data/prepared/reference/isa/') and row.get('source'):
            if digest(row['source']) != row['source_sha256']:
                raise ValueError('Reference asset changed: ' + row['source'])
            if digest(ROOT / row['mix_path']) != row['migrated_sha256']:
                raise ValueError('Copied asset changed: ' + row['mix_path'])
            rewrites.append((row['source'], str(ROOT / row['mix_path'])))
            if row['source_sha256'] != row['migrated_sha256']:
                rewrites.append((row['source_sha256'], row['migrated_sha256']))
    rewrites = sorted(set(rewrites), key=lambda row: -len(row[0]))

    def normalize(value):
        if isinstance(value, str):
            for old, new in rewrites:
                value = value.replace(old, new)
            return value
        if isinstance(value, dict):
            return {normalize(k): normalize(v) for k, v in value.items()}
        if isinstance(value, (list,tuple)):
            # Prediction artifacts and frozen caches use JSON arrays. This is
            # serialization normalization only: no field or numerical value
            # is removed, rounded, or compared with a tolerance.
            return [normalize(v) for v in value]
        return value

    rows = []; errors = []; started = time.monotonic()
    for path in args.request:
        request = read_json(path)
        validate_request(request)
        try:
            baseline = predictor.predict(request, 'isa-only')
            reference = predictor.predict(request, 'reference-isa')
            mixed = predictor.predict(request, 'mix')
            for index, (a, b) in enumerate(combinations(request['candidates'], 2)):
                expected = normalize(original.compare(case_for(request, a, b, 'isa')))
                trace = baseline['pairwise_relations'][index]['traces'][0]
                actual = normalize(trace.get('evidence'))
                evidence_equal = actual == expected
                row = {'request': str(path.resolve()), 'request_hash': identity(request),
                       'left': a['id'], 'right': b['id'], 'original_result': expected['result'],
                       'original_delta_cost': expected.get('delta_cost'),
                       'isa_only_result': actual.get('result') if actual else None,
                       'full_evidence_equal_after_asset_relocation': evidence_equal,
                       'original_evidence_hash': identity(expected),
                       'snapshot_evidence_hash': identity(actual),
                       'reference_relation_equal': baseline['pairwise_relations'][index]['relation'] == reference['pairwise_relations'][index]['relation'],
                       'mix_decided_by': mixed['pairwise_relations'][index]['decided_by'],
                       'mix_relation': mixed['pairwise_relations'][index]['relation'],
                       'isa_relation': baseline['pairwise_relations'][index]['relation'],
                       'mix_isa_evidence_equal': all(normalize(t.get('evidence')) == expected for t in mixed['pairwise_relations'][index]['traces'] if t['layer'] == 'isa'),
                       'isa_execution_status': trace['execution_status']}
                rows.append(row)
                if not evidence_equal or not row['reference_relation_equal'] or not row['mix_isa_evidence_equal']:
                    errors.append({'request': str(path), 'left': a['id'], 'right': b['id'],
                                   'different_top_level_fields': sorted(k for k in set(expected) | set(actual or {}) if expected.get(k) != (actual or {}).get(k))})
            print('request=' + request['id'] + ' comparisons=' + str(baseline['comparison_count']), flush=True)
        except Exception as exc:
            errors.append({'request': str(path), 'error_type': type(exc).__name__, 'reason': str(exc)})
            print('request=' + request['id'] + ' failed=' + str(exc), flush=True)
        # Preserve progress and continue to other independently prepared cases.
        write_json(args.output, {
            'schema': 'mix-isa-equivalence-audit.v1', 'status': 'running',
            'sample_only_not_full_quality_acceptance': True, 'evidence_encoding':'complete canonical JSON; ordinary tuple-to-array serialization plus audited copied-asset path/hash relocation; no removed fields or numerical tolerance', 'snapshot_manifest_sha256': digest(ROOT / 'docs/isa-reference-manifest.json'),
            'configuration_hash': identity(config), 'requests_total': len(args.request),
            'rows': rows, 'errors': errors,
        })
    report = read_json(args.output)
    report.update(status='failed' if errors else 'passed', comparisons_checked=len(rows),
                  full_evidence_matches=sum(row['full_evidence_equal_after_asset_relocation'] for row in rows),
                  analysis_seconds=time.monotonic() - started)
    write_json(args.output, report)
    print(json.dumps({k: report[k] for k in ('status', 'comparisons_checked', 'full_evidence_matches', 'analysis_seconds')}))
    return int(bool(errors))

if __name__ == '__main__':
    sys.exit(main())
