"""Offline relation/retention audit; no timing label enters model inference.

Direct sample envelope separation is an observed-evidence criterion, NOT a
fabricated confidence interval. Point-only and <=3% relations remain separate.
Reachability is computed independently per layer/comparability domain.
"""
import math
from itertools import combinations
from ..selection import _valid


def layer_edges(prediction, layer):
    scores=prediction.get('candidate_scores',{}).get(layer,{})
    edges=[];tiers=prediction.get('layer_rankings',{}).get(layer,[])
    for left,right in zip(tiers,tiers[1:]):
        for a in left:
            for b in right:
                x,y=scores.get(a,{}),scores.get(b,{})
                if not (_valid(x) and _valid(y)) or x.get('comparability_key')!=y.get('comparability_key'):continue
                px,py=x.get('witness_scores',{}),y.get('witness_scores',{})
                policies=set(px)|set(py)
                resolution=prediction.get('effective_prediction_config',{}).get('numeric_resolution',1e-9)
                if all(px.get(p,x['score']) < py.get(p,y['score'])-resolution for p in policies):edges.append((a,b))
    return edges


def reachability(edges):
    graph={}
    for a,b in edges:graph.setdefault(a,set()).add(b)
    out={}
    for root in graph:
        seen=set();pending=list(graph[root])
        while pending:
            v=pending.pop()
            if v in seen:continue
            seen.add(v);pending.extend(graph.get(v,()))
        out[root]=seen
    return out


def audit_relations(prediction, costs, samples=None, tolerance=.03):
    if not costs or any(not isinstance(v,(float,int)) or not math.isfinite(v) or v<=0 for v in costs.values()):
        raise ValueError('Positive finite same-instance truth required')
    samples=samples or {};best=min(costs.values());true_best={c for c,t in costs.items() if t==best}
    near={c for c,t in costs.items() if t<=best*(1+tolerance)+1e-12}
    pair_classes={};pair_counts={'small_gap':0,'point_only':0,'sample_separated':0}
    for a,b in combinations(sorted(costs),2):
        fast,slow=(a,b) if costs[a]<costs[b] else (b,a)
        gap=costs[slow]/costs[fast]-1
        if gap<=tolerance:kind='small_gap'
        else:
            x,y=samples.get(fast),samples.get(slow)
            valid=lambda xs: bool(xs) and all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in xs)
            kind='sample_separated' if valid(x) and valid(y) and max(x)<min(y) else 'point_only'
        pair_counts[kind]+=1;pair_classes[a,b]=(fast,slow,kind)
    layers={}
    for layer in ('ttgir','isa'):
        reachable=reachability(layer_edges(prediction,layer));counts={k:{'eligible':v,'judged':0,'correct':0,'contradictory':0} for k,v in pair_counts.items()}
        optimal={'eligible':0,'judged':0,'correct':0}
        for (a,b),(fast,slow,kind) in pair_classes.items():
            forward=slow in reachable.get(fast,set());reverse=fast in reachable.get(slow,set())
            c=counts[kind]
            if forward and reverse:c['contradictory']+=1;continue
            if kind=='sample_separated' and ({a,b}&true_best):
                optimal['eligible']+=1
                if forward or reverse:optimal['judged']+=1;optimal['correct']+=int(forward)
            if forward or reverse:c['judged']+=1;c['correct']+=int(forward)
        for c in list(counts.values())+[optimal]:
            c['coverage']=c['judged']/c['eligible'] if c['eligible'] else None
            c['direction_accuracy']=c['correct']/c['judged'] if c['judged'] else None
        layers[layer]={'relations':counts,'true_best_incident_separated_relations':optimal,'edge_count':len(layer_edges(prediction,layer))}
    scores=prediction.get('candidate_scores',{})
    promoted=set(scores.get('isa',{}));returned=set(prediction.get('best_candidate_set',[]))
    eliminated={cid for cid,row in scores.get('ttgir',{}).items() if _valid(row) and cid not in promoted and cid not in returned}
    selected=prediction.get('selected_candidate')
    return {'candidate_count':len(costs),'selected_candidate':selected,'returned':selected is not None,
        'selected_regret':max(0.,costs[selected]/best-1) if selected in costs else None,
        'near_optimal_success':selected in near,'true_best':sorted(true_best),'near_optimal':sorted(near),
        'ttgir_eliminated_true_best':sorted(eliminated&true_best),'ttgir_eliminated_near_optimal':sorted(eliminated&near),
        'initial_promotion_kept_true_best':sorted(set((prediction.get('promotions') or [{}])[0].get('candidates',[]))&true_best),
        'returned_set_kept_true_best':sorted(returned&true_best),'returned_set_kept_near_optimal':sorted(returned&near),
        'pair_evidence_counts':pair_counts,'layers':layers,
        'evidence_policy':'raw direct-sample envelopes strictly separated; not a confidence interval; indirect point estimates are point_only'}
