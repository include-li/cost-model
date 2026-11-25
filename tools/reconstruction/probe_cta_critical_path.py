"""Attribute the existing single-CTA clock to SSA and physical-port edges.

Diagnostic only. It uses the source plan, never an elapsed-time label or
backend file. The expanded trace is accepted only when its terminal clock
matches one of the production replay clocks of the immutable candidate.
"""
import argparse
from collections import Counter, defaultdict
import heapq
import json
import math
from pathlib import Path

from cost_model_mix._resources import prediction_config
from cost_model_mix.api import Predictor
from cost_model_mix.core import calendar


class LabelledTimeline(calendar.Timeline):
    captures = []

    def __init__(self, *args, **kwargs):
        self.label = None
        self.labels = [None]
        super().__init__(*args, **kwargs)
        self.labels.append(None)  # terminal directly appended by Timeline
        self.captures.append(self)

    def issue(self, node):
        self.label = (node.source, node.logical_wave, node.request, node.barrier_scope)
        try:
            return super().issue(node)
        finally:
            self.label = None

    def event(self, clock, services=()):
        self.labels.append(self.label)
        return super().event(clock, services)


def attribution(timeline):
    """Replay uncontracted clocks, retaining the latest active predecessor."""
    events = timeline.events
    if timeline.opaque or len(events) != len(timeline.labels):
        return None
    children = [[] for _ in events]
    pending = [0] * len(events)
    arrivals = [(0., 0, 'initial')] * len(events)
    defined = [None] * len(events)
    selected = [None] * len(events)
    ports = {}
    for i, (ins, _) in enumerate(events):
        for j, lag in (ins or ({0:0.} if i else {})).items():
            children[j].append((i, lag))
            pending[i] += 1
    heap = [(0., 0)]
    while heap:
        time, i = heapq.heappop(heap)
        _, services = events[i]
        demand = arrivals[i]
        block = max((ports.get(p, (0., 0, 'idle')) for p, _ in services), default=demand)
        start = max(time, demand[0], block[0])
        if heap and start > heap[0][0]:
            heapq.heappush(heap, (start, i))
            continue
        defined[i] = start
        selected[i] = block if block[0] > demand[0] else demand
        for port, size in services:
            ports[port] = start+size, i, 'port:'+str(port)
        for target, lag in children[i]:
            pending[target] -= 1
            if start + lag > arrivals[target][0]:
                arrivals[target] = (start+lag, i, 'clock')
            if pending[target] == 0:
                heapq.heappush(heap, (arrivals[target][0], target))
    if defined[-1] is None:
        return None
    # These are two lower bounds of exactly the same static plan. A layout
    # cannot be rescued by retiming it when one issue lane already owes
    # more work than the comparator's entire modeled makespan.
    demand = Counter()
    releases = defaultdict(list)
    ideal, ideal_parent = [], []
    for clock, services in events:
        val, parent, lag = max(((ideal[parent] + lag, parent, lag) for parent,lag in clock.items()),
                               default=(0., 0, 0.))
        ideal.append(val)
        ideal_parent.append((parent, lag))
        for port, ticks in services:
            demand[str(port)] += ticks
            releases[str(port)].append((val,ticks))
    released_service_floor = {}
    for port, atoms in releases.items():
        suffix = floor = 0.
        # All work whose operands cannot be ready until t must be serviced
        # at or after t. A long predecessor can thus leave an unavoidable
        # backlog even under the best possible arbitration of ready waves.
        for release, ticks in sorted(atoms, reverse=True):
            suffix += ticks
            floor = max(floor,release+suffix)
        released_service_floor[port] = floor
    free_chain = []
    i = len(events)-1
    while i:
        parent, lag = ideal_parent[i]
        if lag > 1e-9:
            free_chain.append(dict(ticks=lag, origin=timeline.labels[parent], dest=timeline.labels[i],
                                   ports=events[parent][1], target_ports=events[i][1]))
        i = parent
    cost = Counter()
    chain = []
    i = len(events)-1
    while i:
        _, parent, reason = selected[i]
        delta = defined[i] - defined[parent]
        # A clock's child label often denotes a consumer. Record both
        # endpoints so that a delayed RAW is not misnamed as ALU work.
        src, dst = timeline.labels[parent], timeline.labels[i]
        if delta > 1e-9:
            axis = str(events[parent][1]) if reason == 'clock' else reason
            cost[axis] += delta
            chain.append({'ticks':delta, 'from':src, 'to':dst,
                          'parent_ports':events[parent][1], 'child_ports':events[i][1], 'edge':reason,
                          'end':defined[i]})
        if parent == i:
            raise ValueError('Cyclic diagnostic predecessor')
        i = parent
    return {'terminal':defined[-1], 'events':len(events), 'deltas':dict(cost),
            'uncontended_dependency_ticks':ideal[-1], 'uncontended_path':list(reversed(free_chain)),
            'physical_port_ticks':dict(demand), 'release_port_floor':released_service_floor,
            'critical_edges':list(reversed(chain)), 'device_queue':timeline.device_queue}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('operator')
    parser.add_argument('prefix', nargs='+')
    args = parser.parse_args()
    request = json.loads((Path('/work/full-layout-e2e-20261113/cost-reconstruction-pools55/requests') /
                          (args.operator+'.json')).read_text())
    config = prediction_config()
    config['numeric_resolution'] = 0.
    p = Predictor(config)
    # Labels cost no time in production. Keep the actual graph untouched.
    old = calendar.Timeline
    calendar.Timeline = LabelledTimeline
    try:
        for prefix in args.prefix:
            candidate, = (c for c in request['candidates'] if c['id'].startswith(prefix))
            LabelledTimeline.captures.clear()
            selected = p.score_candidate(request, candidate, 'ttgir', output_mode='evidence')
            if selected['status'] != 'scored' or len(selected['stages']) != 1:
                raise ValueError('Probe requires one scored actual CTA stage')
            stage, = selected['stages']
            if math.prod(stage['grid']) != 1 or stage['source_device_replay'].get('stationary_read_l2_bytes', 0):
                raise ValueError('Probe only validates a non-rerouted single CTA')
            traces = [attribution(t) for t in LabelledTimeline.captures]
            refs = {False:stage['local_replay_ticks'], True:stage['source_device_replay_ticks']}
            matched = [row for row in traces if row and math.isclose(row['terminal'], refs[row['device_queue']], abs_tol=1e-6)]
            print(json.dumps({'id':candidate['id'], 'score':stage['score'], 'clocks':refs,
                              'checked':[(r['terminal'], r['device_queue']) for r in traces if r],
                              'matched':matched}), flush=True)
    finally:
        calendar.Timeline = old


if __name__ == '__main__':
    main()
