"""Exact point-score selection; TTGIR and ISA are separate scoring domains."""
import math
from .storage import identity


def _valid(row):
    return (isinstance(row, dict) and row.get('status') == 'scored'
            and row.get('execution_status', 'completed') == 'completed'
            and type(row.get('score')) in (int, float)
            and math.isfinite(row['score']) and row['score'] >= 0)


def _tiers(ids, scores, resolution=0.):
    tiers = []
    for cid in sorted(ids, key=lambda cid: (scores[cid]['score'], cid)):
        if not tiers or scores[cid]['score'] != scores[tiers[-1][0]]['score']:
            tiers.append([])
        tiers[-1].append(cid)
    return tiers


def stops_operator(row, shared_input=False):
    return (row.get('reason_code') == 'runtime_data_dependent_control'
            and (row.get('failure_scope') == 'operator' or shared_input))


def shared_layer_input(candidates, layer):
    """The same record, call graph and request instance imply the same control."""
    specs = [item.get('layers', {}).get(layer) for item in candidates]
    return bool(specs and specs[0]) and all(spec == specs[0] for spec in specs[1:])


def select(request, score, mode='mix', resolution=0., *, score_batch=None, require_complete=False):
    if mode not in ('mix', 'ttgir-only', 'isa-only'):
        raise ValueError('Unsupported inference mode')
    if not math.isfinite(resolution) or resolution < 0:
        raise ValueError('Invalid legacy numeric resolution')
    candidates = {candidate['id']: candidate for candidate in request['candidates']}
    ids = list(candidates)
    stable = lambda cid: (candidates[cid]['layout_identity'], cid)
    scores = {'ttgir': {}, 'isa': {}}
    reasons = {'ttgir': {}, 'isa': {}}
    ranking = {}
    promotions = []
    stop = None
    incomplete = None

    def run(subset, layer):
        nonlocal stop, incomplete
        shared = shared_layer_input(candidates.values(), layer)
        if score_batch is not None:
            rows = score_batch([candidates[cid] for cid in subset], layer)
            if not isinstance(rows, dict) or set(rows) != set(subset):
                raise ValueError('Batch scoring must return exactly the requested candidates')
            scores[layer].update(rows)
        else:
            for cid in subset:
                row = scores[layer][cid] = score(candidates[cid], layer)
                if require_complete and row.get('execution_status', 'completed') != 'completed':
                    incomplete = {'candidate': cid, 'layer': layer, 'execution_status': row['execution_status'],
                                  'reason_code': row.get('reason_code', 'execution_failure'), 'reason': row.get('reason')}
                    return
                if stops_operator(row, shared):
                    break
        all_blocked = len(scores[layer]) == len(ids) and all(
            row.get('reason_code') == 'runtime_data_dependent_control' for row in scores[layer].values())
        for cid, row in scores[layer].items():
            if all_blocked or stops_operator(row, shared):
                stop = dict(candidate=cid, layer=layer, reason=row.get('reason'),
                            reason_code='runtime_data_dependent_control',
                            basis='all_candidates_analyzed' if all_blocked else
                                  'identical_layer_inputs' if shared else 'operator_scope')
                break

    def classify(layer):
        valid = [cid for cid, row in scores[layer].items() if _valid(row)]
        domains = {scores[layer][cid].get('comparability_key') for cid in valid}
        for cid, row in scores[layer].items():
            if cid not in valid or len(domains) > 1:
                reasons[layer][cid] = {
                    'layer': layer, 'status': row.get('status'),
                    'execution_status': row.get('execution_status', 'completed'),
                    'reason_code': 'incomparable_domains' if cid in valid else row.get('reason_code', 'insufficient_evidence'),
                    'reason': 'Unpriced graph contracts differ' if cid in valid else row.get('reason', 'No finite nonnegative cost')}
        if len(domains) > 1:
            valid = []
        ranking[layer] = _tiers(valid, scores[layer])
        return ranking[layer][0] if ranking[layer] else [], list(reasons[layer])

    layer = 'isa' if mode == 'isa-only' else 'ttgir'
    run(ids, layer)
    best, unknown = classify(layer)
    frontier=set(best+unknown)
    needs_native = mode == 'mix' and not stop and any(
        _valid(row) and row.get('native_refinement_required') for row in scores['ttgir'].values())
    if needs_native:
        # One graph alternative with uncaptured lowering is enough: mixing a
        # cohort-pruned subset and independently scored alternatives would
        # silently assume source dominance for the rest of this same pool.
        frontier.update(ids)
    elif mode == 'mix' and not stop:
        cohorts = {}
        unknown_ids = set(unknown)
        for cid, row in scores['ttgir'].items():
            if cid in unknown_ids or not _valid(row) or row.get('refinement_key') is None:
                continue
            key = identity(row['refinement_key'])
            group = cohorts.setdefault(key, [])
            if not group or row['score'] < scores['ttgir'][group[0]]['score']:
                cohorts[key] = [cid]
            elif row['score'] == scores['ttgir'][group[0]]['score']:
                group.append(cid)
        for group in cohorts.values():
            frontier.update(group)
        baseline = request.get('baseline_id')
        if baseline in scores['ttgir']:
            frontier.add(baseline)
    if not stop and mode == 'mix' and (needs_native or len(frontier) != 1 or unknown):
        promoted = sorted(frontier, key=stable)
        reason = 'ownership_sensitive_lowering' if needs_native else 'physical_implementations_and_unscorable'
        promotions.append({'reason': reason, 'candidates': promoted})
        run(promoted, 'isa')
        layer = 'isa'
        best, unknown = classify(layer)
    stopped = stop or incomplete
    if stopped:
        best = []
        unknown = ids
    if incomplete:
        ranking[layer] = []
    calls = {current: len(rows) for current, rows in scores.items()}
    if stopped:
        for cid in ids:
            scores[layer].setdefault(cid, {'status': 'not_requested', 'score': None, 'layer': layer,
                'execution_status': 'completed', 'analysis_invoked': False,
                'analysis_source': 'operator-stop' if stop else 'ttgir-executor',
                'reason_code': stopped['reason_code'], 'reason': stopped['reason']})
    selected = min(best, key=stable) if best else None
    layer_choices = {name: min(tiers[0], key=stable) if tiers and not stop else None
                     for name, tiers in ranking.items()}
    dispositions = {}
    for cid in ids:
        state = ('operator_stopped' if stop else 'unjudged' if cid in unknown
                 else 'selected_execution_representative' if cid == selected
                 else 'tied_best' if cid in best else layer + '_ranked_nonbest'
                 if cid in scores[layer] else 'ttgir_pruned')
        dispositions[cid] = {'state': state,
            **{current: scores[current].get(cid, {}).get('status', 'not_requested') for current in scores},
            'eligibility_reasons': {current: reasons[current][cid] for current in reasons if cid in reasons[current]}}
    unjudged = {cid: dict(stopped, layer=layer) if stopped else reasons[layer][cid] for cid in unknown}
    counts = {current: {'score_requests': calls[current],
        'live_analyses': sum(bool(row.get('analysis_invoked', not row.get('cache_hit', False))) for row in rows.values()),
        'not_started': sum(row.get('status') == 'not_requested' for row in rows.values()),
        'cancelled': sum(row.get('execution_status') == 'cancelled' for row in rows.values()),
        'cache_hits': sum(bool(row.get('cache_hit')) for row in rows.values()),
        'timed_out': sum(row.get('execution_status') == 'timed_out' for row in rows.values()),
        'failed': sum(row.get('execution_status') == 'failed' for row in rows.values())}
        for current, rows in scores.items()}
    result = {'schema': 'mix-selection.v1', 'request_id': request['id'], 'request_hash': identity(request),
        'selection_strategy': 'independent-score', 'mode': mode, 'selected_candidate': selected,
        'best_candidate_set': sorted(best, key=stable), 'selection_layer': layer,
        'not_proven_unique_winner': len(best) != 1 or bool(unknown),
        'winner_scope': 'judged_subset' if unknown else 'full_pool_model_evidence',
        'full_pool_optimality_supported': bool(best) and not unknown,
        'selection_proof_obligations': {}, 'unjudged_layouts': unjudged,
        'candidate_scores': scores, 'candidate_dispositions': dispositions, 'layer_rankings': ranking,
        'layer_choices': layer_choices,
        'partial_order': {'edges': [], 'same_level_does_not_mean_tied': True, 'complete_total_order_claimed': False},
        'promotions': promotions, 'ttgir_pruned_candidates': [cid for cid in ids if layer == 'isa' and cid not in scores['isa']],
        'candidate_count': len(ids), 'comparison_count': 0,
        'calls': calls, 'analysis_counts': counts}
    if stop:
        result['operator_stop'] = stop
    if incomplete:
        result.update(execution_status='incomplete', execution_failure=incomplete, winner_scope='execution_incomplete')
    return result
