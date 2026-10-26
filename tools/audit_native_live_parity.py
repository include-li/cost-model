#!/usr/bin/env python3
"""Compare new native predictions with frozen native predictions, exactly.

Only source/class identities and execution/cache bookkeeping may differ.
Every candidate score and its complete stage evidence are compared without
numeric tolerance. This does not execute or import a historical predictor.
"""
import argparse
from pathlib import Path
from cost_model_mix.benchmark.selection_evaluate import read_bound_json
from cost_model_mix.storage import write_json

DECISION_FIELDS = ('request_hash','mode','selected_candidate','best_candidate_set','selection_layer',
                   'calls','comparison_count','unjudged_layouts','layer_rankings','candidate_dispositions',
                   'partial_order','promotions','ttgir_pruned_candidates','winner_scope',
                   'full_pool_optimality_supported','not_proven_unique_winner')
EXECUTION_METADATA = {'analysis_seconds','cache_hit','analysis_invoked','analysis_source','opened_files','model_conditions'}


def audit(saved, current):
    saved, current = Path(saved).resolve(), Path(current).resolve()
    checked, differences = [], []
    for path in sorted(current.rglob('*.json')):
        rel = path.relative_to(current)
        before, old_hash = read_bound_json(saved/rel)
        after, new_hash = read_bound_json(path)
        changed = [field for field in DECISION_FIELDS if before[field] != after[field]]
        scores = 0
        for layer in ('ttgir','isa'):
            if set(before['candidate_scores'][layer]) != set(after['candidate_scores'][layer]):
                changed.append(layer+':candidate-set')
                continue
            for cid, row in after['candidate_scores'][layer].items():
                previous = {key:value for key,value in before['candidate_scores'][layer][cid].items()
                            if key not in EXECUTION_METADATA}
                actual = {key:value for key,value in row.items() if key not in EXECUTION_METADATA}
                if previous != actual:
                    keys = sorted(key for key in set(previous)|set(actual) if previous.get(key) != actual.get(key))
                    changed.append(layer+':'+cid+':'+','.join(keys))
                scores += 1
        if changed:
            differences.append({'prediction':str(rel),'fields':changed})
        checked.append({'prediction':str(rel),'saved_sha256':old_hash,'current_sha256':new_hash,
                        'candidate_layer_scores_checked':scores})
    if not checked:
        raise ValueError('No live predictions to compare')
    return {'schema':'native-live-parity.v1','status':'passed' if not differences else 'changed',
            'saved_predictions':str(saved),'current_predictions':str(current), 'numeric_tolerance':0,
            'predictions_checked':len(checked), 'candidate_layer_scores_checked':sum(r['candidate_layer_scores_checked'] for r in checked),
            'checked':checked,'differences':differences,'execution_metadata_excluded':sorted(EXECUTION_METADATA),
            'scope':'only the listed live predictions; not a full-pool fresh quality run'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saved', required=True)
    parser.add_argument('--current', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    if Path(args.output).exists():
        parser.error('Immutable parity audit output already exists')
    result = audit(args.saved, args.current)
    write_json(args.output, result)
    print('status='+result['status']+' predictions='+str(result['predictions_checked'])+
          ' candidate_layer_scores='+str(result['candidate_layer_scores_checked']))
    raise SystemExit(0 if result['status']=='passed' else 1)
