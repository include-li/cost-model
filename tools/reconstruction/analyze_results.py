"""Read-only diagnosis of frozen ranking decisions; never changes model prices."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import statistics


def read(path):
    return json.loads(Path(path).read_text())


def metrics(rows):
    return {'count': len(rows), 'near3': sum(r <= .03 for r in rows),
            'top1': sum(r == 0 for r in rows),
            'mean_regret': statistics.fmean(rows) if rows else None,
            'median_regret': statistics.median(rows) if rows else None,
            'max_regret': max(rows) if rows else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('model', type=Path)
    parser.add_argument('truth', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    run = args.model / 'validation/cost-reconstruction-r7'
    results = read(run / 'evaluation-verified/operators.json')
    pools = {r['operator']: r for r in read(args.model / 'validation/pools55-20261117-r2/index.json')}
    truth = {}
    with (args.truth / 'results.csv').open(newline='') as stream:
        for row in csv.DictReader(stream):
            truth.setdefault(row['operator'], {})[row['plan_id']] = row
    all_b0, eligible_b0, returned_b0, chosen = [], [], [], []
    cases = []
    cutoffs = (1, 2, 4, 8, 16, 32)
    frontier_recall = Counter()
    frontier_sizes = {k: [] for k in cutoffs}
    for result in results:
        name = result['operator']
        labels = truth[name]
        valid = {cid: float(row['mean_us']) for cid, row in labels.items() if row['status'] == 'passed'}
        minimum = min(valid.values())
        baseline = pools[name]['baseline_id']
        b0_regret = valid[baseline] / minimum - 1
        all_b0.append(b0_regret)
        stopped = bool(result['operator_stop'])
        if not stopped:
            eligible_b0.append(b0_regret)
        prediction = read(run / 'evidence/campaign' / name / 'prediction.json')
        with gzip.open(run / 'evidence/campaign' / name / 'score-details.json.gz', 'rt') as stream:
            detail = json.load(stream)
        scores = prediction['candidate_scores']['ttgir']
        ranked = sorted((r['score'], cid) for cid, r in scores.items() if r.get('status') == 'scored')
        unknown = {cid for cid, r in scores.items() if r.get('status') != 'scored'}
        near = {cid for cid, latency in valid.items() if latency <= minimum * 1.03}
        frontiers = {}
        if not stopped:
            for k in cutoffs:
                cutoff = ranked[min(k, len(ranked)) - 1][0] if ranked else None
                selected = {cid for score, cid in ranked if score <= cutoff} | unknown
                frontiers[k] = {'contains_near3': bool(near & selected), 'size': len(selected)}
                frontier_recall[k] += bool(near & selected)
                frontier_sizes[k].append(len(selected))
        case = {'operator': name, 'baseline_regret': b0_regret, 'runtime_stop': stopped,
                'candidate_count': len(labels), 'source_scored': len(ranked),
                'near_candidates': len(near), 'frontiers': frontiers,
                'selected': result['selected'], 'regret': result['regret']}
        if stopped:
            candidate = prediction['operator_stop']['candidate']
            record = detail['candidate_scores']['ttgir'][candidate]
            case['stop'] = {'candidate': candidate, 'reason': record.get('reason'),
                            'facts': record.get('evidence_gaps'), 'analysis_invoked': record.get('analysis_invoked')}
        if result['selected']:
            cid = result['selected']
            returned_b0.append(b0_regret)
            chosen.append(result['regret'])
            case['chosen_over_baseline'] = valid[cid] / valid[baseline]
            best = result['best_observed']
            case['best_disposition'] = prediction['candidate_dispositions'][best]
            chosen_source = scores.get(cid, {})
            best_source = scores.get(best, {})
            case['source_score_selected'] = chosen_source.get('score')
            case['source_score_best'] = best_source.get('score')
            case['best_source_rank'] = (sum(score < best_source['score'] for score, _ in ranked) + 1
                                        if best_source.get('status') == 'scored' else None)
            case['near_source_rank'] = min((1 + sum(score < scores[cid]['score'] for score, _ in ranked)
                                           for cid in near if scores.get(cid, {}).get('status') == 'scored'), default=None)
            case['selected_and_best'] = {}
            for label, candidate in [('selected', cid), ('best', best), ('baseline', baseline)]:
                entry = {'id': candidate, 'mean_us': valid[candidate], 'artifacts': labels[candidate]['evidence']}
                for layer in ('ttgir', 'isa'):
                    score = detail['candidate_scores'][layer].get(candidate, {})
                    entry[layer] = {k: score.get(k) for k in ('status', 'score', 'reason_code', 'reason', 'analysis_seconds')}
                    entry[layer]['stages'] = [{k: stage.get(k) for k in
                        ('score', 'resources', 'grid', 'resident_blocks', 'blocks_per_completion_CU', 'phases', 'loops')}
                        for stage in score.get('stages', [])]
                case['selected_and_best'][label] = entry
        cases.append(case)
    fallback = [r['regret'] if r['regret'] is not None else case['baseline_regret'] for r, case in zip(results, cases)]
    summary = {'baseline_all55': metrics(all_b0), 'baseline_nonstopped37': metrics(eligible_b0),
               'baseline_returned33': metrics(returned_b0), 'model_returned33': metrics(chosen),
               'model_with_explicit_b0_fallback_all55': metrics(fallback),
               'model_faster_than_b0': sum(c.get('chosen_over_baseline', 1) < 1 for c in cases),
               'model_slower_than_b0_3pct': sum(c.get('chosen_over_baseline', 1) > 1.03 for c in cases),
               'frontier_recall_nonstopped': {str(k): {'contains_near3': frontier_recall[k],
                   'operators': len(eligible_b0), 'median_size': statistics.median(frontier_sizes[k]),
                   'total_size': sum(frontier_sizes[k])} for k in cutoffs},
               'frontier_note': 'Observed containment diagnostic only; it does not predict ISA scoring success or authorize a label-tuned K.'}
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / 'summary.json').write_text(json.dumps(summary, indent=2))
    (args.output / 'cases.json').write_text(json.dumps(cases, indent=2))
    print(json.dumps(summary))
    print(json.dumps([{'operator': c['operator'], 'regret': c['regret'], 'best_source_rank': c.get('best_source_rank'),
                       'near_source_rank': c.get('near_source_rank'), 'source_selected': c.get('source_score_selected'),
                       'source_best': c.get('source_score_best')} for c in cases if c['regret'] is not None and c['regret'] > .03]))


if __name__ == '__main__':
    main()
