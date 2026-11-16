"""Timing-blind shortlist selection over independent layer scores."""
import math
from .storage import identity


def _valid(row):
    valid=row.get('status') == 'scored' and isinstance(row.get('score'), (int, float)) and not isinstance(row['score'], bool) and math.isfinite(row['score'])
    if valid and 'score_bounds' in row:
        bounds=row['score_bounds']
        if not isinstance(bounds,dict):return False
        lo=bounds.get('lower');hi=bounds.get('upper')
        valid=all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in (lo,hi)) and 0<=lo<=row['score']<=hi
    return valid


def _interval(row):
    bounds=row.get('score_bounds',{})
    return bounds.get('lower',row['score']),bounds.get('upper',row['score'])


def _tiers(ids, scores, resolution):
    ordered = sorted(ids, key=lambda x: (scores[x]['score'], x))
    tiers = []
    for cid in ordered:
        if not tiers or abs(scores[cid]['score'] - scores[tiers[-1][0]]['score']) > resolution:
            tiers.append([cid])
        else:
            tiers[-1].append(cid)
    return tiers


def _frontier(ids, scores, resolution):
    """Source-supported witnesses are alternatives, NOT an error scale factor.

    Pruning must hold against every retained representative in every witness.
    Ambiguous nonwinners are promoted as unresolved, never silently discarded.
    """
    policies = sorted({p for cid in ids for p in scores[cid].get('witness_scores', {})})
    if not policies:
        return _tiers(ids, scores, resolution), []
    def value(cid, policy):
        return scores[cid].get('witness_scores', {}).get(policy, scores[cid]['score'])
    winners = set()
    for policy in policies:
        best = min(value(cid, policy) for cid in ids)
        winners.update(cid for cid in ids if value(cid, policy) <= best + resolution)
    worst_retained = {p:max(value(w,p) for w in winners) for p in policies}
    ambiguous = []
    retained = []
    for cid in ids:
        if cid in winners:
            retained.append(cid)
        elif all(value(cid, p) > worst_retained[p] + resolution for p in policies):
            retained.append(cid)
        else:
            ambiguous.append(cid)
    tiers = _tiers([c for c in retained if c not in winners], scores, resolution)
    return [sorted(winners)] + tiers, ambiguous


def select(request,score,mode='mix',resolution=1e-9,*,score_batch=None):
    """score(candidate, layer) is called at most once per candidate/layer."""
    if mode not in ('mix', 'ttgir-only', 'isa-only'):
        raise ValueError('native ranking supports only mix, ttgir-only, isa-only')
    if not math.isfinite(resolution) or resolution < 0:
        raise ValueError('numeric resolution must be finite and nonnegative')
    candidates = {c['id']: c for c in request['candidates']}
    ids = list(candidates)
    stable = lambda cid: (candidates[cid]['layout_identity'], cid)
    scores = {'ttgir': {}, 'isa': {}}
    calls = {'ttgir': 0, 'isa': 0}
    promotions = []
    edges = []
    ranking = {}
    unresolved = set()
    eligibility_reasons = {'ttgir':{},'isa':{}}
    def run(cid, layer):
        if cid not in scores[layer]:
            scores[layer][cid] = score(candidates[cid], layer)
            calls[layer] += 1
        return scores[layer][cid]
    def run_batch(subset, layer):
        missing = [cid for cid in subset if cid not in scores[layer]]
        if score_batch is None:
            for cid in missing: run(cid, layer)
        elif missing:
            rows = score_batch([candidates[cid] for cid in missing], layer)
            if not isinstance(rows, dict) or set(rows) != set(missing):
                raise ValueError('Batch scoring must return the exact candidate set')
            for cid in missing:
                scores[layer][cid] = rows[cid]
                calls[layer] += 1
    def classify(layer, subset):
        valid = [cid for cid in subset if _valid(scores[layer][cid])]
        invalid = [cid for cid in subset if cid not in valid]
        for cid in invalid:
            row=scores[layer][cid]
            eligibility_reasons[layer][cid]={'reason_code':row.get('reason_code','insufficient_evidence'),
                'reason':row.get('reason','no valid finite single-candidate cost')}
        domains = {scores[layer][cid].get('comparability_key') for cid in valid}
        if len(domains) > 1:
            # Missing additive terms do not get zero prices or arbitrary class
            # preferences. All incomparable candidates need further evidence.
            for cid in valid:
                eligibility_reasons[layer][cid]={'reason_code':'incomparable_domains',
                    'reason':'Unpriced additive contracts differ; their finite hardware costs cannot be mixed'}
            return [], sorted(set(invalid + valid)), []
        if not valid:
            return [], invalid, []
        tiers, ambiguous = _frontier(valid, scores[layer], resolution)
        envelope_ambiguous=[]
        if layer=='ttgir' and any('score_bounds' in scores[layer][cid] for cid in valid):
            ceiling=min(_interval(scores[layer][cid])[1] for cid in valid)
            winners=set(tiers[0]) if tiers else set()
            envelope_ambiguous=[cid for cid in valid if cid not in winners and _interval(scores[layer][cid])[0]<=ceiling+resolution]
            ambiguous=sorted(set(ambiguous)|set(envelope_ambiguous))
            filtered=[]
            for group in tiers:
                retained=[cid for cid in group if cid not in ambiguous]
                if retained:filtered.append(retained)
            tiers=filtered
        for cid in ambiguous:
            eligibility_reasons[layer][cid]=({'reason_code':'hardware_service_envelope_overlap',
                'reason':'Source/primitive lower bound does not exceed a feasible representative upper bound; point-score ordering cannot eliminate this candidate'}
                if cid in envelope_ambiguous else {'reason_code':'backend_witness_ambiguity',
                'reason':'Source-supported backend witnesses do not prove elimination by every retained representative'})
        # Layer-local nominal score ordering is diagnostic, not a cross-layer
        # total order. Export only witness-stable adjacent relations.
        proof_edges = []
        for a, b in zip(tiers, tiers[1:]):
            for x in a:
                for y in b:
                    px = scores[layer][x].get('witness_scores', {})
                    py = scores[layer][y].get('witness_scores', {})
                    policies = set(px) | set(py)
                    if layer=='ttgir' and _interval(scores[layer][x])[1]>=_interval(scores[layer][y])[0]-resolution:continue
                    if all(px.get(p, scores[layer][x]['score']) < py.get(p, scores[layer][y]['score']) - resolution for p in policies):
                        proof_edges.append([x, y])
        return tiers, invalid + ambiguous, proof_edges
    if mode != 'isa-only':
        run_batch(ids, 'ttgir')
        tiers, unknown, local_edges = classify('ttgir', ids)
        ranking['ttgir'] = tiers
        edges += local_edges
        if mode == 'ttgir-only' or (not unknown and tiers and len(tiers[0]) == 1):
            best = tiers[0] if tiers else []
            unresolved.update(unknown)
            layer = 'ttgir'
        else:
            initial = tiers[0] if tiers else []
            # Refine the most promising frontier first. Ordering promotions by
            # the upper layer's own point is budget-neutral for the ranking
            # contract: every promoted candidate still receives the same ISA
            # evidence, and unreached candidates stay disclosed as unjudged.
            def _promise(cid):
                point = scores['ttgir'][cid].get('score')
                return (0, point, cid) if isinstance(point,(int,float)) and math.isfinite(point) else (1, 0., cid)
            run_batch(sorted(set(initial + unknown), key=_promise), 'isa')
            promotions.append({'reason': 'ttgir_best_and_unresolved', 'candidates': sorted(set(initial + unknown))})
            itiers, iunknown, iedges = classify('isa', list(scores['isa']))
            ranking['isa'] = itiers
            edges += iedges
            unresolved.update(iunknown)
            best = itiers[0] if itiers else []
            layer = 'isa'
            if tiers and tiers[0] and not all(_valid(scores['isa'].get(c)) for c in tiers[0]):
                # The refinement did not cover the upper-layer winner: an ISA
                # score for some other candidate is a different comparability
                # domain, not a proved win over an unrefined winner. A partial
                # refinement cannot demote the upper-layer frontier; keep its
                # complete ordering. ISA eligibility is a separate fact from
                # eligibility at the retained TTGIR selection layer.
                best=tiers[0];layer='ttgir'
                unresolved=set(unknown)
            elif not best and tiers:
                # A failed refinement cannot turn an available upper-layer
                # model result into a proved loss. Keep its complete frontier
                # and retain native failures in the per-layer dispositions.
                best=tiers[0];layer='ttgir'
                unresolved=set(unknown)
    else:
        run_batch(ids, 'isa')
        tiers, unknown, local_edges = classify('isa', ids)
        ranking['isa'] = tiers
        edges += local_edges
        unresolved.update(unknown)
        best = tiers[0] if tiers else []
        layer = 'isa'
    selected = min(best, key=stable) if best else None
    def reason(current, cid):
        row=scores[current][cid]
        return dict(eligibility_reasons[current][cid],layer=current,
                    status=row.get('status'),execution_status=row.get('execution_status','completed'))
    # Unjudged always refers to the selection layer. Refinement failures must
    # never invalidate a winner whose score is valid at that layer.
    reasons = {cid: reason(layer,cid)
               for cid in sorted(unresolved)}
    dispositions={}
    for cid in ids:
        if cid in unresolved:state='unjudged'
        elif cid==selected:state='selected_execution_representative'
        elif cid in best:state='tied_best'
        elif cid in scores[layer]:state=layer+'_ranked_nonbest'
        elif cid in scores['ttgir']:state='ttgir_pruned'
        else:state='not_analyzed'
        dispositions[cid]={'state':state,'ttgir':scores['ttgir'].get(cid,{}).get('status','not_requested'),
                           'isa':scores['isa'].get(cid,{}).get('status','not_requested'),
                           'eligibility_reasons':{current:reason(current,cid) for current in scores
                                                  if cid in eligibility_reasons[current]}}
    analysis_counts={l:{'score_requests':calls[l],
        'live_analyses':sum(bool(r.get('analysis_invoked',not r.get('cache_hit',False))) for r in scores[l].values()),
        'cache_hits':sum(bool(r.get('cache_hit',False)) for r in scores[l].values()),
        'timed_out':sum(r.get('execution_status')=='timed_out' for r in scores[l].values()),
        'failed':sum(r.get('execution_status')=='failed' for r in scores[l].values())} for l in scores}
    obligations={}
    for current,records in scores.items():
        for cid,row in records.items():
            semantics=row.get('analysis_semantics',{})
            proof_reasons=[]
            if semantics.get('runtime_data_bounds'):proof_reasons.append('runtime execution is a feasible-path/predicate bound, not a known activation pattern')
            if semantics.get('unmatched_memory_service'):proof_reasons.append('opcode-specific bandwidth condition is unmeasured; byte-channel lower bound retained')
            if proof_reasons:obligations.setdefault(cid,{})[current]=proof_reasons
    if layer=='ttgir':
        for cid in eligibility_reasons['isa']:
            obligations.setdefault(cid,{}).setdefault('isa',[]).append(
                'ISA refinement unavailable; selection retains TTGIR evidence')
    return {'schema': 'mix-selection.v1', 'request_id': request['id'], 'request_hash': identity(request),
            'selection_strategy': 'independent-score', 'mode': mode, 'selected_candidate': selected,
            'best_candidate_set': sorted(best, key=stable), 'selection_layer': layer,
            'not_proven_unique_winner': len(best) != 1 or bool(unresolved) or bool(obligations),
            'winner_scope': 'judged_subset' if unresolved else 'conditional_hardware_model' if obligations else 'full_pool_model_evidence',
            'full_pool_optimality_supported': bool(best) and not unresolved and not obligations,
            'selection_proof_obligations':obligations,
            'unjudged_layouts': reasons, 'candidate_scores': scores, 'layer_rankings': ranking,
            'candidate_dispositions':dispositions,'analysis_counts':analysis_counts,
            'partial_order': {'edges': edges, 'same_level_does_not_mean_tied': True, 'complete_total_order_claimed': False},
            'promotions': promotions, 'ttgir_pruned_candidates': [cid for cid in ids if cid not in scores['isa'] and layer == 'isa'],
            'candidate_count': len(ids), 'comparison_count': 0, 'calls': calls}
