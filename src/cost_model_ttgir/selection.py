"""Exact TTGIR point-score selection for a complete candidate pool."""
import math

from .storage import identity

SELECTION_SCHEMA = 'ttgir-selection.v1'


def _valid(row):
    return (isinstance(row, dict) and row.get('status') == 'scored'
            and row.get('execution_status', 'completed') == 'completed'
            and type(row.get('score')) in (int, float)
            and math.isfinite(row['score']) and row['score'] >= 0)


def _tiers(ids, scores):
    tiers = []
    for cid in sorted(ids, key=lambda cid: (scores[cid]['score'], cid)):
        if not tiers or scores[cid]['score'] != scores[tiers[-1][0]]['score']:
            tiers.append([])
        tiers[-1].append(cid)
    return tiers


def stops_operator(row, shared_input=False):
    return (row.get('reason_code') == 'runtime_data_dependent_control'
            and (row.get('failure_scope') == 'operator' or shared_input))


def shared_input(candidates):
    """The same record, call graph and request instance imply the same control."""
    specs = [item['ttgir'] for item in candidates]
    return bool(specs and specs[0]) and all(spec == specs[0] for spec in specs[1:])


def select(request, score, *, score_batch=None, require_complete=False):
    candidates = {candidate['id']: candidate for candidate in request['candidates']}
    ids = list(candidates)
    stable = lambda cid: (candidates[cid]['layout_identity'], cid)
    shared = shared_input(candidates.values())
    scores = {}
    stop = failure = None
    if score_batch is not None:
        rows = score_batch(list(candidates.values()))
        if not isinstance(rows, dict) or set(rows) != set(ids):
            raise ValueError('Batch scoring must return exactly the requested candidates')
        scores = {cid: rows[cid] for cid in ids}
    else:
        for cid, candidate in candidates.items():
            row = scores[cid] = score(candidate)
            if (require_complete and row.get('execution_status', 'completed') != 'completed') or stops_operator(row, shared):
                break

    all_blocked = len(scores) == len(ids) and all(
        row.get('reason_code') == 'runtime_data_dependent_control' for row in scores.values())
    for cid, row in scores.items():
        if require_complete and row.get('execution_status', 'completed') != 'completed':
            failure = dict(candidate=cid, execution_status=row['execution_status'],
                           reason_code=row.get('reason_code', 'execution_failure'), reason=row.get('reason'))
            break
        if all_blocked or stops_operator(row, shared):
            stop = dict(candidate=cid, reason=row.get('reason'), reason_code='runtime_data_dependent_control',
                        basis='all_candidates_analyzed' if all_blocked else
                              'identical_ttgir_inputs' if shared else 'operator_scope')
            break

    valid = {cid for cid, row in scores.items() if _valid(row)}
    incomparable = len({scores[cid].get('comparability_key') for cid in valid}) > 1
    reasons = {cid: {'status': row.get('status'), 'execution_status': row.get('execution_status', 'completed'),
                     'reason_code': 'incomparable_domains' if cid in valid else row.get('reason_code', 'insufficient_evidence'),
                     'reason': 'Unpriced graph contracts differ' if cid in valid else row.get('reason', 'No finite nonnegative cost')}
               for cid, row in scores.items() if cid not in valid or incomparable}
    ranking = _tiers(valid, scores) if not (incomparable or failure) else []
    stopped = stop or failure
    best = ranking[0] if ranking and not stopped else []
    unknown = dict.fromkeys(ids, stopped) if stopped else reasons
    selected = min(best, key=stable) if best else None
    calls = len(scores)
    if stopped:
        for cid in ids:
            scores.setdefault(cid, {'status': 'not_requested', 'score': None,
                                    'execution_status': 'completed', 'analysis_invoked': False,
                                    'analysis_source': 'operator-stop' if stop else 'ttgir-executor',
                                    'reason_code': stopped['reason_code'], 'reason': stopped['reason']})
    dispositions = {cid: {'state': ('operator_stopped' if stop else 'unjudged' if cid in unknown
                                    else 'selected_execution_representative' if cid == selected
                                    else 'tied_best' if cid in best else 'ranked_nonbest'),
                          'status': scores[cid]['status'],
                          **({'eligibility_reason': reasons[cid]} if cid in reasons else {})}
                    for cid in ids}
    counts = {'score_requests': calls,
              'live_analyses': sum(bool(row.get('analysis_invoked', not row.get('cache_hit', False))) for row in scores.values()),
              'not_started': sum(row['status'] == 'not_requested' for row in scores.values()),
              'cancelled': sum(row.get('execution_status') == 'cancelled' for row in scores.values()),
              'cache_hits': sum(bool(row.get('cache_hit')) for row in scores.values()),
              'timed_out': sum(row.get('execution_status') == 'timed_out' for row in scores.values()),
              'failed': sum(row.get('execution_status') == 'failed' for row in scores.values())}
    result = {'schema': SELECTION_SCHEMA, 'request_id': request['id'], 'request_hash': identity(request),
              'selection_strategy': 'independent-score', 'selected_candidate': selected,
              'best_candidate_set': sorted(best, key=stable), 'candidate_count': len(ids),
              'not_proven_unique_winner': len(best) != 1 or bool(unknown),
              'winner_scope': 'judged_subset' if unknown else 'full_pool_model_evidence',
              'full_pool_optimality_supported': bool(best) and not unknown,
              'unjudged_layouts': unknown, 'candidate_scores': scores, 'candidate_dispositions': dispositions,
              'ranking': ranking, 'analysis_counts': counts}
    if stop:
        result['operator_stop'] = stop
    if failure:
        result.update(execution_status='incomplete', execution_failure=failure, winner_scope='execution_incomplete')
    return result
