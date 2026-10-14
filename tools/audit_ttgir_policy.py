#!/usr/bin/env python3
"""Audit native TTGIR fidelity and direct routing without reading measurements."""
import argparse
from itertools import combinations
from pathlib import Path
import json
import sys

from cost_model_mix.storage import digest, identity, read_json, write_json


def audit(run, output):
    run = Path(run).resolve()
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Immutable audit output exists')
    manifest = read_json(run / 'run_manifest.json')
    if manifest['status'] != 'finished' or manifest.get('mutated_files'):
        raise ValueError('Incomplete or mutated run')
    if manifest['configuration']['prediction'].get('ttgir_verdict_policy', 'native') != 'native':
        raise ValueError('Native TTGIR policy required')
    if digest(manifest['pool']) != manifest['pool_sha256']:
        raise ValueError('Frozen pool changed')
    errors = []
    groups = pairs = checked = direct = fallback = cycle_review = completed = 0
    for group in read_json(manifest['pool'])['groups']:
        if group['status'] != 'ready':
            continue
        groups += 1
        request = read_json(group['request'])
        if digest(group['request']) != group['request_sha256']:
            raise ValueError('Frozen request changed')
        predictions = {}
        for mode in ('reference-ttgir', 'ttgir-only', 'mix'):
            path = run / 'predictions' / mode / (group['id'] + '.json')
            if digest(path) != manifest['prediction_hashes'][str(path)]:
                raise ValueError('Frozen prediction changed')
            prediction = read_json(path)
            if prediction['request_hash'] != identity(request):
                raise ValueError('Prediction/request mismatch')
            predictions[mode] = {(r['left'], r['right']): r
                                 for r in prediction['pairwise_relations']}
            expected = {(a['id'], b['id']) for a, b in combinations(request['candidates'], 2)}
            if (set(predictions[mode]) != expected
                    or len(prediction['pairwise_relations']) != len(expected)):
                raise ValueError('Not exhaustive pairwise comparison')
        reference = predictions['reference-ttgir']
        if any(set(rows) != set(reference) for rows in predictions.values()):
            raise ValueError('Different comparison sets')
        pairs += len(reference)
        for pair, row in reference.items():
            ref = row['traces'][0]
            for mode in ('ttgir-only', 'mix'):
                native_row = predictions[mode][pair]
                trace = native_row['traces'][0]
                checked += 1
                completed += int(trace['execution_status'] == 'completed')
                def error(message):
                    errors.append({'group': group['id'], 'pair': pair, 'mode': mode, 'error': message})
                if (trace['layer'] != 'ttgir' or trace['verdict_policy'] != 'original-ttgir'
                        or not trace['reference_point_only'] or trace['bounds'] is not None
                        or trace.get('local_gap') is not None):
                    error('Native trace unexpectedly gated or mislabelled')
                if any(trace.get(k) != ref.get(k) for k in ('execution_status', 'relation', 'error_type')):
                    error('Native TTGIR status/relation differs from reference')
                if identity(trace.get('evidence')) != identity(ref.get('evidence')):
                    error('Native TTGIR complete evidence differs from reference')
                if mode != 'mix':
                    continue
                if native_row['decided_by'] == 'ttgir':
                    direct += 1
                    if (trace['relation'] not in ('left_better', 'right_better')
                            or native_row['relation'] != trace['relation']
                            or len(native_row['traces']) != 1):
                        error('Invalid direct TTGIR termination')
                else:
                    fallback += 1
                    reviewed = native_row['decided_by'] == 'isa_cycle_review'
                    cycle_review += int(reviewed)
                    if trace['relation'] in ('left_better', 'right_better') and not reviewed:
                        error('Native direction rejected outside cycle review')
                    if not any(t['layer'] == 'isa' for t in native_row['traces']):
                        error('ISA fallback/review lacks ISA trace')
    report = {'schema': 'mix-native-ttgir-policy-audit.v1',
              'status': 'failed' if errors else 'passed',
              'run_manifest_sha256': digest(run / 'run_manifest.json'),
              'groups_checked': groups, 'comparisons_checked': pairs,
              'native_traces_checked': checked, 'completed_native_traces': completed,
              'mix_direct_comparisons': direct, 'mix_isa_comparisons': fallback,
              'mix_cycle_review_comparisons': cycle_review,
              'evidence_comparison': 'complete canonical JSON; zero numerical tolerance',
              'operator_measurements_read': False, 'errors': errors}
    write_json(output, report)
    return {k: v for k, v in report.items() if k != 'errors'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    result = audit(args.run, args.output)
    print(json.dumps(result))
    sys.exit(0 if result['status'] == 'passed' else 1)
