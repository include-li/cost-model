"""Evaluate frozen selections only after all 55 CPU jobs reach a terminal state."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import statistics


def read(path):
    return json.loads(Path(path).read_text())


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


def validate_truth(root, labels):
    manifests = {}
    samples = 0
    records = 0
    for name, candidates in labels.items():
        for cid, row in candidates.items():
            directory = root / row['evidence']
            if not directory.resolve().is_relative_to(root.resolve()):
                raise ValueError('Truth record escapes frozen archive')
            parts = Path(row['evidence']).parts
            owner = root / 'operators' / name if parts[0] == 'operators' else root.joinpath(*parts[:4])
            if owner not in manifests:
                manifest = owner / 'transfer-manifest.json'
                receipt = owner.parent.parent / 'receipts' / (name + '.json')
                if digest(manifest) != read(receipt)['manifest_sha256']:
                    raise ValueError('Truth transfer manifest changed')
                manifests[owner] = read(manifest)['files']
            path = directory / 'result.json'
            if digest(path) != manifests[owner][path.relative_to(owner).as_posix()]['sha256']:
                raise ValueError('Frozen measurement changed')
            raw = read(path)
            if raw['plan_id'] != cid or raw['status'] != row['status']:
                raise ValueError('Truth status or candidate binding differs')
            if raw['status'] == 'passed':
                values = raw['samples_us']
                if len(values) != 40 or raw['warmups'] != 8 or not all(math.isfinite(x) and x >= 0 for x in values):
                    raise ValueError('Invalid raw measurements')
                if abs(statistics.fmean(values) - float(row['mean_us'])) > 1e-9 or abs(statistics.median(values) - float(row['median_us'])) > 1e-9:
                    raise ValueError('Derived timing differs from raw samples')
                samples += len(values)
            records += 1
    return {'verified_records': records, 'verified_samples': samples, 'verified_transfer_manifests': len(manifests)}


def evaluate(evidence, truth_root, index_file, destination, *, subset=False):
    completed = read(evidence / 'campaign/complete.json')
    expected=completed.get('requested_operators',[]) if subset else None
    if subset and (not expected or len(expected)!=len(set(expected)) or completed['operators']!=len(expected)
                   or len(completed['results'])!=len(expected)):
        raise ValueError('Focused campaign must finish every declared operator before label access')
    if not subset and (completed['operators'] != 55 or len(completed['results']) != 55):
        raise ValueError('Full 55-pool campaign must finish before label access')
    index = {row['operator']: row for row in read(index_file)}
    if subset:
        if not set(expected)<=set(index):raise ValueError('Focused campaign contains an unknown operator')
        index={name:index[name] for name in expected}
    if set(index) != {row['operator'] for row in completed['results']}:
        raise ValueError('Prediction/manifest operator sets differ')
    labels = defaultdict(dict)
    with (truth_root / 'results.csv').open(newline='') as stream:
        for row in csv.DictReader(stream):
            if row['operator'] not in index:continue
            if row['plan_id'] in labels[row['operator']]:
                raise ValueError('Duplicate truth candidate')
            labels[row['operator']][row['plan_id']] = row
    truth_validation = validate_truth(truth_root, labels)
    rows = []
    counts = Counter()
    gaps = defaultdict(lambda: {'records': 0, 'operators': set(), 'examples': []})
    code_hashes = set()
    worker_counts = set()
    for terminal in completed['results']:
        name = terminal['operator']
        entry = index[name]
        pool = evidence / 'campaign' / name
        prediction = read(pool / 'prediction.json') if (pool / 'prediction.json').is_file() else {}
        if len(labels[name]) != entry['candidates']:
            raise ValueError('Full candidate count differs: ' + name)
        if prediction:
            if prediction['pool_identity'] != entry['request_sha256'] or prediction['candidate_count'] != entry['candidates']:
                raise ValueError('Prediction pool identity differs')
            if set(prediction['candidate_dispositions']) != set(labels[name]):
                raise ValueError('Prediction candidate set differs')
            code_hashes.add(prediction['code_hash'])
            if 'workers' in prediction:
                workers = prediction['workers']
                if type(workers) is not int or not 1 <= workers <= 16:
                    raise ValueError('Invalid prediction worker count')
                worker_counts.add(workers)
                if len(worker_counts) > 1:
                    raise ValueError('Worker count changed within the focused campaign')
            initializer_sha=prediction.get('input_facts_sha256')
            if initializer_sha:
                closure=pool/'input-proof';receipt=read(closure/'receipt.json')
                for proof in receipt['files'].values():
                    if digest(closure/proof['saved'])!=proof['sha256']:raise ValueError('Initializer proof receipt mismatch')
                if receipt['files'][receipt['artifact']]['sha256']!=initializer_sha:raise ValueError('Initializer artifact identity differs from prediction')
        selected = prediction.get('selected_candidate')
        valid = {cid: label for cid, label in labels[name].items() if label['status'] == 'passed'}
        for label in valid.values():
            if int(label['samples']) != 40 or int(label['warmups']) != 8:
                raise ValueError('Unexpected frozen measurement protocol')
            if not all(math.isfinite(float(label[key])) and float(label[key]) > 0 for key in ('mean_us', 'median_us')):
                raise ValueError('Invalid frozen measurement')
        row = {'operator': name, 'candidates': len(labels[name]), 'timed_candidates': len(valid),
               'missing_isa': entry['missing_isa'], 'selected': selected,
               'selection_layer': prediction.get('selection_layer'),
               'seconds': terminal.get('seconds'), 'exit_code': terminal['exit_code'],
               'operator_stop': prediction.get('operator_stop'),
               'input_facts_sha256':prediction.get('input_facts_sha256'),
               'returned_valid_timing': selected in valid,
               'top1': False, 'within_3pct': False, 'regret': None}
        if valid:
            best = min(valid, key=lambda cid: (float(valid[cid]['mean_us']), cid))
            row.update(best_observed=best, best_mean_us=float(valid[best]['mean_us']))
        if 'layer_choices' in prediction:
            row['layer_metrics'] = {}
            for layer, cid in prediction['layer_choices'].items():
                ranked = prediction['layer_rankings'][layer]
                if cid is not None and (not ranked or cid not in ranked[0]):
                    raise ValueError('Layer representative is not in the frozen best tier')
                if layer == prediction['selection_layer'] and cid != selected:
                    raise ValueError('Layer representative differs from executed selection')
                latency = float(valid[cid]['mean_us']) if cid in valid else None
                target = row.get('best_mean_us')
                row['layer_metrics'][layer] = {
                    'selected': cid, 'requested': prediction['calls'][layer],
                    'complete_request': prediction['calls'][layer] == entry['candidates'],
                    'scored': sum(map(len, ranked)),
                    'top1': latency is not None and latency == target,
                    'best_tier_contains_top1': any(c in valid and float(valid[c]['mean_us']) == target for c in ranked[0]) if ranked else False,
                    'within_3pct': latency is not None and latency <= 1.03 * target,
                    'regret': latency / target - 1 if latency is not None else None}
        if selected in valid:
            latency = float(valid[selected]['mean_us'])
            regret = latency / row['best_mean_us'] - 1.
            median_best = min(float(label['median_us']) for label in valid.values())
            row.update(selected_mean_us=latency, regret=regret, top1=latency == row['best_mean_us'],
                       within_3pct=latency <= 1.03 * row['best_mean_us'],
                       median_regret=float(valid[selected]['median_us']) / median_best - 1.,
                       speedup_over_b0=float(valid[entry['baseline_id']]['mean_us']) / latency)
            scored = prediction['candidate_scores'].get(prediction['selection_layer'], {})
            scored_timed_candidates = [cid for cid, score in scored.items() if score.get('status') == 'scored' and cid in valid]
            subset_best = min(float(valid[cid]['mean_us']) for cid in scored_timed_candidates)
            row['scorable_subset_regret'] = latency / subset_best - 1.
            row['scorable_subset_within_3pct'] = latency <= 1.03 * subset_best
        elif selected:
            row['selected_measurement_failure'] = labels[name][selected]
        detail_file = pool / 'score-details.json.gz'
        if detail_file.is_file():
            with gzip.open(detail_file, 'rt') as stream:
                detail = json.load(stream)
            for layer, records in detail['candidate_scores'].items():
                for cid, record in records.items():
                    counts[layer, record.get('status'), record.get('execution_status', 'completed')] += 1
                    if record.get('status') == 'scored':
                        continue
                    reason = record.get('reason_code', 'unknown')
                    facts = record.get('evidence_gaps', {})
                    missing = facts.get('unknown_work', {})
                    mechanisms = list(missing) or [record.get('reason', reason)]
                    for mechanism in mechanisms:
                        key = (layer, reason, mechanism)
                        gaps[key]['records'] += 1
                        gaps[key]['operators'].add(name)
                        if len(gaps[key]['examples']) < 3:
                            gaps[key]['examples'].append({'operator': name, 'candidate': cid, 'details': facts})
            row['analysis_counts'] = detail['analysis_counts']
        rows.append(row)
    if len(code_hashes) != 1:
        raise ValueError('Mixed model versions in the complete campaign')
    returns = [row for row in rows if row['selected']]
    reliable = [row for row in rows if row['returned_valid_timing']]
    regrets = [row['regret'] for row in reliable]
    times = [row['seconds'] for row in rows if row['seconds'] is not None]
    checks = []
    for path in sorted((evidence / 'cost_model/checks').glob('*.log')):
        matches = re.findall(r'^Ran (\d+) tests? in ([0-9.]+)s', path.read_text(), re.M)
        code = (path.with_suffix('.exit')).read_text().strip() if path.with_suffix('.exit').is_file() else None
        if matches:
            checks.append({'suite': path.stem, 'tests': int(matches[-1][0]), 'seconds': float(matches[-1][1]), 'exit': code})
    summary = {
        'scope':'focused complete pools; not full-55 acceptance' if subset else 'complete frozen 55 pools',
        'operators': len(rows), 'candidates': sum(row['candidates'] for row in rows),
        'timed_candidates': sum(row['timed_candidates'] for row in rows),
        'job_failures': sum(row['exit_code'] != 0 for row in rows),
        'model_returns': len(returns), 'return_rate': len(returns) / len(rows),
        'runtime_control_stops': sum(bool(row['operator_stop']) for row in rows),
        'other_no_return': sum(not row['selected'] and not row['operator_stop'] for row in rows),
        'returned_with_valid_timing': len(reliable),
        'top1': sum(row['top1'] for row in rows), 'top1_all55': None if subset else sum(row['top1'] for row in rows) / 55,
        'near3': sum(row['within_3pct'] for row in rows), 'near3_all55': None if subset else sum(row['within_3pct'] for row in rows) / 55,
        'near3_tested':sum(row['within_3pct'] for row in rows)/len(rows),
        'near3_returned_timed': sum(row['within_3pct'] for row in reliable) / len(reliable) if reliable else None,
        'regret_mean': statistics.fmean(regrets) if regrets else None,
        'regret_median': statistics.median(regrets) if regrets else None,
        'regret_p95': percentile(regrets, .95), 'regret_max': max(regrets) if regrets else None,
        'scorable_subset_near3': sum(row.get('scorable_subset_within_3pct', False) for row in reliable),
        'campaign_seconds': completed['seconds'], 'pool_seconds_median': statistics.median(times),
        'pool_seconds_p95': percentile(times, .95), 'pool_seconds_max': max(times),
        'code_hash': next(iter(code_hashes)), 'workers': next(iter(worker_counts)) if len(worker_counts) == 1 else None,
        'checks': checks, 'checks_total': sum(row['tests'] for row in checks),
        'all_checks_passed': bool(checks) and all(row['exit'] == '0' for row in checks),
        'score_counts': [{'layer': key[0], 'status': key[1], 'execution_status': key[2], 'count': value}
                         for key, value in sorted(counts.items())],
        'truth_sha256': digest(truth_root / 'results.csv'), 'pool_index_sha256': digest(index_file),
        'truth_validation': truth_validation,
        'predictions_frozen_before_label_access': True,
        'source_initializer_operators':[row['operator'] for row in rows if row['input_facts_sha256']],
        'completed_at': datetime.fromtimestamp((evidence / 'campaign/complete.json').stat().st_mtime,
                                              timezone(timedelta(hours=8))).isoformat()}
    if any('layer_metrics' in row for row in rows):
        summary['layer_metrics'] = {}
        for layer in ('ttgir', 'isa'):
            # When refinement prunes candidates, do not call the result
            # an ISA-only full-pool evaluation. Keep the final mixed metric.
            metrics = [row.get('layer_metrics', {}).get(layer, {}) for row in rows]
            complete = [metric for metric in metrics if metric.get('complete_request')]
            summary['layer_metrics'][layer] = {
                'complete_requests': len(complete), 'evaluated_operators': len(rows),
                'returned': sum(bool(metric['selected']) for metric in complete),
                'top1': sum(metric['top1'] for metric in complete),
                'best_tier_contains_top1': sum(metric['best_tier_contains_top1'] for metric in complete),
                'near3': sum(metric['within_3pct'] for metric in complete)}
    destination.mkdir(parents=True, exist_ok=False)
    (destination / 'summary.json').write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    (destination / 'operators.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    gap_rows = [dict(layer=key[0], reason_code=key[1], mechanism=key[2], **{**value, 'operators': sorted(value['operators'])})
                for key, value in sorted(gaps.items(), key=lambda item: -item[1]['records'])]
    (destination / 'gaps.json').write_text(json.dumps(gap_rows, indent=2, ensure_ascii=False))
    columns = ['operator', 'candidates', 'timed_candidates', 'selected', 'selection_layer', 'seconds',
               'top1', 'within_3pct', 'regret', 'best_mean_us', 'selected_mean_us', 'median_regret',
               'scorable_subset_regret', 'speedup_over_b0', 'exit_code']
    with (destination / 'operators.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    parser.add_argument('truth', type=Path)
    parser.add_argument('index', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--subset',action='store_true',help='Evaluate an explicitly declared focused campaign; never a full-55 claim')
    args = parser.parse_args()
    evaluate(args.evidence, args.truth, args.index, args.destination,subset=args.subset)
