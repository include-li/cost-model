"""Compile the shared CTA clocks to port admissions and replay resident CTAs.

An admission waits for its actual producer clocks and the ports it uses,
not for other ports used elsewhere in the CTA. Branch envelopes and compact
loops retain their max-plus transfer; their shared service is still reserved
as one conservative interval, without expanding unknown paths or iterations.
"""
import heapq
import math
from dataclasses import dataclass

from .algebra import Flow, Loop, Schedule, counter_limits, delay, latest, work_totals


def expose_mandatory_blocks(flow):
    """Expose only blocks that occur on every path through an acyclic Flow.

    Between two mandatory nodes all other nodes form a closed path envelope;
    its exit join has the same clocks as the original edges to the next cut.
    Bit masks are dominator sets in the already proved topological order.
    """
    blocks = flow.blocks
    dom = {}
    ancestors = {parent for _, _, incoming in blocks for parent in incoming}
    mandatory = (1 << len(blocks)) - 1
    for i, (block, _, parents) in enumerate(blocks):
        shared = dom[parents[0]] if parents else 0
        for parent in parents[1:]:
            shared &= dom[parent]
        dom[block] = shared | (1 << i)
        if block not in ancestors:
            mandatory &= dom[block]
    if not mandatory:
        return None
    pending = []
    partial = []

    def flush():
        if pending:
            ids = {block for block, _, _ in pending}
            partial.append(Flow(tuple((block, body, tuple(p for p in parents if p in ids))
                                      for block, body, parents in pending)))
            pending.clear()

    for i, (block, body, parents) in enumerate(blocks):
        if mandatory & (1 << i):
            flush()
            partial.extend(body)
        else:
            pending.append((block, body, parents))
    flush()
    return partial


def live_in(nodes, defined=None):
    """External RAW values of a scope, respecting joins and loop arguments."""
    defined = set(defined or ())
    live = set()
    for node in nodes:
        if isinstance(node, Flow):
            outputs = {}
            outgoing = {parent for _, _, parents in node.blocks for parent in parents}
            for block, body, parents in node.blocks:
                incoming = set.intersection(*(outputs[parent] for parent in parents)) if parents else defined
                read, outputs[block] = live_in(body, incoming)
                live.update(read)
            exits = [defs for block, defs in outputs.items() if block not in outgoing]
            if exits:
                defined = set.intersection(*exits)
        elif isinstance(node, Loop):
            live.update(initial for _, initial, _, _ in node.carried if initial not in defined)
            if node.count:
                read, _ = live_in(node.body, defined | {arg for arg, _, _, _ in node.carried})
                live.update(read)
            defined.update(result for _, _, _, result in node.carried)
        else:
            live.update(value for value in node.inputs if value not in defined)
            defined.update(node.outputs)
            defined.update(token for token, _, _ in node.lds_results)
    return live, defined


class Timeline(Schedule):
    def __init__(self, nodes):
        super().__init__(counter_limits(nodes))
        self.events = [({}, ())]  # Event zero is CTA admission.
        self.wire_events = {}
        self.active_wire = None
        self.opaque = 0
        self.run(nodes)
        self.events.append((self.finish, ()))  # Free the CTA slot at completion.

    def reserve(self, arrival, services):
        used = tuple(sorted((port, amount) for port, amount in services.items() if amount))
        if not used:
            return arrival
        if self.active_wire is not None and len(used)==1 and used[0][0].startswith('MEMORY_'):
            # Service tuples survive the clock-only contraction unchanged.
            self.wire_events[id(used)] = self.active_wire.port(used[0][0])
        return self.event(arrival, used)

    def issue(self, work):
        self.active_wire=work.wire
        try:
            return super().issue(work)
        finally:
            self.active_wire=None

    def event(self, clock, services=()):
        index = len(self.events)
        self.events.append((clock, services))
        return {index: 0.}

    def checkpoint(self, clock):
        return self.event(clock) if len(clock) > 1 else clock

    def run_node(self, node):
        if not isinstance(node, (Flow, Loop)):
            return super().run_node(node)
        if isinstance(node, Flow):
            exposed = expose_mandatory_blocks(node)
            if exposed is not None:
                for item in exposed:
                    self.run_node(item)
                return
        elif not node.count:
            return super().run_node(node)
        self.opaque += 1
        # Use the same state transfer, including pending counters and carried
        # values. Do not dispatch both sides of an uncertain branch as work.
        scope = self.copy()
        services = work_totals([node])
        incoming, _ = live_in([node])
        ready = latest(self.pc, self.control, *(self.values[v] for v in incoming if v in self.values))
        admitted = self.reserve(ready, services)
        scope.control = admitted
        scope.run_node(node)
        # Do not free a CTA while the opaque scope still owes reserved work.
        scope.finish = self.checkpoint(latest(scope.finish, delay(admitted, max(services.values(), default=0.))))
        self.__dict__.update(scope.__dict__)

    def graph(self, *, compact=False):
        events = compact_clock_events(self.events) if compact else self.events
        uses = [[] for _ in events]
        indegrees = []
        for target, (clock, _) in enumerate(events):
            if target and not clock:
                clock = {0: 0.}
            indegrees.append(len(clock))
            for origin, delta in clock.items():
                uses[origin].append((target, delta))
        return uses, indegrees, [services for _, services in events]


def compact_clock_events(events):
    """Contract clocks that reserve no ports: max-plus edge substitution.

    A checkpoint with neither dispatch nor retirement only broadcasts its
    maximum predecessor time. Substituting that maximum at each reader
    preserves all port arrival/retirement times, while participating event
    order is still the original order. Never grow a dense fan-in × fan-out
    graph just to remove a vertex. CTA admission and retirement are sticky.
    """
    incoming = [dict(c or ({0:0.} if i else {})) for i,(c,_) in enumerate(events)]
    outgoing = [set() for _ in incoming]
    for i,c in enumerate(incoming):
        for prev in c:
            outgoing[prev].add(i)
    eliminated = set()
    for i, (clock, ports) in enumerate(events[1:-1],1):
        if ports:
            continue
        preds, readers = incoming[i], outgoing[i]
        if len(preds) * len(readers) > len(preds) + len(readers):
            continue
        for child in readers:
            target = incoming[child]
            elapsed = target.pop(i)
            for prev, shift in preds.items():
                distance = shift + elapsed
                if distance > target.get(prev, -math.inf):
                    target[prev] = distance
                outgoing[prev].add(child)
        for prev in preds:
            outgoing[prev].discard(i)
        eliminated.add(i)
    if not eliminated:
        return events
    keep = [i for i in range(len(events)) if i not in eliminated]
    ids = {i:k for k,i in enumerate(keep)}
    return [({ids[prev]:shift for prev,shift in incoming[i].items()}, events[i][1]) for i in keep]


@dataclass
class ActiveCTA:
    graph: tuple
    pending: list
    arrivals: list


def apportion_classes(weights, blocks):
    """Largest-remainder CTA counts, shared by replay and the event budget."""
    total = math.fsum(weights)
    parts = [w / total * blocks for w in weights]
    counts = [int(p) for p in parts]
    order = sorted(range(len(parts)), key=lambda i: (counts[i] - parts[i], i))
    for i in order[:blocks - sum(counts)]:
        counts[i] += 1
    return counts


def launch_classes(weights, blocks):
    """Interleave launch classes at equal relative progress, without labels."""
    counts = apportion_classes(weights, blocks)
    ready = [(0., i, n, 0) for i, n in enumerate(counts) if n]
    heapq.heapify(ready)
    while ready:
        _, i, n, done = heapq.heappop(ready)
        yield i
        done += 1
        if done < n:
            heapq.heappush(ready, (done / n, i, n, done))


# A replay execution bound, not a timing coefficient. Huge grids are run as
# drained cohorts of the same event graph rather than expanding B × O(ops).
_EVENT_BUDGET = 1 << 20


def replay(domains, blocks, resident):
    """Earliest-ready deterministic replay, not an instruction-issue oracle."""
    if not blocks:
        return 0., {'mode': 'port_events', 'opaque_control_scopes': 0}
    if blocks == 1:
        # No other CTA can delay admissions. Preserve the feasible completion
        # envelope when a single modeled CTA could be any launch class.
        def tail(nodes):
            finish = Schedule().run(nodes).finish
            return max(max(finish.values(), default=0.), max(work_totals(nodes).values(), default=0.))
        return max(tail(nodes) for nodes, _ in domains), {'mode': 'single_cta'}
    resident = max(1, min(resident, blocks))
    timelines = [Timeline(nodes) for nodes, _ in domains]
    graphs = [t.graph() for t in timelines]
    weights = [weight for _, weight in domains]
    cohort = min(blocks, max(resident, _EVENT_BUDGET // max(len(graph[1]) for graph in graphs)))
    count, remainder = divmod(blocks, cohort)
    score, classes = replay_cohort(graphs, weights, cohort, resident)
    proof = {'mode': 'port_events', 'opaque_control_scopes': sum(t.opaque for t in timelines),
             'representative_cu_ctas_by_launch_class': classes}
    if cohort < blocks:
        last_cost, last_classes = replay_cohort(graphs, weights, remainder, resident) if remainder else (0., [0] * len(classes))
        score = count * score + last_cost
        proof.update(mode='drained_port_event_cohorts', replayed_ctas_per_cohort=cohort,
                     representative_cu_ctas_by_launch_class=[count * n + tail for n, tail in zip(classes, last_classes)])
    return score, proof


def replay_cohort(graphs, weights, blocks, resident):
    classes = iter(launch_classes(weights, blocks))
    calendar, ports, active = [], {}, {}
    launched = end = 0
    used_classes = [0] * len(graphs)

    def launch(time):
        nonlocal launched
        kind = next(classes, None)
        if kind is None:
            return
        graph = graphs[kind]
        pending = graph[1].copy()
        active[launched] = ActiveCTA(graph, pending, [time] * len(pending))
        heapq.heappush(calendar, (time, launched, 0))
        used_classes[kind] += 1
        launched += 1

    for _ in range(min(blocks, resident)):
        launch(0.)
    while calendar:
        ready, cta, index = heapq.heappop(calendar)
        state = active[cta]
        successors, _, services = state.graph
        if services[index]:
            start = max(ready, max(ports.get(p, 0.) for p, _ in services[index]))
            if calendar and start > calendar[0][0]:
                heapq.heappush(calendar, (start, cta, index))
                continue
            for port, amount in services[index]:
                ports[port] = start + amount
            ready = start
        if index == len(services) - 1:
            del active[cta]
            end = max(end, ready)
            launch(ready)
            continue
        for child, delta in successors[index]:
            state.arrivals[child] = max(state.arrivals[child], ready + delta)
            state.pending[child] -= 1
            if state.pending[child] == 0:
                heapq.heappush(calendar, (state.arrivals[child], cta, child))
    return max(end, max(ports.values(), default=0.)), used_classes


def device_cohorts(counts, event_counts, budget, initial_slots):
    """Compress very large launches into drained cohorts of the same graph.

    Distribute every class's *integer* launch count as evenly as possible.
    At most one extra cohort shape per remainder is replayed, so neither a
    rare edge class nor its share of device bytes goes missing.
    """
    variants = 1 + sum(n > 0 for n in counts)
    if budget < variants:
        return ()
    load = sum(n * events for n, events in zip(counts, event_counts))
    groups = max(2, math.ceil(load / (budget // variants)))
    shares = [divmod(n, groups) for n in counts]
    edges = sorted({0, groups, *(r for _, r in shares)})
    batches = [(tuple(q + int(start < r) for q, r in shares), end - start)
               for start, end in zip(edges, edges[1:])]
    batches = [(sizes, repeat) for sizes, repeat in batches if sum(sizes)]
    if (any(sum(sizes) < initial_slots for sizes, _ in batches) or
            sum(sum(n * e for n, e in zip(sizes, event_counts)) for sizes, _ in batches) > budget):
        return ()
    return tuple(batches)


def replay_streaming_device(domains, blocks, compute_units, resident, *, reuse_capacity=0, allow_cohorts=False):
    """Replay affine/acyclic CTA work with CU-local resources and shared HBM/L2.

    A device service slot wakes one FIFO request, not every blocked CTA.
    Leaves compact/uncertain loops to their existing conservative envelope;
    treating an opaque loop as a single all-card reservation would deny the
    overlap this model is intended to witness.
    """
    if not blocks or not any(key.startswith('MEMORY_')
                             for nodes, _ in domains for key in work_totals(nodes)):
        return None, {'reason': 'no streaming device work'}
    timelines = [Timeline(nodes) for nodes, _ in domains]
    if any(t.opaque for t in timelines):
        return None, {'reason': 'opaque control scope has no streaming event order'}
    # The device FIFO does not repeatedly wake every blocked memory request.
    # Its budget is a CPU guard, not a latency or a candidate coefficient.
    weights = [weight for _, weight in domains]
    graphs = [t.graph(compact=True) for t in timelines]
    counts = apportion_classes(weights, blocks)
    load = sum(n * len(g[1]) for n,g in zip(counts,graphs))
    unreduced = sum(n * len(t.events) for n,t in zip(counts,timelines))
    static_cost = {'estimated_dispatch_events':load, 'uncompressed_events':unreduced}
    event_budget = 4 * _EVENT_BUDGET
    if load > event_budget:
        batches = (device_cohorts(counts, [len(g[1]) for g in graphs], event_budget, compute_units * resident)
                   if allow_cohorts else ())
        if not batches:
            return None, dict(static_cost, reason_code='event_budget', reason='device event budget exceeded after clock contraction')
    else:
        batches = ((tuple(counts), 1),)
    wire_graphs=[]
    if reuse_capacity:
        for t,g in zip(timelines,graphs):
            wire_graphs.append({i:t.wire_events.get(id(p)) for i,p in enumerate(g[2])
                               if len(p)==1 and p[0][0].startswith('MEMORY_')})
        if any(w is None for g in wire_graphs for w in g.values()):
            reuse_capacity=0
            static_cost['store_reload_reason']='incomplete device traffic bytes'
    if load <= event_budget:
        finish, details = _replay_device_graphs(graphs, counts, compute_units, resident, reuse_capacity, wire_graphs)
        return finish, dict(static_cost, **details)
    from collections import Counter
    finish = 0.
    totals = Counter()
    ports = Counter()
    minimum, maximum = None, 0
    for sizes, repeats in batches:
        time, proof = _replay_device_graphs(graphs, sizes, compute_units, resident, reuse_capacity, wire_graphs)
        finish += time * repeats
        for key in ('scheduled_ctas', 'scheduled_events', 'forwarded_load_bytes', 'reload_considered',
                    'reload_within_window', 'mixed_request_hbm_order_ticks'):
            totals[key] += proof.get(key, 0) * repeats
        ports.update({name: ticks * repeats for name, ticks in proof.get('device_port_work', {}).items()})
        lo = proof.get('reload_min_intervening_bytes')
        if lo is not None:
            minimum = lo if minimum is None else min(minimum, lo)
        maximum = max(maximum, proof.get('reload_max_intervening_bytes', 0))
    details = dict(static_cost, mode='drained_streaming_device_cohorts', active_cus=compute_units,
                   launch_classes=counts, cohort_classes=batches,
                   replayed_dispatch_events=sum(sum(n * len(g[1]) for n, g in zip(sizes, graphs)) for sizes, _ in batches),
                   contract='Same joint FIFO replay; drain between repeated balanced CTA cohorts',
                   **totals)
    if reuse_capacity:
        details.update(qualified_store_reload_window_bytes=reuse_capacity,
                       reload_min_intervening_bytes=minimum, reload_max_intervening_bytes=maximum,
                       device_port_work=dict(ports))
    return finish, details


def _replay_device_graphs(graphs, counts, compute_units, resident, reuse_capacity, wire_graphs):
    from collections import defaultdict, deque
    from .source_cache_replay import ReuseClock
    blocks = sum(counts)
    ledger=ReuseClock(max((w.tail for g in wire_graphs for w in g.values()),default=0.)) if reuse_capacity else None
    port_work = defaultdict(float)
    serialized_hbm_order = 0.
    forwarded=attempts=qualified=0
    reuse_min=math.inf
    reuse_max=0
    compute_units = min(compute_units, blocks)
    classes = iter(launch_classes(counts, blocks))
    q, r = divmod(blocks, compute_units)
    remaining = [q + int(cu < r) for cu in range(compute_units)]
    per_cu = [{} for _ in remaining]
    calendar = []
    active = {}
    live_wires = {}
    stores = {}
    device = {}
    waiting = defaultdict(deque)
    launched = 0
    end = 0.
    phases_completed = 0

    def launch(cu, time):
        nonlocal launched
        if remaining[cu] == 0:
            return
        remaining[cu] -= 1
        kind = next(classes)
        graph = graphs[kind]
        pending = graph[1].copy()
        active[launched] = (cu, ActiveCTA(graph, pending, [time] * len(pending)))
        if ledger is not None:
            live_wires[launched]=wire_graphs[kind]
            stores[launched]={}
        heapq.heappush(calendar, (time, launched, 0, ''))
        launched += 1

    for slot in range(min(resident, q + bool(r))):
        for cu in range(compute_units):
            launch(cu, 0.)
    while calendar:
        ready, cta, index, wake = heapq.heappop(calendar)
        if wake:
            queue = waiting[wake]
            if not queue:
                continue
            cta, index = queue.popleft()
        cu, state = active[cta]
        successors, _, services = state.graph
        ports = services[index]
        if len(ports) == 1 and ports[0][0].startswith('MEMORY_'):
            port, amount = ports[0]
            busy = device.get(port, 0.)
            if not wake and (busy > ready or waiting[port]):
                queue = waiting[port]
                if not queue:
                    heapq.heappush(calendar, (max(ready, busy), -1, -1, port))
                queue.append((cta, index))
                continue
            physical = amount
            if ledger is not None:
                wire = live_wires[cta][index]
                if wire.tag is not None:
                    stores[cta][wire.tag] = ledger.stamp(ready)
                if port == 'MEMORY_HBM' and wire.reload_of in stores[cta]:
                    attempts += 1
                    distance = ledger.total - stores[cta][wire.reload_of] + wire.bytes
                    reuse_min = min(reuse_min, distance)
                    reuse_max = max(reuse_max, distance)
                    if distance <= reuse_capacity:
                        qualified += 1
                        if (wire.hot_ticks <= amount * wire.hot_bytes / wire.bytes and
                                wire.hot_ticks <= wire.tail and
                                device.get('MEMORY_L2', 0.) <= ready and not waiting['MEMORY_L2']):
                            # Keep the original HBM FIFO admission as a
                            # conservative ordering point. A full L2 hit no
                            # longer occupies HBM. For a mixed request route
                            # L2 first; delay the HBM credit by exactly that
                            # service, without reporting it as HBM work.
                            physical = amount * (wire.bytes - wire.hot_bytes) / wire.bytes
                            amount = physical + (wire.hot_ticks if physical else 0.)
                            device['MEMORY_L2'] = ready + wire.hot_ticks
                            port_work['MEMORY_L2'] += wire.hot_ticks
                            serialized_hbm_order += wire.hot_ticks if physical else 0.
                            forwarded += wire.hot_bytes
                ledger.admit(ready, wire.bytes)
            port_work[port] += physical
            device[port] = ready + amount
            if waiting[port]:
                heapq.heappush(calendar, (device[port], -1, -1, port))
        elif ports:
            local = per_cu[cu]
            start = max(ready, max(local.get(port, 0.) for port, _ in ports))
            if calendar and start > calendar[0][0]:
                heapq.heappush(calendar, (start, cta, index, ''))
                continue
            for port, amount in ports:
                local[port] = start + amount
            ready = start
        phases_completed += 1
        if index == len(services) - 1:
            del active[cta]
            if ledger is not None:
                del live_wires[cta]; del stores[cta]
            end = max(end, ready)
            launch(cu, ready)
        else:
            for child, delta in successors[index]:
                state.arrivals[child] = max(state.arrivals[child], ready + delta)
                state.pending[child] -= 1
                if state.pending[child] == 0:
                    heapq.heappush(calendar, (state.arrivals[child], cta, child, ''))
    finish = max(end, max(device.values(), default=0.),
                 max((max(cu.values(), default=0.) for cu in per_cu), default=0.))
    proof={'mode': 'streaming_device_ports', 'scheduled_ctas': launched,
                    'active_cus': compute_units, 'scheduled_events': phases_completed,
                    'contract': 'deterministic ready-time FIFO device service; CU-local issue/LDS clocks remain separate'}
    if ledger is not None:
        proof.update(reload_considered=attempts,reload_within_window=qualified,forwarded_load_bytes=forwarded,
                     qualified_store_reload_window_bytes=reuse_capacity,
                     reload_min_intervening_bytes=None if reuse_min==math.inf else reuse_min,
                     reload_max_intervening_bytes=reuse_max, device_port_work=dict(port_work),
                     mixed_request_hbm_order_ticks=serialized_hbm_order)
    return finish,proof
