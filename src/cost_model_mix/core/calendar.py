"""Compile the shared CTA clocks to port admissions and replay resident CTAs.

An admission waits for its actual producer clocks and the ports it uses,
not for other ports used elsewhere in the CTA. Branch envelopes and compact
loops retain their max-plus transfer; their shared service is still reserved
as one conservative interval, without expanding unknown paths or iterations.
"""
import heapq
import math
from dataclasses import dataclass, replace
from itertools import count

from .algebra import (COUNTER_MAX, Flow, Loop, Schedule, counter_limits, delay, latest,
                      memory_backend, queued_lds_wave, work_totals)
from .source_read_reuse import ReadScope, immutable_footprint_bound
from .source_relative_reads import private_read_covers
from .source_vmem_response import PLAIN_BUFFER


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
    def __init__(self, nodes, *, expose_loops=False, placement=None, device_queue=False, refinement=False):
        super().__init__({family: min(threshold, COUNTER_MAX.get(family, threshold))
                          for family, threshold in counter_limits(nodes).items()})
        self.events = [({}, ())]  # Event zero is CTA admission.
        self.wire_events = {}
        self.active_wire = None
        self.vmem_order_known = bool(device_queue and placement and placement.waves >= 1)
        self.vmem_reply_clock = {}
        self.active_report = False
        self.placement = placement
        self.device_queue = device_queue
        self.active_lanes = {}
        self.whole_issue = {}
        self.wave_issue = {}
        self.opaque = 0
        self.expanded_iterations = 0
        # Packet refinement has a separate construction allowance and still
        # has to fit the already chosen launch's event budget.
        self.loop_budget = _LOOP_WORK_BUDGET * (2 if refinement else 1) if expose_loops else 0
        self.expanding_loop = False
        self.loop_path = ()
        self.private_read_occurrences = {}
        for node in nodes:
            self.run_node(node)
        self.events.append((self.finish, ()))  # Free the CTA slot at completion.

    def reserve(self, arrival, services):
        if self.placement and any(not memory_backend(key) for key in services):
            used = self.placement.ports(services, self.active_lanes)
        else:
            used = tuple(sorted((port, amount) for port, amount in services.items() if amount))
        if not used:
            return arrival
        if (len(used) > 1 and len(self.active_lanes) == len(used)
                and len({port[0] for port, _ in used}) == 1):
            # The same instruction family on independent SIMD lanes need
            # not acquire every lane at once. Keep the whole-SSA join and
            # its return tail after the last admission.
            return self.checkpoint(latest(*(self.event(arrival, (entry,)) for entry in used)))
        if (self.active_wire is not None and len(used) == 1 and isinstance(used[0][0], str)
                and used[0][0].startswith('MEMORY_')):
            # Service tuples survive the clock-only contraction unchanged.
            wire = self.active_wire.port(used[0][0])
            if self.device_queue and wire is not None and wire.private_projection is not None:
                key = wire.private_projection.bind(self.private_read_occurrences)
                wire = replace(wire, private_projection=None, private_group_key=key)
            if wire is not None and wire.read_key is not None and wire.read_scope & ReadScope.ITERATION and self.loop_path:
                wire = replace(wire, read_key=(wire.read_key, self.loop_path))
            self.wire_events[id(used)] = wire
        return self.event(arrival, used)

    def service_arrival(self, start, port, work):
        if queued_lds_wave(work, port):
            # The ready queue arbitrates qualified wave arrivals. A proved
            # ticket writer still has the mixed LDS floor, even when the
            # counter and destination are distinct allocations.
            return self.ticket_store_service_floor(start, port, work)
        if self.device_queue and port.startswith('MEMORY_'):
            # The device calendar applies congestion after requests reach
            # the physical port. In particular an older read that routes to
            # a busy L2 port must not hold an unrelated HBM request from this
            # CTA. VMEM issue, aliases and completion edges already exist.
            return start
        return super().service_arrival(start, port, work)

    def issue(self, work):
        self.active_wire=work.wire
        if self.vmem_order_known and (work.counter == 'vmem' or work.request == 'vmem' or work.services.get('VMEM', 0.)
                or any(isinstance(p, str) and p.startswith('MEMORY_') for p in work.services)):
            # LLVM SIInsertWaitcnts classifies ordinary buffer loads as one
            # ordered no-sampler reply class. Do not assume that across a
            # different native event kind or an unbound aggregate.
            occupancy = work.services if work.issue is None else work.issue
            exact_waves = tuple(sorted(w for p, w, amount in work.wave_services if p == 'VMEM' and amount > 0.))
            self.active_report = (work.reads and not work.writes and work.logical_wave is None
                                  and self.active_wire is not None
                                  and self.active_wire.report_kind == PLAIN_BUFFER
                                  and not self.active_wire.port_bytes and set(work.services) == {'VMEM', 'MEMORY_HBM'}
                                  and occupancy.get('MEMORY_HBM', 0.) > 0.
                                  and (self.placement.waves == 1 or exact_waves == tuple(range(self.placement.waves)))
                                  and self.active_wire.tail == max(work.latency, (work.completion or {}).get('MEMORY_HBM',0.)))
            if not self.active_report:
                self.vmem_order_known = False
        if self.active_wire is not None and not self.active_report and self.active_wire.l2_reply_ticks is not None:
            self.active_wire = replace(self.active_wire, l2_reply_ticks=None)
        if self.placement and work.wave_services:
            self.active_lanes = self.placement.lanes(work.wave_services)
        try:
            super().issue(work)
            if work.barrier and work.barrier_scope == 'lds_publication':
                # The barrier's control clock already joins every prior
                # instruction's issue. No stale wave-local chains cross it.
                self.whole_issue.clear()
                self.wave_issue.clear()
        finally:
            self.active_wire=None
            self.active_report=False
            self.active_lanes = {}

    def issue_completion_latency(self, work):
        if self.active_report and self.active_wire.l2_reply_ticks is not None:
            # The physical-request vertex still supplies the full cold RAW
            # when there is no hit. Do not also anchor that RAW at issue:
            # that would defeat a valid hot response even with no queue.
            return 0.
        return super().issue_completion_latency(work)

    def reported_completion(self, work, finish):
        if self.active_report:
            # Each wave reports in issue order. If both groups have every
            # wave, their whole-SSA maxima obey the same order (even though
            # unrelated lanes are not synchronized). Complete groups retain
            # that property when two waves time-share a SIMD; the admission
            # clock already pays all their issue work. This is a return edge,
            # not an enqueue dependency.
            finish = self.checkpoint(latest(self.vmem_reply_clock, finish))
            self.vmem_reply_clock = finish
        return finish

    def issue_floor(self, issue):
        return self.placement.issue_floor(issue, self.active_lanes) if self.placement else issue

    def issue_clocks(self, work, families):
        if self.placement is None or work.logical_wave is None:
            return super().issue_clocks(work, families)
        # No per-CTA ordering between the private wave streams. If two of
        # them share a physical SIMD the outer ready queue still serializes
        # its issue port. A grouped instruction is an issue join.
        wave = work.logical_wave
        return (latest(self.whole_issue.get(p, {}), self.wave_issue.get((p, wave), {})) for p in families)

    def record_issue(self, work, port, finish):
        if self.placement is None or work.logical_wave is None:
            self.whole_issue[port] = finish
            return super().record_issue(work, port, finish)
        self.wave_issue[port, work.logical_wave] = finish
        # Retain the complete issue history for barriers, grouped work and
        # transfers to the compact max-plus representation.
        self.ports[port] = self.checkpoint(latest(self.ports.get(port, {}), finish))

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
        elif self.expanding_loop:
            self.emit_loop(node)
            return
        elif self.loop_budget:
            # Expose measured/proved requests on both sides of the latch.
            # A compact max-plus transfer is still needed when materializing
            # the repetition would exceed the static budget. Never substitute
            # a guessed iteration count or pick a branch of an opaque Flow.
            size = expanded_work(node, self.loop_budget)
            if size <= self.loop_budget:
                self.loop_budget -= size
                self.expanding_loop = True
                try:
                    self.emit_loop(node)
                finally:
                    self.expanding_loop = False
                return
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
        self.whole_issue = dict(self.ports)
        self.wave_issue.clear()

    def emit_loop(self, node):
        # Snapshot incoming/yielded clocks before binding any argument. For
        # loop-carried swaps, the second argument must see the old first one.
        previous = tuple(self.values.get(initial, self.control) for _, initial, _, _ in node.carried)
        path = self.loop_path
        frame = node.private_read_frame
        occurrence = self.private_read_occurrences.get(frame)
        try:
            for index in range(node.count):
                self.loop_path = (*path, (id(node), index))
                if frame is not None:
                    self.private_read_occurrences[frame] = index
                self.values.update((arg, value) for (arg, _, _, _), value in zip(node.carried, previous))
                # The full timeline already reserved the highest counter
                # thresholds from this body, including nested loops.
                for item in node.body:
                    self.run_node(item)
                previous = tuple(self.values.get(yielded, self.control) for _, _, yielded, _ in node.carried)
        finally:
            self.loop_path = path
            if frame is not None:
                if occurrence is None:
                    self.private_read_occurrences.pop(frame, None)
                else:
                    self.private_read_occurrences[frame] = occurrence
        self.values.update((result, value) for (_, _, _, result), value in zip(node.carried, previous))
        self.expanded_iterations += node.count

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
    # Even a sequence of one-reader joins can be quadratic: eliminating
    # each prefix copies the entire growing dependency set to the next
    # join. Charge substitutions to the original sparse edge count. A
    # retained join is exact and forwards in place during replay.
    work_left = 4 * sum(len(row) for row in incoming)
    for i, (_, ports) in enumerate(events[1:-1], 1):
        if ports:
            continue
        preds, readers = incoming[i], outgoing[i]
        operations = len(preds) * len(readers)
        degree = len(preds) + len(readers)
        if operations > degree or operations + degree > work_left:
            continue
        work_left -= operations + degree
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
    slot: int = 0


def ready_successors(state, index, tick):
    """Propagate clock-only joins without scheduling them on the heap.

    Only admissions and retirement can change a physical resource or launch
    another CTA. When all parents of an internal clock are bound, its time
    is already final; forwarding it early does not change the readiness or
    tie order of any physical event.
    """
    uses, _, ports = state.graph
    arrivals, pending = state.arrivals, state.pending
    terminal = len(ports) - 1
    joins = []
    while True:
        for child, delta in uses[index]:
            ready = max(arrivals[child], tick + delta)
            arrivals[child] = ready
            pending[child] -= 1
            if pending[child]:
                continue
            if ports[child] or child == terminal:
                yield ready, child
            else:
                joins.append((child, ready))
        if not joins:
            return
        index, tick = joins.pop()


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
# Per-CTA expansion guard. This controls analysis memory, never the timing
# estimate of an instruction or the number of iterations it performs.
_LOOP_WORK_BUDGET = 4096
# CPU guard on actual event visits; it does not enter any port price.
_DEVICE_EVENT_BUDGET = 1 << 19


def expanded_work(node, limit):
    if isinstance(node, Loop):
        if not node.count:
            return 1
        if node.count > limit:
            return limit + 1
        limit_per_iter = limit // node.count
        total = 1  # Count repeats even for an empty body.
        for child in node.body:
            total += expanded_work(child, limit_per_iter - total)
            if total > limit_per_iter:
                return limit + 1
        return total * node.count
    if isinstance(node, Flow):
        return limit + 1  # Path-conditioned clocks are kept symbolic.
    return 1


def packet_graphs(reference, proposals, fits, *, expose_loops, placement, device_queue=False):
    """Select the finest graph that fits without changing CTA dispatch."""
    rejected = {}
    for level, domains in proposals:
        if domains is None:
            continue
        timelines = [Timeline(nodes, expose_loops=expose_loops, placement=placement,
                              device_queue=device_queue, refinement=True) for nodes, _ in domains]
        if any(t.opaque for t in timelines):
            rejected[level] = 'packet scope has no explicit event order'
            continue
        graphs = [t.graph(compact=True) for t in timelines]
        if not fits(graphs):
            rejected[level] = 'detail exceeded fixed dispatch replay budget'
            continue
        return timelines, graphs, level, rejected
    return reference[0], reference[1], 'whole', rejected


def replay(domains, blocks, resident, *, expose_loops=False, placement=None, coarse_domains=None,
           without_wave_values=None):
    """Earliest-ready deterministic replay, not an instruction-issue oracle."""
    if not blocks:
        return 0., {'mode': 'port_events', 'opaque_control_scopes': 0}
    if blocks == 1 and placement is None:
        # No other CTA can delay admissions. Preserve the feasible completion
        # envelope when a single modeled CTA could be any launch class.
        def tail(nodes):
            finish = Schedule().run(nodes).finish
            return max(max(finish.values(), default=0.), max(work_totals(nodes).values(), default=0.))
        return max(tail(nodes) for nodes, _ in domains), {'mode': 'single_cta'}
    resident = max(1, min(resident, blocks))
    reference = domains if coarse_domains is None else coarse_domains
    timelines = [Timeline(nodes, expose_loops=expose_loops, placement=placement) for nodes, _ in reference]
    graphs = [t.graph(compact=placement is not None) for t in timelines]
    cohort = min(blocks, max(resident, _EVENT_BUDGET // max(dispatch_units(graph) for graph in graphs)))
    refinement = {}
    if coarse_domains is not None:
        timelines, graphs, level, rejected = packet_graphs(
            (timelines, graphs), (('packets_and_waves', domains), ('packets', without_wave_values)),
            lambda fine: cohort * max(dispatch_units(g) for g in fine) <= 2 * _EVENT_BUDGET,
            expose_loops=expose_loops, placement=placement)
        refinement['replay_graph_detail'] = level
        if rejected:
            refinement['local_packet_fallback'] = rejected
    if blocks == 1:
        # The sole CTA on the worst local CU can be any launch class.
        # Keep the previous envelope rather than rounding a rare class away.
        return max(replay_cohort([graph], [1.], 1, 1, placement=placement)[0] for graph in graphs), {
            'mode': 'single_cta', 'opaque_control_scopes': sum(t.opaque for t in timelines),
            'expanded_iterations': sum(t.expanded_iterations for t in timelines), **refinement}
    weights = [weight for _, weight in domains]
    count, remainder = divmod(blocks, cohort)
    score, classes = replay_cohort(graphs, weights, cohort, resident, placement=placement)
    proof = {'mode': 'port_events', 'opaque_control_scopes': sum(t.opaque for t in timelines),
             'expanded_iterations': sum(t.expanded_iterations for t in timelines),
             'representative_cu_ctas_by_launch_class': classes, **refinement}
    if cohort < blocks:
        last_cost, last_classes = (replay_cohort(graphs, weights, remainder, resident, placement=placement)
                                   if remainder else (0., [0] * len(classes)))
        score = count * score + last_cost
        proof.update(mode='drained_port_event_cohorts', replayed_ctas_per_cohort=cohort,
                     representative_cu_ctas_by_launch_class=[count * n + tail for n, tail in zip(classes, last_classes)])
    return score, proof


def replay_cohort(graphs, weights, blocks, resident, *, placement=None):
    classes = iter(launch_classes(weights, blocks))
    calendar, ports, active = [], {}, {}
    launched = end = 0
    used_classes = [0] * len(graphs)
    variants = [placement.rotations(graph) for graph in graphs] if placement else [(g,) for g in graphs]

    def launch(time, slot):
        nonlocal launched
        kind = next(classes, None)
        if kind is None:
            return
        graph = variants[kind][placement.slot_offset(slot) if placement else 0]
        pending = graph[1].copy()
        active[launched] = ActiveCTA(graph, pending, [time] * len(pending), slot)
        heapq.heappush(calendar, (time, launched, 0))
        used_classes[kind] += 1
        launched += 1

    for slot in range(min(blocks, resident)):
        launch(0., slot)
    while calendar:
        ready, cta, index = heapq.heappop(calendar)
        state = active[cta]
        _, _, services = state.graph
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
            launch(ready, state.slot)
            continue
        for arrival, child in ready_successors(state, index, ready):
            heapq.heappush(calendar, (arrival, cta, child))
    if active or launched != blocks:
        raise ValueError('Local replay did not retire every scheduled CTA')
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


def cu_replicas(counts, compute_units, events, budget):
    """Group equivalent CU replicas only with exact integer class counts.

    A virtual CTA represents the same launch class and slot on distinct CUs.
    Their local instructions share a clock; their physical backing requests
    still serialize on the device port. The joined CTA waits for the last
    request in each group. This is a bounded lockstep dispatch scenario,
    not a claim that independent CUs always execute in step.
    """
    if events <= budget:
        return 1
    common = math.gcd(compute_units, *counts)
    needed = (events + budget - 1) // budget
    return next((n for n in range(needed, common + 1) if common % n == 0), common)


def dispatch_units(graph):
    # Only port admissions, plus admission and retirement of the CTA, go
    # into the scheduling queues. Pure max-plus joins do not choose CU
    # replicas or drained cohorts and are bounded during graph construction.
    return 2 + sum(bool(ports) for ports in graph[2])


def dispatch_event_count(graphs, counts):
    return sum(n * dispatch_units(g) for g, n in zip(graphs, counts))


def bind_wire_graphs(timelines, graphs):
    """Intern certified byte identities once per launch, outside the queue."""
    identities = {}
    projected = {}
    footprints = {}
    wire_graphs = []
    for timeline, graph in zip(timelines, graphs):
        events = {}
        for index, ports in enumerate(graph[2]):
            if len(ports) != 1 or not isinstance(ports[0][0], str) or not ports[0][0].startswith('MEMORY_'):
                continue
            wire = timeline.wire_events.get(id(ports))
            if wire is None:
                return None, 0
            if wire.l2_reply_ticks is not None and any(lag < wire.tail for _, lag in graph[0][index]):
                # Moving a dependency clock earlier is only safe if every
                # use is a response-or-later edge, never port admission.
                wire = replace(wire, l2_reply_ticks=None)
            if wire.read_key is not None:
                token = identities.setdefault(wire.read_key, len(identities))
                group = wire.private_group_key
                if group is None:
                    wire = replace(wire, read_key=token)
                else:
                    if group not in footprints:
                        footprints[group] = immutable_footprint_bound(group)
                    footprint = footprints[group]
                    group_token = identities.setdefault(('replica-private', group), len(identities))
                    projected[group] = group_token
                    wire = replace(wire, read_key=token, private_group_key=group_token, immutable_l2_bytes=footprint)
            events[index] = wire
        wire_graphs.append(events)
    covers = private_read_covers(projected)
    if covers:
        for events in wire_graphs:
            for index, wire in events.items():
                if wire.private_group_key in covers:
                    events[index] = replace(wire, private_group_covers=covers[wire.private_group_key])
    return wire_graphs, len(identities)


def replay_streaming_device(domains, blocks, compute_units, resident, *,
                            reuse_capacity=0, read_capacity=0, l2_rate=0.,
                            allow_cohorts=False, expose_loops=False, placement=None,
                            coarse_domains=None, without_wave_values=None):
    """Replay CTA work with CU-local resources and shared HBM/L2.

    Choose the dispatch scenario on whole operations before optional packet
    work. Extra dependency detail can fit the same scenario or fall back to
    that graph. It cannot change the number of CU replicas, flush points or
    launch classes merely because it added vertices to the clock graph.
    """
    reference = domains if coarse_domains is None else coarse_domains
    if not blocks or not any(key.startswith('MEMORY_')
                             for nodes, _ in reference for key in work_totals(nodes)):
        return None, {'reason': 'no streaming device work'}
    timelines = [Timeline(nodes, expose_loops=expose_loops, placement=placement, device_queue=True) for nodes, _ in reference]
    if any(t.opaque for t in timelines):
        return None, {'reason': 'opaque control scope has no streaming event order'}
    graphs = [t.graph(compact=True) for t in timelines]
    launch_counts = apportion_classes([weight for _, weight in reference], blocks)
    load = dispatch_event_count(graphs, launch_counts)
    event_budget = _DEVICE_EVENT_BUDGET
    compute_units = min(compute_units, blocks)
    replicas = cu_replicas(launch_counts, compute_units, load, event_budget)
    compute_units //= replicas
    counts = [n // replicas for n in launch_counts]
    if load // replicas > event_budget:
        batches = (device_cohorts(counts, [dispatch_units(g) for g in graphs], event_budget, compute_units * resident)
                   if allow_cohorts else ())
        if not batches:
            return None, {'estimated_dispatch_events': load, 'reason_code': 'event_budget',
                          'reason': 'device event budget exceeded by whole-operation graph'}
    else:
        batches = ((tuple(counts), 1),)
    coarse_visits = sum(dispatch_event_count(graphs, sizes) for sizes, _ in batches)
    static_cost = {'reference_dispatch_events': load, 'reference_replay_events': coarse_visits}
    if replicas > 1:
        static_cost['identical_cu_replicas'] = replicas
        if reuse_capacity:
            # Store completion belongs to a particular CTA and cannot be
            # inferred from a group request's last-replica clock.
            reuse_capacity = 0
            static_cost['cache_replay_store_note'] = 'no per-CTA store stamp in a replica group'
    if coarse_domains is not None:
        # The extra budget is for readiness detail only. Every graph uses
        # the same CU replicas, batches and canonical launch class counts.
        timelines, graphs, level, rejected = packet_graphs(
            (timelines, graphs), (('packets_and_waves', domains), ('packets', without_wave_values)),
            lambda fine: sum(dispatch_event_count(fine, sizes) for sizes, _ in batches) <= event_budget + coarse_visits,
            expose_loops=expose_loops, placement=placement, device_queue=True)
        static_cost['replay_graph_detail'] = level
        if rejected:
            static_cost['device_packet_fallback'] = rejected
    static_cost.update(estimated_dispatch_events=sum(n * len(g[1]) for n, g in zip(launch_counts, graphs)),
                       physical_dispatch_events=dispatch_event_count(graphs, launch_counts),
                       uncompressed_events=sum(n * len(t.events) for n, t in zip(launch_counts, timelines)),
                       replayed_dispatch_events=sum(dispatch_event_count(graphs, sizes) for sizes, _ in batches),
                       expanded_iterations=sum(t.expanded_iterations for t in timelines))
    wire_graphs = []
    if reuse_capacity or read_capacity:
        wire_graphs, unique_reads = bind_wire_graphs(timelines, graphs)
        if wire_graphs is None:
            wire_graphs = []
            reuse_capacity = read_capacity = 0
            static_cost['cache_replay_reason'] = 'incomplete device traffic bytes'
        else:
            static_cost['resident_read_identities'] = unique_reads
            if not any(w.read_key is not None and (replicas == 1 or not w.read_scope & ReadScope.CTA
                                                     or w.private_group_key is not None)
                       for g in wire_graphs for w in g.values()):
                read_capacity = 0
    variants = [placement.rotations(graph) for graph in graphs] if placement else [(g,) for g in graphs]
    if len(batches) == 1 and batches[0][1] == 1:
        finish, details = _replay_device_graphs(variants, counts, compute_units, resident, reuse_capacity, wire_graphs,
                                               placement=placement, read_capacity=read_capacity, l2_rate=l2_rate,
                                               replicas=replicas)
        if replicas > 1:
            details['mode'] = 'replicated_device_ports'
        return finish, dict(static_cost, **details)
    from collections import Counter
    finish = 0.
    totals = Counter()
    ports = Counter()
    minimum, maximum = None, 0
    for sizes, repeats in batches:
        time, proof = _replay_device_graphs(variants, sizes, compute_units, resident, reuse_capacity, wire_graphs,
                                           placement=placement, read_capacity=read_capacity, l2_rate=l2_rate,
                                           replicas=replicas)
        finish += time * repeats
        for key in ('scheduled_ctas', 'scheduled_events', 'forwarded_load_bytes', 'reload_considered',
                     'reload_within_window', 'mixed_request_hbm_order_ticks', 'stationary_read_l2_bytes', 'private_read_l2_bytes',
                     'l2_response_retimed_reads', 'replica_read_fill_events', 'replica_read_footprint_bytes_saved',
                     'replica_private_read_l2_bytes', 'replica_private_cover_l2_bytes',
                     'distinct_residency_l2_bytes', 'projected_private_read_l2_bytes'):
            totals[key] += proof.get(key, 0) * repeats
        ports.update({name: ticks * repeats for name, ticks in proof.get('device_port_work', {}).items()})
        lo = proof.get('reload_min_intervening_bytes')
        if lo is not None:
            minimum = lo if minimum is None else min(minimum, lo)
        maximum = max(maximum, proof.get('reload_max_intervening_bytes', 0))
    details = dict(static_cost, mode='drained_streaming_device_cohorts', active_cus=compute_units * replicas,
                   launch_classes=launch_counts, cohort_classes=batches,
                   contract='Same joint FIFO replay; drain between repeated balanced CTA cohorts',
                   **totals)
    details['device_port_work'] = dict(ports)
    if reuse_capacity:
        details.update(qualified_store_reload_window_bytes=reuse_capacity,
                       reload_min_intervening_bytes=minimum, reload_max_intervening_bytes=maximum)
    if read_capacity:
        details['stationary_read_capacity_bytes'] = read_capacity
    return finish, details


def _replay_device_graphs(variants, counts, compute_units, resident, reuse_capacity, wire_graphs, *,
                          placement=None, read_capacity=0, l2_rate=0., replicas=1):
    from collections import defaultdict, deque
    from .source_cache_replay import ReadResidency, ReuseClock, common_line_budget, common_line_key
    blocks = sum(counts)
    largest_device_request = max((amount for family in variants for ports in family[0][2]
                                  for port, amount in ports if isinstance(port, str) and port.startswith('MEMORY_')),
                                 default=0.) if replicas > 1 and read_capacity else 0.
    ledger = (ReuseClock(max((w.tail for g in wire_graphs for w in g.values()), default=0.)
                         + (replicas - 1) * largest_device_request)
              if reuse_capacity or read_capacity else None)
    readonly = ReadResidency(read_capacity) if read_capacity and l2_rate else None
    common, other_capacity = (common_line_budget(wire_graphs, read_capacity)
                              if readonly is not None and replicas > 1 else (frozenset(), read_capacity))
    other_ledger = ReuseClock(ledger.tail) if common else None
    other_residency = ReadResidency(other_capacity) if common else None
    stationary_bytes = private_bytes = replica_private_bytes = private_cover_bytes = 0
    distinct_residency_bytes = projected_private_bytes = 0
    retimed_reads = 0
    replica_fill_events = replica_footprint_saved = 0
    port_work = defaultdict(float)
    serialized_hbm_order = 0.
    forwarded=attempts=qualified=0
    reuse_min=math.inf
    reuse_max=0
    compute_units = min(compute_units, blocks)
    classes = iter(launch_classes(counts, blocks))
    per_cu = [{} for _ in range(compute_units)]
    calendar = []
    active = {}
    live_wires = {}
    stores = {}
    private_reads = defaultdict(set)
    device = {}
    waiting = defaultdict(deque)
    failed_read_route = set()
    wake_id = count()
    launched = 0
    end = 0.
    scheduled_events = 0

    def wake_at(time, key):
        heapq.heappush(calendar, (time, -1, next(wake_id), key))

    def queue_for(ready, cta, index, key, busy, wake):
        queue = waiting[key]
        if wake:
            if busy <= ready:
                return False
            # A partially shared multi-port event may have advanced the
            # resource clock since this wake was inserted.
            queue.appendleft((cta, index))
            wake_at(busy, key)
        elif busy > ready or queue:
            if not queue:
                wake_at(max(ready, busy), key)
            queue.append((cta, index))
        else:
            return False
        return True

    def launch(cu, time, slot):
        nonlocal launched, scheduled_events
        if launched >= blocks:
            return
        kind = next(classes)
        graph = variants[kind][placement.slot_offset(slot) if placement else 0]
        pending = graph[1].copy()
        active[launched] = (cu, ActiveCTA(graph, pending, [time] * len(pending), slot))
        scheduled_events += len(pending)
        if ledger is not None:
            live_wires[launched]=wire_graphs[kind]
            stores[launched]={}
        heapq.heappush(calendar, (time, launched, 0, ''))
        launched += 1

    for slot in range(min(resident, math.ceil(blocks / compute_units))):
        for cu in range(compute_units):
            launch(cu, 0., slot)
    while calendar:
        ready, cta, index, wake = heapq.heappop(calendar)
        if wake:
            queue = waiting[wake]
            if not queue:
                continue
            cta, index = queue.popleft()
        cu, state = active[cta]
        _, _, services = state.graph
        ports = services[index]
        if len(ports) == 1 and isinstance(ports[0][0], str) and ports[0][0].startswith('MEMORY_'):
            origin, single = ports[0]
            port = wake[1] if wake else origin
            wire = live_wires[cta][index] if ledger is not None else None
            request_bytes = wire.bytes * replicas if wire is not None else 0
            read_id = wire.read_key if readonly is not None and origin == 'MEMORY_HBM' else None
            private = read_id is not None and wire.read_scope & ReadScope.CTA
            projected_private = (private and (replicas == 1 or not reuse_capacity)
                                 and wire.private_group_key is not None and wire.immutable_l2_bytes > 0)
            if private:
                if projected_private:
                    read_id = (cta, wire.private_group_key)
                else:
                    read_id = (cta, read_id) if replicas == 1 else None
            # Replicas of a TTGIR-proved identical immutable packet can
            # touch the same cache lines. Their physical channel requests
            # and last-member CTA join still pay the complete group. Keep
            # the separate store-reload traffic distance untouched.
            shared_fill = (replicas > 1 and read_id is not None and not private and not reuse_capacity
                           and 0 < wire.immutable_l2_bytes < request_bytes)
            footprint = wire.immutable_l2_bytes if shared_fill else request_bytes
            if projected_private:
                # Different replicas may refer to completely different
                # rows. Credit only each member's own repeated request, and
                # bound the cache union by the sum across all members.
                footprint = max(footprint, replicas * wire.immutable_l2_bytes)
            # Unknown/private events keep a full distinct-footprint charge
            # for each physical replica; every shared line is already paid
            # once in the fixed reservation. Backing bytes remain separate.
            other_footprint = (replicas * wire.l2_line_bound if other_residency is not None
                               and common_line_key(wire) not in common else 0)
            event_key = cta, index
            covered_by_group = covered_by_distinct = False
            if read_id is not None and event_key not in failed_read_route:
                covered = readonly.covers(read_id, ready, ledger.total, footprint)
                if not covered and other_residency is not None:
                    covered_by_distinct = other_residency.covers(read_id, ready, other_ledger.total, other_footprint)
                if not covered and not covered_by_distinct and projected_private and wire.private_group_covers:
                    for cover in wire.private_group_covers:
                        ordinary = [readonly.covers((cta, p), ready, ledger.total, footprint) for p in cover]
                        if all(ordinary):
                            covered_by_group = True
                        elif other_residency is not None and all(
                                hit or other_residency.covers((cta, part), ready, other_ledger.total, other_footprint)
                                for hit, part in zip(ordinary, cover)):
                            covered_by_group = covered_by_distinct = True
                        if covered_by_group:
                            break
                if covered or covered_by_group or covered_by_distinct:
                    port = 'MEMORY_L2'
                elif port == 'MEMORY_L2':
                    # The footprint can leave L2 while waiting behind older
                    # traffic. Recheck at service; a failed reroute uses HBM
                    # without bouncing between the two wait queues.
                    failed_read_route.add(event_key)
                    port = origin
                if wake and wake[1] != port:
                    if waiting[wake]:
                        wake_at(max(device.get(wake[1], 0.), ready), wake)
                    wake = ''
            hot = read_id is not None and port == 'MEMORY_L2'
            if hot:
                single = l2_rate * wire.bytes
            amount = single * replicas
            join_delay = amount - single
            warmed_response = False
            if hot:
                tail = wire.tail if wire.l2_reply_ticks is None else wire.l2_reply_ticks
                response = max(single, tail)
                join_delay += response - wire.tail
                warmed_response = response < wire.tail
            busy = device.get(port, 0.)
            key = -1, port
            if queue_for(ready, cta, index, key, busy, wake):
                continue
            if warmed_response:
                retimed_reads += replicas
            physical = amount
            if ledger is not None:
                if wire.tag is not None:
                    stores[cta][wire.tag] = ledger.stamp(ready)
                if read_id is not None:
                    failed_read_route.discard(event_key)
                    if private:
                        private_reads[cta].add(read_id)
                    if hot:
                        stationary_bytes += request_bytes
                        if private:
                            private_bytes += request_bytes
                        if projected_private:
                            projected_private_bytes += request_bytes
                            if replicas > 1:
                                replica_private_bytes += request_bytes
                        if covered_by_group:
                            private_cover_bytes += request_bytes
                        if covered_by_distinct:
                            distinct_residency_bytes += request_bytes
                    # On an HBM miss, the first physical copy fills the
                    # shared lines. The local SSA group still returns only
                    # after the last copy. A not-yet-complete fill never
                    # merges another miss or erases its backing charge.
                    if shared_fill:
                        replica_fill_events += not hot
                        replica_footprint_saved += request_bytes - footprint
                    fill_tail = wire.tail if shared_fill else wire.tail + join_delay
                    readonly.admit(read_id, ready, ledger.stamp(ready), fill_tail, hot)
                    if other_residency is not None:
                        other_residency.admit(read_id, ready, other_ledger.stamp(ready), fill_tail, hot)
                elif port == 'MEMORY_HBM' and wire.reload_of in stores[cta]:
                    attempts += 1
                    distance = ledger.total - stores[cta][wire.reload_of] + wire.bytes
                    reuse_min = min(reuse_min, distance)
                    reuse_max = max(reuse_max, distance)
                    if distance <= reuse_capacity:
                        qualified += 1
                        if (wire.hot_ticks <= amount * wire.hot_bytes / wire.bytes
                                and wire.hot_ticks <= wire.tail and device.get('MEMORY_L2', 0.) <= ready
                                and not waiting[-1, 'MEMORY_L2']):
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
                ledger.admit(ready, footprint)
                if other_ledger is not None and other_footprint:
                    other_ledger.admit(ready, other_footprint)
            port_work[port] += physical
            device[port] = ready + amount
            if waiting[key]:
                wake_at(device[port], key)
            ready += join_delay
        elif len(ports) == 1:
            port, amount = ports[0]
            local = per_cu[cu]
            key = cu, port
            if queue_for(ready, cta, index, key, local.get(port, 0.), wake):
                continue
            local[port] = ready + amount
            if waiting[key]:
                wake_at(local[port], key)
        elif ports:
            local = per_cu[cu]
            start = max(ready, max(local.get(port, 0.) for port, _ in ports))
            if calendar and start > calendar[0][0]:
                heapq.heappush(calendar, (start, cta, index, ''))
                continue
            for port, amount in ports:
                local[port] = start + amount
            ready = start
        if index == len(services) - 1:
            del active[cta]
            if ledger is not None:
                del live_wires[cta]
                del stores[cta]
            if cta in private_reads:
                keys = private_reads.pop(cta)
                readonly.forget(keys)
                if other_residency is not None:
                    other_residency.forget(keys)
            end = max(end, ready)
            launch(cu, ready, state.slot)
        else:
            for arrival, child in ready_successors(state, index, ready):
                heapq.heappush(calendar, (arrival, cta, child, ''))
    if active or launched != blocks:
        raise ValueError('Device replay did not retire every scheduled CTA')
    finish = max(end, max(device.values(), default=0.),
                 max((max(cu.values(), default=0.) for cu in per_cu), default=0.))
    proof={'mode': 'streaming_device_ports', 'scheduled_ctas': launched * replicas,
                    'active_cus': compute_units * replicas, 'scheduled_events': scheduled_events * replicas,
                    'contract': 'deterministic ready-time FIFO device service; CU-local issue/LDS clocks remain separate'}
    proof['device_port_work'] = dict(port_work)
    if reuse_capacity:
        proof.update(reload_considered=attempts,reload_within_window=qualified,forwarded_load_bytes=forwarded,
                     qualified_store_reload_window_bytes=reuse_capacity,
                     reload_min_intervening_bytes=None if reuse_min==math.inf else reuse_min,
                     reload_max_intervening_bytes=reuse_max,
                     mixed_request_hbm_order_ticks=serialized_hbm_order)
    if readonly is not None:
        proof.update(stationary_read_l2_bytes=stationary_bytes, private_read_l2_bytes=private_bytes,
                     stationary_read_capacity_bytes=read_capacity, l2_response_retimed_reads=retimed_reads,
                     replica_read_fill_events=replica_fill_events,
                     replica_read_footprint_bytes_saved=replica_footprint_saved,
                     replica_private_read_l2_bytes=replica_private_bytes,
                     replica_private_cover_l2_bytes=private_cover_bytes,
                     projected_private_read_l2_bytes=projected_private_bytes)
    if common:
        proof.update(resident_common_lines_reserved_bytes=read_capacity - other_capacity,
                     distinct_residency_l2_bytes=distinct_residency_bytes)
    return finish,proof
