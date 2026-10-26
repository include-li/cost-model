"""Evidence-only pairwise graph ranking. A topological layer is not a tie."""
from collections import defaultdict

def cycles(nodes, relations):
    edges = defaultdict(set)
    for r in relations:
        if r['relation'] == 'left_better': edges[r['left']].add(r['right'])
        elif r['relation'] == 'right_better': edges[r['right']].add(r['left'])
    index = {}; low = {}; stack = []; active = set(); result = []
    def visit(v):
        index[v] = low[v] = len(index); stack.append(v); active.add(v)
        for w in edges[v]:
            if w not in index: visit(w); low[v] = min(low[v], low[w])
            elif w in active: low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop(); active.remove(w); comp.append(w)
                if w == v: break
            if len(comp) > 1: result.append(sorted(comp))
    for v in nodes:
        if v not in index: visit(v)
    return result

def derive(nodes, relations):
    conflicts = cycles(nodes, relations); conflicted = {n for c in conflicts for n in c}
    outgoing = defaultdict(set); incoming = defaultdict(set)
    for r in relations:
        if r['relation'] not in ('left_better', 'right_better'): continue
        better, worse = (r['left'], r['right']) if r['relation'] == 'left_better' else (r['right'], r['left'])
        # A relation touching an unresolved SCC cannot establish a global order.
        if better in conflicted or worse in conflicted: continue
        outgoing[better].add(worse); incoming[worse].add(better)
    remaining = set(nodes); levels = []
    while remaining:
        level = sorted(n for n in remaining if not (incoming[n] & remaining))
        if not level: break
        levels.append(level); remaining -= set(level)
    return {'partial_order': {'levels': levels, 'same_level_does_not_mean_tied': True,
                              'edges': [[a,b] for a in nodes for b in sorted(outgoing[a])]},
            'best_candidate_set': sorted(n for n in nodes if not incoming[n]),
            'unresolved_pairs': [r for r in relations if r['relation'] in ('insufficient_evidence', 'conflict')],
            'indistinguishable_pairs': [[r['left'],r['right']] for r in relations if r['relation']=='indistinguishable'],
            'conflicts': conflicts}
