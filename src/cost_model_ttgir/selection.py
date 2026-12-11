"""TTGIR point scores and selection between unresolved scheduling scenarios."""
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


def prefer_lower_work(ranking, scores):
    """Use fewer independently priced resources within a response window.

    A local launch with an unresolved device order cannot distinguish
    schedules below one independently calibrated raw response. In that
    interval require a strict reduction in both whole-grid HBM service
    and front-end issue work. Keep nominal scores intact and disclose the
    choice; the rule is not an estimate of a statistical confidence band.
    """
    if not ranking or len(ranking) == 1:
        return ranking, None

    def work(cid):
        replay = scores[cid].get('stage_replay', ())
        return (replay[0] or {}).get('scheduling_comparison') if len(replay) == 1 else None

    heads = [(cid, work(cid)) for cid in ranking[0]]
    if any(summary is None for _, summary in heads):
        return ranking, None
    first, example = heads[0]
    for tier in ranking[1:]:
        point = scores[tier[0]]['score']
        gap = point - scores[first]['score']
        lower = []
        for cid in tier:
            summary = work(cid)
            # Ask whether one response of the later candidate can account
            # for its difference from the observed reference clock.
            if (summary is not None and gap <= summary['response_window_ticks']
                    and all(summary['hbm_service_ticks'] < row['hbm_service_ticks']
                            and summary['frontend_issue_ticks'] < row['frontend_issue_ticks'] for _, row in heads)):
                lower.append(cid)
        if lower:
            selected = set(lower)
            remainder = [[cid for cid in group if cid not in selected] for group in ranking]
            return [lower, *(group for group in remainder if group)], {
                'nominal_best_candidates': [cid for cid, _ in heads],
                'nominal_gap_ticks': gap,
                'candidate_response_windows_ticks': {cid: work(cid)['response_window_ticks'] for cid in lower},
                'nominal_reference': example,
                'basis': 'lower HBM and issue work inside the independently priced response window',
            }
    return ranking, None


def stops_operator(row, shared_input=False):
    return (row.get('reason_code') == 'runtime_data_dependent_control'
            and (row.get('failure_scope') == 'operator' or shared_input))


def shared_input(candidates):
    """The same record, call graph and request instance imply the same control."""
    specs = [item['ttgir'] for item in candidates]
    return bool(specs and specs[0]) and all(spec == specs[0] for spec in specs[1:])



def _budget_stages(row):
    return tuple(i for i, stage in enumerate(row.get('stage_replay', ()))
                 if stage and stage.get('device_budget_limited'))


def _common_replay_costs(scores, ids):
    """Compare identical clock scopes to shortlist retries, without ranking by them."""
    rows = {cid: scores[cid].get('stage_replay', ()) for cid in ids}
    if len({len(stages) for stages in rows.values()}) != 1:
        return {}
    totals = dict.fromkeys(ids, 0.)
    for index in range(len(next(iter(rows.values())))):
        stages = {cid: rows[cid][index] or {} for cid in ids}
        local_scope = {(stage.get('local_mode'), stage.get('local_detail'), stage.get('hbm_service_scene'))
                       for stage in stages.values()}
        use_local = len(local_scope) == 1 and all('common_local_ticks' in stage for stage in stages.values())
        for cid, stage in stages.items():
            totals[cid] += max(stage.get('common_grid_service_ticks', 0.),
                               stage['common_local_ticks'] if use_local else 0.)
    return totals


def refine_replay(scores, ids, candidates, refine, stable):
    """Retry only head contenders whose joint device schedule hit the event limit."""
    limited = {cid: stages for cid in ids if (stages := _budget_stages(scores[cid]))}
    if len(ids) < 2 or not limited:
        return None, {}, False
    from .core.calendar import DEVICE_REFINEMENT_EVENT_BUDGET
    common = _common_replay_costs(scores, ids)
    report = {'screen_clock': 'same-scope local and grid service where available; grid service otherwise',
              'affected_candidates': len(limited), 'event_budget_per_stage': DEVICE_REFINEMENT_EVENT_BUDGET,
              'attempts': []}
    # Count stage occurrences so a multi-kernel plan cannot multiply the
    # additional replay budget. Ordinary fully priced stages keep their budget.
    retries_left = 4
    pending = set(limited)
    full = set(ids) - pending

    def reference():
        return min((scores[cid]['score'] for cid in full), default=math.inf)

    while pending and refine is not None and retries_left:
        competitive = [cid for cid in pending if scores[cid]['score'] <= reference()]
        if competitive:
            choices = competitive
        elif not report['attempts']:
            # One check in the opposite direction catches an envelope that
            # overstates cost by omitting a favorable device/cache schedule.
            choices = pending
        else:
            break
        cid = min(choices, key=lambda key: (common.get(key, math.inf), scores[key]['score'], stable(key)))
        pending.remove(cid)
        stages = limited[cid]
        replay = scores[cid]['stage_replay']
        if len(stages) > retries_left or any(
                replay[i].get('required_device_events', 0) > DEVICE_REFINEMENT_EVENT_BUDGET for i in stages):
            continue
        retries_left -= len(stages)
        refined = refine(candidates[cid], stages)
        if refined is None:
            report['deadline_reached'] = True
            break
        record = {'candidate': cid, 'stages': list(stages), 'original_score': scores[cid]['score'],
                  'common_clock_ticks': common.get(cid)}
        report['attempts'].append(record)
        if not _valid(refined) or refined.get('comparability_key') != scores[cid].get('comparability_key'):
            record['outcome'] = refined.get('reason_code', 'refinement_failed')
            continue
        record['refined_score'] = refined['score']
        record['replayed_device_events'] = sum((stage or {}).get('device_replayed_events', 0)
                                               for stage in refined.get('stage_replay', ()))
        scores[cid] = refined
        if _budget_stages(refined):
            record['outcome'] = 'budget_limited'
        else:
            record['outcome'] = 'resolved'
            full.add(cid)

    unresolved = {cid: {'status': scores[cid]['status'], 'execution_status': 'completed',
                        'reason_code': 'replay_precision_unresolved',
                        'reason': 'The joint device clock is missing or partitioned by the event budget'}
                  for cid in limited if cid not in full}
    # Coarse point prices need not be lower bounds: joint replay can reveal
    # delayed ports, or remove a cold RAW bound. Keep missed contenders out
    # of the judged pool even when their point price is behind the leader.
    suspend = any(scores[cid]['score'] <= reference() for cid in unresolved)
    report['unresolved_candidates'] = len(unresolved)
    report['competitive_unresolved'] = suspend
    return report, unresolved, suspend


def refine_residency(ranking, scores, candidates, refine):
    """Test the unpacked and packed VGPR scenarios at the launch's admission step."""
    ordered = [cid for tier in ranking for cid in tier]
    if len(ordered) < 2:
        return None, False
    affected = {cid: stages for cid in ordered if (stages := tuple(
        i for i, stage in enumerate(scores[cid].get('stage_replay', ()))
        if stage and stage.get('residency', {}).get('changes_launch_admission')))}
    if not affected:
        return None, False
    shortlist = dict.fromkeys((*ranking[0], ordered[1], next(iter(affected))))
    envelopes = {cid: (scores[cid]['score'], scores[cid]['score']) for cid in shortlist}
    report = {'pressure_scenarios': 'unpacked and packed SSA liveness; allocator and spill state unknown',
              'admission_sensitive_candidates': len(affected), 'attempts': []}
    unresolved = set(affected) & shortlist.keys()
    remaining = 4
    for cid in shortlist:
        stages = affected.get(cid, ())
        if not stages or len(stages) > remaining or refine is None:
            continue
        remaining -= len(stages)
        nominal = scores[cid]
        replay = nominal['stage_replay']
        raised = tuple(i for i, stage in enumerate(replay) if stage and 'device_event_budget' in stage)
        alternate = refine(candidates[cid], raised, packed_stages=stages)
        if alternate is None:
            break
        attempt = {'candidate': cid, 'stages': list(stages), 'point_score': nominal['score']}
        report['attempts'].append(attempt)
        if (not _valid(alternate) or _budget_stages(alternate)
                or alternate.get('comparability_key') != nominal.get('comparability_key')):
            attempt['outcome'] = 'unresolved_alternate'
            continue
        changes = [alternate['stage_replay'][i]['point_ticks'] - replay[i]['point_ticks'] for i in stages]
        envelopes[cid] = (math.fsum((nominal['score'], *(min(0., change) for change in changes))),
                          math.fsum((nominal['score'], *(max(0., change) for change in changes))))
        attempt['packed_score'] = alternate['score']
        attempt['tested_scenario_extrema'] = envelopes[cid]
        attempt['outcome'] = 'priced'
        unresolved.remove(cid)
    head = ordered[0]
    sensitive = any(envelopes[cid][0] <= envelopes[head][1]
                    and (envelopes[cid][0] != envelopes[cid][1] or envelopes[head][0] != envelopes[head][1])
                    for cid in shortlist if cid != head)
    report['order_sensitive'] = sensitive
    report['unverified_contenders'] = len(unresolved)
    report['untested_admission_sensitive_candidates'] = len(set(affected) - shortlist.keys())
    return report, sensitive


def compare_opaque_traffic(ranking, scores):
    """Test the feasible-traffic order against the same local clocks."""
    if not ranking or sum(map(len, ranking)) < 2:
        return None, False
    points = {}
    changed = 0
    for cid in (item for tier in ranking for item in tier):
        row = scores[cid]
        delta = [stage['opaque_traffic']['proved_backing_score'] - stage['point_ticks']
                 for stage in row.get('stage_replay', ()) if stage and 'opaque_traffic' in stage]
        points[cid] = math.fsum((row['score'], *delta))
        changed += points[cid] != row['score']
    if not changed:
        return None, False
    minimum = min(points.values())
    leaders = {cid for cid, cost in points.items() if cost == minimum}
    nominal = set(ranking[0])
    sensitive = nominal != leaders
    report = {'order_sensitive': sensitive, 'layouts_with_distinct_clock': changed,
              'feasible_traffic_leaders': sorted(nominal), 'proved_backing_leaders': sorted(leaders),
              'contenders': {cid: {'feasible_traffic_ticks': scores[cid]['score'], 'proved_backing_ticks': points[cid]}
                             for cid in sorted(nominal | leaders)},
              'basis': 'Same local replay in both scenarios; path and lane/address evidence change only backing service'}
    return report, sensitive

def select(request, score, *, score_batch=None, refine=None, require_complete=False):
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
    stopped = stop or failure
    comparison = None
    refinement = None
    suspend = False
    if not stopped and not incomparable:
        refinement, unresolved, suspend = refine_replay(scores, valid, candidates, refine, stable)
        reasons.update(unresolved)
        if suspend:
            reasons.update({cid: {'status': scores[cid]['status'], 'execution_status': 'completed',
                                  'reason_code': 'replay_precision_unresolved',
                                  'reason': 'A competing layout still lacks a comparable device replay'}
                            for cid in valid - reasons.keys()})
    ranking = _tiers(valid - reasons.keys(), scores) if not (incomparable or stopped or suspend) else []
    occupancy, occupancy_sensitive = refine_residency(ranking, scores, candidates, refine)
    traffic, traffic_sensitive = compare_opaque_traffic(ranking, scores)
    if occupancy_sensitive or traffic_sensitive:
        code = 'opaque_traffic_order_sensitive' if traffic_sensitive else 'residency_scenario_order_sensitive'
        reason = ('Layout order depends on unproved backing traffic' if traffic_sensitive else
                  'Layout order changes across the tested CTA residency scenarios')
        reasons.update({cid: {'status': scores[cid]['status'], 'execution_status': 'completed',
                              'reason_code': code, 'reason': reason}
                        for tier in ranking for cid in tier})
        ranking = []
    if not stopped and not reasons:
        ranking, comparison = prefer_lower_work(ranking, scores)
    best = ranking[0] if ranking else []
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
              'not_proven_unique_winner': len(best) != 1 or bool(unknown) or comparison is not None,
              'winner_scope': 'judged_subset' if unknown else 'full_pool_model_evidence',
              'full_pool_optimality_supported': bool(best) and not unknown,
              'unjudged_layouts': unknown, 'candidate_scores': scores, 'candidate_dispositions': dispositions,
              'ranking': ranking, 'analysis_counts': counts}
    if comparison is not None:
        result['scheduling_comparison'] = comparison
    if refinement is not None:
        result['replay_refinement'] = refinement
        counts['replay_refinements'] = len(refinement['attempts'])
    if suspend:
        result['winner_scope'] = 'unresolved_replay_precision'
    if occupancy is not None:
        result['residency_refinement'] = occupancy
        counts['residency_refinements'] = len(occupancy['attempts'])
        if occupancy_sensitive:
            result['winner_scope'] = 'unresolved_residency_scenario'
        elif occupancy['unverified_contenders'] or occupancy['untested_admission_sensitive_candidates']:
            result.update(winner_scope='tested_residency_scenarios', full_pool_optimality_supported=False,
                          not_proven_unique_winner=True)
    if traffic is not None:
        result['opaque_traffic_comparison'] = traffic
        if traffic_sensitive:
            result['winner_scope'] = 'unresolved_opaque_traffic'
        elif result['winner_scope'] == 'full_pool_model_evidence':
            result.update(winner_scope='tested_backing_scenarios', full_pool_optimality_supported=False,
                          not_proven_unique_winner=True)
    if stop:
        result['operator_stop'] = stop
    if failure:
        result.update(execution_status='incomplete', execution_failure=failure, winner_scope='execution_incomplete')
    return result
