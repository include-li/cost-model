"""Compile the shared CTA clocks to port admissions and replay resident CTAs.

An admission waits for its actual producer clocks and the ports it uses,
not for other ports used elsewhere in the CTA. Branch envelopes and compact
loops retain their max-plus transfer; their shared service is still reserved
as one conservative interval, without expanding unknown paths or iterations.
"""
import heapq
import math
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from itertools import count

from .algebra import (COUNTER_MAX, Flow, Loop, Schedule, Work, counter_limits,
                      memory_backend, queued_lds_wave, walk, work_totals)
from .clock_compaction import defer_zero_joins
from .clock_rows import (BLOCK_BITS, BLOCK_SIZE, ClockInputs, ClockRow, ClockRows, active_indices,
                         block_origins, contract_dense_row, contraction_cost, successor_links)
from .resident_bound import cu_refill_is_bounded, cu_resident_is_bounded, refill_envelope
from .source_read_reuse import ReadScope, immutable_footprint_bound
from .source_relative_reads import private_read_covers
from .source_vmem_response import ORDERED_RAW_REPORTS
from .dispatch_program import (ClockProgram, bind_port_indices, device_port, exclusive_ports,
                               ordered_port_projection)
from ..execution import replay_result


# At this scale successive join substitutions can produce millions of
# one-use weighted blocks. Accumulate each row once before interning it.
_DENSE_CONTRACTION_EDGES = 8_000_000


def expose_mandatory_blocks(flow, *, active_guard=True):
    """Keep the timed path of a guard, or expose mandatory blocks.

    Between two mandatory nodes all other nodes form a closed path envelope;
    its exit join has the same clocks as the original edges to the next cut.
    Bit masks are dominator sets in the already proved topological order.
    """
    blocks = flow.blocks
    dom = {}
    ancestors = {parent for _, _, incoming in blocks for parent in incoming}
    # An empty exit is a strict prefix of any other path through its parent.
    # Keep the branch at that parent and charge the feasible active path.
    # There is no payload assumption, branch frequency, or bypass effect.
    if active_guard and any(not body and len(parents) == 1 and block not in ancestors
           for block, body, parents in blocks):
        active = tuple((block, body, parents) for block, body, parents in blocks
                       if body or len(parents) != 1 or block in ancestors)
        if all(parents == (() if i == 0 else (active[i - 1][0],))
               for i, (_, _, parents) in enumerate(active)):
            return [node for _, body, _ in active for node in body]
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
            defined.update(node.issue_results if isinstance(node, Work) else ())
            defined.update(token for token, _, _ in node.lds_results)
    return live, defined


def hbm_share(work, scale):
    """Price an HBM request against one CU's share of the device port."""
    if 'MEMORY_HBM' not in work.services:
        return work

    def time(row):
        if row is None or 'MEMORY_HBM' not in row:
            return row
        return dict(row, MEMORY_HBM=row['MEMORY_HBM'] * scale)

    return replace(work, services=time(work.services), issue=time(work.issue),
                   completion=time(work.completion))


def scale_scope_hbm(node, scale):
    if isinstance(node, Loop):
        return replace(node, body=[scale_scope_hbm(item, scale) for item in node.body])
    if isinstance(node, Flow):
        return replace(node, blocks=tuple((name, [scale_scope_hbm(item, scale) for item in body], parents)
                                          for name, body, parents in node.blocks))
    return hbm_share(node, scale)


class Timeline(Schedule):
    def __init__(self, nodes, *, expose_loops=False, placement=None, device_queue=False, refinement=False,
                 alias_facts=None, loop_facts=None, hbm_scale=1):
        super().__init__({family: min(threshold, COUNTER_MAX.get(family, threshold))
                          for family, threshold in counter_limits(nodes).items()}, alias_facts=alias_facts,
                         loop_facts=loop_facts)
        self.clock_rows = ClockRows()
        self.events = [({}, ())]  # Event zero is CTA admission.
        self.wire_events = {}
        self.active_wire = None
        # An opaque/native-unmatched event can impede a later report, but
        # need not spoil every subsequently provable RAW for this CTA.
        self.vmem_order_known = bool(device_queue and placement and placement.waves >= 1)
        self.track_unmatched_vmem = self.vmem_order_known and any(
            w.wire is not None and w.wire.read_key is not None and w.wire.l2_reply_ticks is not None
            for w in walk(nodes))
        self.vmem_reply_clock = {}
        self.vmem_unmatched_clock = {}
        self.wave_vmem_returns = ({} if placement and placement.waves > 1 and any(
            isinstance(w, Work) and ((w.oob_buffer_report or w.wave_vmem_reply) and w.logical_wave is not None
                                    or any(wave is not None for _, _, wave in w.clock_transfers))
            for w in walk(nodes)) else None)
        self.active_report = False
        self.active_wave_report = False
        self.active_unmatched = False
        self.placement = placement
        self.device_queue = device_queue
        self.hbm_scale = hbm_scale
        self.active_lanes = {}
        self.active_issuers = ()
        self.dispatch_pending = False
        self.scalar_instructions = 1
        self.wave_state_ready = {}
        self.loop_issue_ready = {}
        self.loop_group_ready = {}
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

    def join_clocks(self, *clocks):
        return self.clock_rows.join(*clocks)

    def shift_clock(self, clock, amount):
        return self.clock_rows.shift(clock, amount)

    def reserve(self, arrival, services):
        start = self.reserve_ports(arrival, services)
        if self.dispatch_pending and services:
            self.dispatch_pending = False
            admitted = self.shift_clock(start, self.placement.wave_revisit_ticks * self.scalar_instructions)
            for wave in self.active_issuers:
                self.wave_issue['wave_dispatch', wave] = admitted
        return start

    def reserve_ports(self, arrival, services):
        groups = admission_groups(services, self.placement, self.active_lanes, self.active_issuers)
        if not groups:
            return arrival
        if len(groups) > 1:
            # The same instruction family on independent SIMD lanes need
            # not acquire every lane at once. Keep the whole-SSA join and
            # its return tail after the last admission.
            return self.checkpoint(self.join_clocks(*(self.event(arrival, group) for group in groups)))
        used, = groups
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
        if work.loop_issue_boundary:
            # A wave can cross the latch once all its previous
            # instructions have issued. Asynchronous returns remain on
            # their SSA and counter clocks.
            clocks = defaultdict(list)
            for (_, wave), clock in self.wave_issue.items():
                clocks[wave].append(clock)
            group = self.checkpoint(self.join_clocks(*self.whole_issue.values()))
            self.loop_issue_ready = {
                wave: self.checkpoint(self.join_clocks(group, *clocks[wave]))
                for wave in range(self.placement.waves)
            } if self.placement is not None else {None: group}
            self.loop_group_ready = self.checkpoint(self.join_clocks(*self.loop_issue_ready.values()))
            return
        if self.hbm_scale != 1:
            work = hbm_share(work, self.hbm_scale)
        self.active_wire=work.wire
        if (self.vmem_order_known or self.track_unmatched_vmem) and (
                work.counter == 'vmem' or work.request == 'vmem' or work.services.get('VMEM', 0.)
                or any(isinstance(p, str) and p.startswith('MEMORY_') for p in work.services)):
            # GFX9 SIInsertWaitcnts handles ordinary GLOBAL and BUFFER
            # loads as no-sampler VMEM reports, unlike images or memory
            # that can take either shared or global routing. Require a
            # shaped, measured source witness before refining a reply.
            occupancy = work.services if work.issue is None else work.issue
            exact_waves = tuple(sorted(w for p, w, amount in work.wave_services if p == 'VMEM' and amount > 0.))
            oob = (work.oob_buffer_report and self.placement.waves == 1 and not work.reads and
                   not work.writes and self.active_wire is None and set(work.services) <= {'VMEM', 'VALU'}
                   and occupancy.get('VMEM', 0.) > 0.)
            raw_report = (work.reads and not work.writes and self.active_wire is not None
                          and self.active_wire.report_kind in ORDERED_RAW_REPORTS
                          and not self.active_wire.port_bytes and set(work.services) == {'VMEM','MEMORY_HBM'}
                          and occupancy.get('MEMORY_HBM',0.) > 0.
                          and self.active_wire.tail == max(work.latency,(work.completion or {}).get('MEMORY_HBM',0.)))
            qualified = oob or (raw_report and work.logical_wave is None and
                                (self.placement.waves == 1 or exact_waves == tuple(range(self.placement.waves))))
            self.active_wave_report = bool(raw_report and self.wave_vmem_returns is not None
                                           and work.wave_vmem_reply and work.logical_wave is not None
                                           and exact_waves == (work.logical_wave,)
                                           and (self.active_wire.read_key is not None or
                                                self.active_wire.cold_delivery_ticks is not None)
                                           and self.active_wire.l2_reply_ticks is not None)
            self.active_report = qualified and (self.vmem_order_known or (
                self.active_wire is not None and (self.active_wire.read_key is not None or
                                                  self.active_wire.cold_delivery_ticks is not None)
                and self.active_wire.l2_reply_ticks is not None))
            self.active_unmatched = self.track_unmatched_vmem and not self.active_report
            if not qualified:
                self.vmem_order_known = False
        if self.active_wire is not None and not (self.active_report or self.active_wave_report) and self.active_wire.l2_reply_ticks is not None:
            self.active_wire = replace(self.active_wire, l2_reply_ticks=None)
        if self.placement and work.wave_services:
            self.active_lanes = self.placement.lanes(work.wave_services)
            if self.placement.wave_dispatch_quantum:
                self.active_issuers = tuple(sorted({wave for port, wave, amount in work.wave_services if amount > 0.}))
                self.dispatch_pending = bool(self.active_issuers)
                self.scalar_instructions = work.scalar_instructions
        try:
            super().issue(work)
            if work.barrier and work.barrier_scope == 'lds_publication':
                # The barrier's control clock already joins every prior
                # instruction's issue. No stale wave-local chains cross it.
                self.whole_issue.clear()
                self.wave_issue.clear()
                self.wave_state_ready.clear()
                self.loop_issue_ready.clear()
                self.loop_group_ready = {}
        finally:
            self.active_wire=None
            self.active_report=False
            self.active_wave_report=False
            self.active_unmatched=False
            self.active_lanes = {}
            self.active_issuers = ()
            self.dispatch_pending = False
            self.scalar_instructions = 1

    def memory_completion_lag(self, work, port, completion, reuse_delivery):
        wire = self.active_wire
        if (port == 'MEMORY_HBM' and wire is not None and wire.cold_delivery_ticks is not None
                and (not self.device_queue or (wire.read_key is None and not (self.active_wave_report or self.active_report)))
                and not wire.port_bytes and not work.writes):
            # The issue/idle-RAW event remains separate. A congested HBM
            # gate only extends the physical transfer and return leg.
            return completion + wire.cold_delivery_ticks
        return super().memory_completion_lag(work, port, completion, reuse_delivery)

    def issue_completion_latency(self, work):
        if ((self.active_report or self.active_wave_report) and self.active_wire is not None
                and self.active_wire.read_key is not None and self.active_wire.l2_reply_ticks is not None):
            # The physical-request vertex still supplies the full cold RAW
            # when there is no hit. Do not also anchor that RAW at issue:
            # that would defeat a valid hot response even with no queue.
            return 0.
        latency = super().issue_completion_latency(work)
        if self.placement is not None and self.placement.shared_scalar_issue and 'SALU' in work.services:
            scalar = [amount for port, _, amount in work.wave_services if port == 'SALU']
            if scalar:
                budget = max(scalar)
                grouped = math.fsum(scalar) - budget if work.logical_wave is None else 0.
                # The shared scalar unit can take work each CU turn, but
                # one wave can issue its next instruction only on a revisit.
                count = self.scalar_instructions
                spacing = (count - 1) * (self.placement.wave_revisit_ticks - budget / count)
                latency += max(grouped, spacing)
        return latency

    def bind_wave_report(self, wave, finish):
        if self.wave_vmem_returns is None:
            return finish
        order = self.checkpoint(self.join_clocks(self.wave_vmem_returns.get(wave, {}), finish))
        self.wave_vmem_returns[wave] = order
        return order

    def reported_completion(self, work, finish):
        if work.wave_state_release:
            self.wave_state_ready[work.logical_wave] = finish
        if self.active_report:
            # Each wave reports in issue order. If both groups have every
            # wave, their whole-SSA maxima obey the same order (even though
            # unrelated lanes are not synchronized). Complete groups retain
            # that property when two waves time-share a SIMD; the admission
            # clock already pays all their issue work. This is a return edge,
            # not an enqueue dependency.
            # For unmatched earlier memory, retain a conservative whole
            # completion floor. We do not establish that native class's
            # order or move its admission. Once it has finished, it cannot
            # suppress a separately proved warm result for the rest of the
            # CTA (e.g. residual store before a normalization weight read).
            finish = self.checkpoint(self.join_clocks(self.vmem_reply_clock, self.vmem_unmatched_clock, finish))
            self.vmem_reply_clock = finish
        if self.wave_vmem_returns is not None and (work.counter == 'vmem' or work.request == 'vmem'
                or work.services.get('VMEM', 0.) or work.wave_vmem_reply):
            # Buffer results are observed in-order within a reporting wave.
            # Drain other possibly mixed events conservatively *on that
            # wave*, not across every HBM producer in the CTA.
            waves = ((work.logical_wave,) if work.logical_wave is not None else
                     tuple(w for p,w,n in work.wave_services if p == 'VMEM' and n > 0.) or range(self.placement.waves))
            for wave in waves:
                order = self.bind_wave_report(wave, finish)
                if work.oob_buffer_report or work.wave_vmem_reply:
                    finish = order
        if self.active_unmatched:
            # A later full-wave-group report is still conservatively held
            # by all unmatched earlier events, *after* same-wave ordering.
            self.vmem_unmatched_clock = self.checkpoint(self.join_clocks(self.vmem_unmatched_clock, finish))
        return finish

    def issue_floor(self, issue):
        return self.placement.issue_floor(issue, self.active_lanes) if self.placement else issue

    def issue_clocks(self, work, families):
        if self.placement is None or work.logical_wave is None:
            clocks = super().issue_clocks(work, families)
        else:
            # Separate waves can enter different pipelines concurrently.
            # Sharing a SIMD is decided on the physical service ports.
            wave = work.logical_wave
            clocks = (self.join_clocks(self.whole_issue.get(p, {}), self.wave_issue.get((p, wave), {}))
                      for p in families)
        if families and self.loop_issue_ready:
            clocks = (*clocks, self.loop_issue_ready.get(work.logical_wave, self.loop_group_ready))
        if self.wave_state_ready and families:
            # A modeled phase can leave VCC or another wave-private state
            # live. Explicit owners wait only for their own release. An
            # anonymous issue is not evidence that those waves are absent.
            state = (tuple(self.wave_state_ready.get(w, {}) for w in self.active_issuers)
                     if self.active_issuers else tuple(self.wave_state_ready.values()))
            clocks = (*clocks, *state)
        if not self.active_issuers:
            return clocks
        # The same wave cannot dispatch two instructions to two pipes in
        # one issue slot. This is an admission interlock, not a dependency
        # on execution/return or another CUDA-style resource reservation.
        return (*clocks, *(self.wave_issue.get(('wave_dispatch', w), {}) for w in self.active_issuers))

    def record_issue(self, work, port, finish):
        if self.placement is None or work.logical_wave is None:
            self.whole_issue[port] = finish
            return super().record_issue(work, port, finish)
        self.wave_issue[port, work.logical_wave] = finish
        # Retain the complete issue history for barriers, grouped work and
        # transfers to the compact max-plus representation.
        self.ports[port] = self.checkpoint(self.join_clocks(self.ports.get(port, {}), finish))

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
            exposed = expose_mandatory_blocks(node, active_guard=not self.device_queue)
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
        if self.hbm_scale != 1:
            # The compact max-plus body does not go through Timeline.issue.
            # Apply the same port price to its recurrence and reservation.
            node = scale_scope_hbm(node, self.hbm_scale)
        services = work_totals([node])
        incoming, _ = live_in([node])
        ready = self.join_clocks(self.pc, self.control, *(self.values[v] for v in incoming if v in self.values))
        if self.wave_vmem_returns is not None:
            ready = self.join_clocks(ready, *self.wave_vmem_returns.values())
        admitted = self.reserve(ready, services)
        scope.control = admitted
        scope.run_node(node)
        # Do not free a CTA while the opaque scope still owes reserved work.
        scope.finish = self.checkpoint(self.join_clocks(
            scope.finish, self.shift_clock(admitted, max(services.values(), default=0.))))
        self.__dict__.update(scope.__dict__)
        self.whole_issue = dict(self.ports)
        self.wave_issue.clear()
        if self.wave_vmem_returns is not None:
            self.wave_vmem_returns = dict.fromkeys(range(self.placement.waves), self.finish)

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

    def graph(self, *, compact=False, defer_zero=False):
        if compact:
            result = (compact_clock_events(self.events, defer_zero=True) if defer_zero
                      else compact_clock_events(self.events))
            if isinstance(result, ClockInputs):
                return result, list(map(len, result.rows)), [ports for _, ports in self.events]
            events, ids = result
        else:
            events, ids = self.events, tuple(range(len(self.events)))
        indices = active_indices(ids, len(self.events))
        rows = tuple(clock or ({0: 0.} if target else {}) for target, (clock, _) in enumerate(events))
        indegrees = list(map(len, rows))
        uses = (ClockInputs(rows, ids, indices) if any(isinstance(row, ClockRow) for row in rows)
                else successor_links(rows, indices))
        return uses, indegrees, [services for _, services in events]


def compact_clock_events(events, *, defer_zero=False):
    """Contract clocks that reserve no ports: max-plus edge substitution.

    A checkpoint with neither dispatch nor retirement only broadcasts its
    maximum predecessor time. Substituting that maximum at each reader
    preserves all port arrival/retirement times, while participating event
    order is still the original order. Never grow a dense fan-in × fan-out
    graph just to remove a vertex. CTA admission and retirement are sticky.
    """
    incoming = [clock or ({0: 0.} if i else {}) for i, (clock, _) in enumerate(events)]
    removable = [i not in (0, len(events) - 1) and not services for i, (_, services) in enumerate(events)]
    fanout = [0] * len(events)
    ranges = Counter()
    repeated = Counter()
    for row in incoming:
        if isinstance(row, ClockRow):
            ranges.update(row.ranges)
        else:
            for parent in row:
                if removable[parent]:
                    fanout[parent] += 1
    for region, multiplicity in ranges.items():
        for block in region.blocks:
            repeated[block.index, block.origins] += multiplicity
    del ranges
    # Substituting i only adds readers to its predecessors, which have
    # already been visited. Future clocks still have the original fanout,
    # and their edges to removed clocks still have their original weights.
    for (index, mask), multiplicity in repeated.items():
        for parent in block_origins(index, mask):
            if removable[parent]:
                fanout[parent] += multiplicity
    # Even a sequence of one-reader joins can be quadratic: eliminating
    # each prefix copies the entire growing dependency set to the next
    # join. Charge substitutions to the original sparse edge count. A
    # retained join is exact and forwards in place during replay.
    original_edges = sum(map(len, incoming))
    work_left = 4 * original_edges
    use_scratch = original_edges >= _DENSE_CONTRACTION_EDGES
    if defer_zero and use_scratch and any(isinstance(row, ClockRow) for row in incoming):
        deferred = defer_zero_joins(incoming, removable, fanout, work_left)
        if deferred is not None:
            ids = tuple(range(len(events)))
            return ClockInputs(tuple(incoming), ids, ids, deferred)
    clocks = ClockRows()
    removed = [None] * len(events)
    masks = [0] * ((len(events) + BLOCK_SIZE - 1) // BLOCK_SIZE)
    kept, ids = [], []
    for i, (incoming_row, (_, ports)) in enumerate(zip(incoming, events)):
        # Dense contraction consumes only readers of earlier vertices, so
        # the current fanout remains the original count for its degree test.
        row = (contract_dense_row(incoming_row, removed, masks, fanout) if use_scratch
               else clocks.contract(incoming_row, removed, masks))
        if removable[i]:
            cost = contraction_cost(len(row), fanout[i])
            if cost is not None and cost <= work_left:
                work_left -= cost
                # Wide eliminated rows have at most one reader, so there
                # is no need to flatten their weighted blocks eagerly.
                removed[i] = row if fanout[i] else None
                masks[i >> BLOCK_BITS] |= 1 << (i % BLOCK_SIZE)
                continue
        if use_scratch and not isinstance(row, ClockRow):
            row = clocks.widen(row)
        kept.append((row, ports))
        ids.append(i)
    return kept, tuple(ids)


@dataclass(slots=True)
class ActiveCTA:
    graph: tuple
    pending: list
    arrivals: list
    slot: int = 0
    program: ClockProgram | None = None
    origin: float = 0.
    stamps: list | None = None
    block_values: list | None = None
    shape_values: list | None = None


def clock_state(graph, program, time, slot):
    # Most events have one predecessor. Only a genuine join needs a counter
    # and an accumulated timestamp per resident CTA.
    if program is None:
        if isinstance(graph[0], ClockInputs):
            program = ClockProgram.compile(graph)
        else:
            return ActiveCTA(graph, graph[1].copy(), [time] * len(graph[1]), slot)
    if program.pull:
        return ActiveCTA(graph, list(program.joins), [], slot, program, time,
                         stamps=[time] * len(graph[0].indices),
                         block_values=[None] * len(program.weights.blocks),
                         shape_values=[None] * len(program.weights.shapes))
    if program.shifted is not None:
        return ActiveCTA(graph, list(program.joins), [time] * len(program.joins), slot, program, time,
                         stamps=[None] * len(graph[2]), shape_values=[None] * len(program.shifted.bases))
    return ActiveCTA(graph, list(program.joins), [time] * len(program.joins), slot, program, time)


def pull_clock_value(state, row):
    latest = state.origin
    weights = state.program.weights
    for block in reversed(weights.rows[row]):
        value = state.block_values[block]
        if value is None:
            terms = weights.blocks[block]
            shape = terms.latest_parents
            if shape is not None:
                stamp = state.shape_values[shape]
                if stamp is None:
                    stamp = max(state.stamps[parent] for parent in weights.shapes[shape])
                    state.shape_values[shape] = stamp
                # Both operands separately upper-bound every pair in
                # this block. The original floating addition is monotone.
                if stamp + terms.maximum_lag <= latest:
                    continue
            value = state.origin
            for parent, lag in terms.entries:
                value = max(value, state.stamps[parent] + lag)
            state.block_values[block] = value
        latest = max(latest, value)
    return latest


def pull_ready_successors(state, index, tick):
    inputs = state.graph[0]
    state.stamps[inputs.ids[index]] = tick
    program = state.program
    links, slots, publish = program.links, program.join_slots, program.publish
    pending = state.pending
    rows = len(inputs.rows)
    events = []
    notifications = [index]
    while notifications:
        for child, _ in links[notifications.pop()]:
            slot = slots[child]
            if slot >= 0:
                pending[slot] -= 1
                if pending[slot]:
                    continue
            if child < rows:
                ready = pull_clock_value(state, child)
                if publish[child]:
                    events.append((ready, child))
                    continue
                state.stamps[inputs.ids[child]] = ready
            notifications.append(child)
    return events


def ready_successors(state, index, tick):
    """Propagate clock-only joins without scheduling them on the heap.

    Only admissions and retirement can change a physical resource or launch
    another CTA. When all parents of an internal clock are bound, its time
    is already final; forwarding it early does not change the readiness or
    tie order of any physical event.
    """
    arrivals, pending, program = state.arrivals, state.pending, state.program
    if program is not None and program.weights is not None:
        return pull_ready_successors(state, index, tick)
    events = []
    if program is not None:
        links, slots, publish = program.links, program.join_slots, program.publish
        origin, shifted = state.origin, program.shifted
        stamps, shape_values = state.stamps, state.shape_values
        stamp_count = len(stamps) if stamps is not None else 0
        joins = []
        while True:
            if shifted is not None:
                if index < stamp_count:
                    stamps[index] = tick
                elif (action := shifted.actions[index]) is not None:
                    tick = shifted.value(action, stamps, shape_values, origin)
            for child, delta in links[index]:
                arrival = tick + delta
                slot = slots[child]
                if slot < 0:
                    ready = arrival if arrival > origin else origin
                else:
                    prior = arrivals[slot]
                    if arrival > prior:
                        arrivals[slot] = ready = arrival
                    else:
                        ready = prior
                    remaining = pending[slot] - 1
                    pending[slot] = remaining
                    if remaining:
                        continue
                if publish[child]:
                    events.append((ready, child))
                else:
                    joins.append((child, ready))
            if not joins:
                return events
            index, tick = joins.pop()
    uses, _, ports = state.graph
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
                events.append((ready, child))
            else:
                joins.append((child, ready))
        if not joins:
            return events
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
DEVICE_REFINEMENT_EVENT_BUDGET = 1 << 21


def admission_groups(services, placement, lanes, issuers=()):
    """The physical vertices emitted by reserve(), with no dependency clocks."""
    if placement and any(not memory_backend(key) for key in services):
        used = placement.ports(services, lanes)
    else:
        used = tuple(sorted((port, amount) for port, amount in services.items() if amount))
    if not used:
        return ()
    split = len(used) > 1 and len(lanes) == len(used) and len({port[0] for port, _ in used}) == 1
    if not issuers or not needs_dispatch_service(services, placement):
        return tuple((entry,) for entry in used) if split else (used,)
    # The selected SIMD can co-issue different instruction categories
    # from sibling waves. Keep the shared start rate for each category.
    quantum = placement.wave_dispatch_quantum
    families = tuple(category for key in sorted(services) if (category := dispatch_category(key)) is not None)
    if split:
        waves_by_lane = Counter(w % placement.simds for w in issuers)
        dispatch, = families
        return tuple((entry, (dispatch, quantum * waves_by_lane[entry[0][1]])) for entry in used)
    return ((*used, *((family, quantum * len(issuers)) for family in families)),)


def dispatch_category(port):
    if port not in ('VALU', 'MATRIX') and not memory_backend(port):
        return 'DISPATCH_' + port
    return None


def needs_dispatch_service(services, placement):
    # The four-way vector issue clock already accounts for sustained
    # VALU/MATRIX issue. Use an explicit shared start for non-vector or
    # mixed admissions, whose pressure depends on actual issuing waves.
    return (placement is not None and placement.shared_scalar_issue
            and any(dispatch_category(key) for key in services))


def work_admissions(work, placement):
    lanes = placement.lanes(work.wave_services) if placement and work.wave_services else {}
    compute = {key: amount for key, amount in work.services.items() if not memory_backend(key)}
    issuers = (tuple({w for _, w, n in work.wave_services if n > 0})
               if lanes and placement.wave_dispatch_quantum and needs_dispatch_service(compute, placement) else ())
    occupancy = work.services if work.issue is None else work.issue
    return len(admission_groups(compute, placement, lanes, issuers)) + sum(
        bool(amount and work.services.get(key)) for key, amount in occupancy.items() if memory_backend(key))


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
    return getattr(node, 'packet_count', 1)


@dataclass(frozen=True)
class ReplayShape:
    opaque: int
    expanded_iterations: int
    dispatch_units: int
    recurrent_hbm_scopes: int


class ReplayPreparation:
    """Prepare a launch once. No clocks, queues or cache fills live here."""
    def __init__(self, placement, expose_loops, *, hbm_scale=1):
        self.placement = placement
        self.hbm_scale = hbm_scale
        self.expose_loops = expose_loops
        self.shapes = {}
        self.admissions = {}
        self.materialized = {}
        self.alias_facts = {}
        self.loop_facts = {}

    def bind(self, nodes):
        if id(nodes) not in self.materialized:
            self.materialized[id(nodes)] = nodes, materialize_packets(nodes)
        return self.materialized[id(nodes)][1]

    def describe(self, nodes, refinement, device_queue=False):
        budget = _LOOP_WORK_BUDGET * (2 if refinement else 1) if self.expose_loops else 0
        key = id(nodes), budget, device_queue
        if key in self.shapes:
            return self.shapes[key][1]

        recurrent_hbm_scopes = 0

        def has_service(node):
            if isinstance(node, Loop):
                return bool(node.count and any(has_service(item) for item in node.body))
            if isinstance(node, Flow):
                return any(has_service(item) for _, body, _ in node.blocks for item in body)
            # Both deferred wave representations conserve the parent's
            # service. Counting an opaque scope needs presence only.
            work = node if isinstance(node, Work) else node.work
            return any(work.services.values())

        def opaque_admissions(node):
            entry = self.admissions.get(id(node))
            if entry is None:
                # Timeline reserves a compact scope's complete service at
                # one admission. Schedule evaluates the internal recurrence
                # without emitting additional calendar events.
                entry = node, int(has_service(node))
                self.admissions[id(node)] = entry
            return entry[1]

        def scan(body, expanding=False):
            nonlocal budget, recurrent_hbm_scopes
            opaque = iterations = admissions = 0
            for node in body:
                if isinstance(node, Flow):
                    exposed = expose_mandatory_blocks(node, active_guard=not device_queue)
                    if exposed is None:
                        opaque += 1
                        admissions += opaque_admissions(node)
                        continue
                    o, i, a = scan(exposed, expanding)
                elif isinstance(node, Loop):
                    if not node.count:
                        continue
                    if not expanding:
                        size = expanded_work(node, budget) if budget else 1
                        if size > budget:
                            opaque += 1
                            admissions += opaque_admissions(node)
                            if (not device_queue and node.count > 1 and node.carried
                                    and all(isinstance(item, Work) for item in node.body)
                                    and any(item.reads and item.services.get('MEMORY_HBM')
                                            for item in node.body)):
                                recurrent_hbm_scopes += 1
                            continue
                        budget -= size
                    o, i, a = scan(node.body, True)
                    o, i, a = o * node.count, (i + 1) * node.count, a * node.count
                else:
                    entry = self.admissions.get(id(node))
                    if entry is None:
                        amount = (work_admissions(node, self.placement) if isinstance(node, Work) else
                                  node.admissions(self.placement, work_admissions))
                        self.admissions[id(node)] = (node, amount)
                    else:
                        amount = entry[1]
                    admissions += amount
                    continue
                opaque += o
                iterations += i
                admissions += a
            return opaque, iterations, admissions

        opaque, iterations, admissions = scan(nodes)
        shape = ReplayShape(opaque, iterations, 2 + admissions, recurrent_hbm_scopes)
        self.shapes[key] = (nodes, shape)
        return shape

    def proposal(self, domains, *, refinement=False, device_queue=False, compact=True):
        return ReplayGraph(self, domains, refinement, device_queue, compact)


def materialize_packets(nodes):
    """Turn bounded wave recipes into Work only for an admitted graph."""
    result = []
    changed = False
    for node in nodes:
        bound = node
        if isinstance(node, Loop):
            body = materialize_packets(node.body)
            if body is not node.body:
                bound = replace(node, body=body)
        elif isinstance(node, Flow):
            blocks = tuple((name, materialize_packets(body), parents) for name, body, parents in node.blocks)
            if any(before[1] is not after[1] for before, after in zip(node.blocks, blocks)):
                bound = replace(node, blocks=blocks)
        elif not isinstance(node, Work):
            result.extend(node.nodes)
            changed = True
            continue
        changed |= bound is not node
        result.append(bound)
    return result if changed else nodes


class ReplayGraph:
    def __init__(self, prep, domains, refinement, device_queue, compact):
        self.prep, self.domains = prep, domains
        self.refinement, self.device_queue, self.compact = refinement, device_queue, compact
        self._shapes = None
        self._timelines = {}
        self._compiled = {}

    @property
    def shapes(self):
        if self._shapes is None:
            self._shapes = tuple(self.prep.describe(nodes, self.refinement, self.device_queue)
                                 for nodes, _ in self.domains)
        return self._shapes

    def timelines(self, counts=None):
        result = []
        for index, (nodes, _) in enumerate(self.domains):
            if counts is not None and not counts[index]:
                result.append(None)
                continue
            if index not in self._timelines:
                self._timelines[index] = Timeline(
                    self.prep.bind(nodes), expose_loops=self.prep.expose_loops,
                    placement=self.prep.placement, device_queue=self.device_queue,
                    refinement=self.refinement, alias_facts=self.prep.alias_facts,
                    loop_facts=self.prep.loop_facts, hbm_scale=self.prep.hbm_scale)
            result.append(self._timelines[index])
        return result

    def compile(self, counts=None):
        timelines = self.timelines(counts)
        for index, timeline in enumerate(timelines):
            if timeline is not None and index not in self._compiled:
                self._compiled[index] = timeline.graph(compact=self.compact, defer_zero=self.compact)
        return timelines, [self._compiled[i] if t is not None else None for i, t in enumerate(timelines)]

    def units(self):
        return tuple(shape.dispatch_units for shape in self.shapes)


def packet_graphs(reference, proposals, fits):
    """Choose detail before compiling a single candidate event graph."""
    rejected = {}
    for level, domains in proposals:
        if callable(domains):
            domains = domains()
        if domains is None:
            continue
        proposal = reference.prep.proposal(domains, refinement=True, device_queue=reference.device_queue)
        if any(shape.opaque for shape in proposal.shapes):
            rejected[level] = 'packet scope has no explicit event order'
        elif not fits(proposal.units()):
            rejected[level] = 'detail exceeded fixed dispatch replay budget'
        else:
            return proposal, level, rejected
    return reference, 'whole', rejected


def prepare_cu_replay(domains, blocks, resident, *, expose_loops=False, placement=None,
                      coarse_domains=None, without_wave_values=None, preparation=None):
    """Describe the old CU replay, without running a calendar or building a fine graph."""
    if not blocks:
        return lambda ceiling=None: 0., {'mode': 'port_events', 'opaque_control_scopes': 0}
    if blocks == 1 and placement is None:
        def tail(nodes):
            nodes = materialize_packets(nodes)
            finish = Schedule().run(nodes).finish
            return max(max(finish.values(), default=0.), max(work_totals(nodes).values(), default=0.))
        return lambda ceiling=None: max(tail(nodes) for nodes, _ in domains), {'mode': 'single_cta'}
    prep = preparation or ReplayPreparation(placement, expose_loops)
    resident = max(1, min(resident, blocks))
    reference = domains if coarse_domains is None else coarse_domains
    selected = prep.proposal(reference, compact=placement is not None)
    cohort = min(blocks, max(resident, _EVENT_BUDGET // max(selected.units()))) if blocks > 1 else 1
    proof = {}
    if coarse_domains is not None:
        selected, level, rejected = packet_graphs(
            selected, (('packets_and_waves', domains), ('packets', without_wave_values)),
            lambda counts: cohort * max(counts) <= 2 * _EVENT_BUDGET)
        proof['replay_graph_detail'] = level
        if rejected:
            proof['local_packet_fallback'] = rejected
    proof.update(opaque_control_scopes=sum(t.opaque for t in selected.shapes),
                 expanded_iterations=sum(t.expanded_iterations for t in selected.shapes))
    if blocks == 1:
        # The sole CTA could be any launch class, including a rare one.
        def run(ceiling=None):
            if ceiling is not None and not proof['opaque_control_scopes'] and all(
                    cu_resident_is_bounded((timeline,), (0,), placement, ceiling)
                    for timeline in selected.timelines()):
                return None
            scores = []
            for graph in selected.compile()[1]:
                cost = independent_single_cta(graph)
                scores.append(cost if cost is not None else replay_cohort([graph], [1.], 1, 1, placement=placement)[0])
            return max(scores)
        return run, dict(proof, mode='single_cta')
    weights = [weight for _, weight in domains]
    count, remainder = divmod(blocks, cohort)
    proof['mode'] = 'port_events'
    initial_classes = apportion_classes(weights, cohort)
    last_classes = apportion_classes(weights, remainder) if remainder else [0] * len(initial_classes)
    classes = [count * n + tail for n, tail in zip(initial_classes, last_classes)]
    if cohort < blocks:
        proof.update(mode='drained_port_event_cohorts', replayed_ctas_per_cohort=cohort)
    proof['representative_cu_ctas_by_launch_class'] = classes

    def run(ceiling=None):
        proof.pop('refill_upper_bound_used', None)
        envelope = None
        if ceiling is not None and not proof['opaque_control_scopes']:
            timelines = selected.timelines(classes)
            if blocks == resident:
                slots = tuple(launch_classes(weights, blocks))
                if cu_resident_is_bounded(timelines, slots, placement, ceiling):
                    return None
            else:
                batches = ((initial_classes, count),) + (((last_classes, 1),) if remainder else ())
                envelope = refill_envelope(timelines, classes, ceiling)
                if envelope is not None and cu_refill_is_bounded(timelines, batches, resident, ceiling,
                                                                   envelope=envelope):
                    proof['refill_upper_bound_used'] = 'busy ports and per-resident idle path upper bound'
                    return None
        _, graphs = selected.compile(classes)
        if ceiling is not None and ceiling >= 0.:
            # Limit the certificate, not the schedule. Once one class
            # exhausts the remaining integer horizon, a succession of
            # dense lag rows cannot make this upper-bound proof succeed.
            remaining = math.floor(min(ceiling, (1 << 52) - 1))
            for graph, n in zip(graphs, classes):
                if not n:
                    continue
                bound = serial_graph_bound(graph, limit=remaining // n)
                if bound is None:
                    break
                remaining -= n * bound
            else:
                return None
        def dispatch():
            certificate = (envelope, ceiling) if envelope is not None and cohort == blocks else None
            score = replay_cohort(graphs, weights, cohort, resident, placement=placement, certificate=certificate)[0]
            if score is None:
                proof['refill_upper_bound_used'] = 'remaining port and idle path bound after CTA retirement'
                return None
            if cohort < blocks:
                last = replay_cohort(graphs, weights, remainder, resident, placement=placement)[0] if remainder else 0.
                score = count * score + last
            return score
        # Cache only when a substantial number of CTA copies amortizes the
        # structural key. This changes no graph budget or numerical price.
        if cohort >= 4:
            return replay_result('cu', (graphs, weights, blocks, resident, cohort, placement), dispatch)
        return dispatch()
    return run, proof


def replay(domains, blocks, resident, *, expose_loops=False, placement=None, coarse_domains=None,
           without_wave_values=None):
    """Earliest-ready deterministic replay, not an instruction-issue oracle."""
    run, proof = prepare_cu_replay(domains, blocks, resident, expose_loops=expose_loops,
                                   placement=placement, coarse_domains=coarse_domains,
                                   without_wave_values=without_wave_values)
    return run(), proof


def serial_graph_bound(graph, *, limit=None):
    """Integer upper budget for all readiness and port steps of one CTA.

    A clock comes from admission, a predecessor plus a lag, or a previous
    reservation plus service. Its critical chain cannot use the same event
    twice. Include both the largest incoming lag and longest service at every
    vertex, even when they could overlap. Return no certificate for a negative
    or unbounded weight, or a budget larger than the requested horizon.
    """
    uses, _, services = graph
    service_bound = 0
    for ports in services:
        longest = 0.
        for _, amount in ports:
            if not math.isfinite(amount) or amount < 0:
                return None
            if amount > longest:
                longest = amount
        service_bound += math.ceil(longest)
        if limit is not None and service_bound > limit:
            return None
    if isinstance(uses, ClockInputs):
        delay_bound = uses.serial_lag_bound(limit=None if limit is None else limit - service_bound)
        if delay_bound is None:
            return None
    else:
        lags = [0] * len(uses)
        for parent, edges in enumerate(uses):
            for child, delta in edges:
                if child <= parent or not math.isfinite(delta) or delta < 0:
                    return None
                lags[child] = max(lags[child], math.ceil(delta))
        delay_bound = sum(lags)
    bound = service_bound + delay_bound
    return bound if limit is None or bound <= limit else None


def independent_single_cta(graph):
    """Exact direct propagation when earliest clocks cannot contend for a port."""
    uses, pending, services = graph
    if isinstance(uses, ClockInputs):
        # The regular calendar can evaluate this wide graph without
        # unfolding all its predecessor blocks for a separate proof.
        return None
    arrivals = [0.] * len(uses)
    ends = {}
    for index, (edges, ports) in enumerate(zip(uses, services)):
        if index and not pending[index]:
            return None
        ready = arrivals[index]
        for port, amount in ports:
            if not math.isfinite(amount) or amount < 0 or ready < ends.get(port, 0.):
                return None
            ends[port] = ready + amount
        for child, delta in edges:
            if child <= index or not math.isfinite(delta) or delta < 0:
                return None
            arrivals[child] = max(arrivals[child], ready + delta)
    return max(arrivals[-1], max(ends.values(), default=0.))


def replay_cohort(graphs, weights, blocks, resident, *, placement=None, certificate=None):
    classes = iter(launch_classes(weights, blocks))
    calendar, active = [], {}
    launched = end = 0
    used_classes = [0] * len(graphs)
    counts = apportion_classes(weights, blocks)
    variants = []
    for graph, count in zip(graphs, counts):
        if not count:
            variants.append(())
        else:
            variants.append(placement.rotations(graph) if placement else (graph,))
    variants, port_count = bind_port_indices(variants)
    ports = [0.] * port_count
    unfinished = list(counts) if certificate is not None else None
    launched_class = {} if certificate is not None else None
    reservations = unissued = None
    if certificate is not None:
        envelope, _ = certificate
        reservations = envelope.consume_table(graphs, counts)
        if reservations is not None:
            unissued = envelope.port_work(counts)
    instructions = [ClockProgram.compile(graph, share_clocks=n >= 4, cut_events=(), pull=n <= 2)
                    if n > 1 or (n and isinstance(graph[0], ClockInputs)) else None
                    for graph, n in zip(graphs, counts)]

    def launch(time, slot):
        nonlocal launched
        kind = next(classes, None)
        if kind is None:
            return
        graph = variants[kind][placement.slot_offset(slot) if placement else 0]
        active[launched] = clock_state(graph, instructions[kind], time, slot)
        if launched_class is not None:
            launched_class[launched] = kind
        heapq.heappush(calendar, (time, launched, 0))
        used_classes[kind] += 1
        launched += 1

    for slot in range(min(blocks, resident)):
        launch(0., slot)
    while calendar:
        ready, cta, index = heapq.heappop(calendar)
        state = active[cta]
        services = state.graph[2]
        admission = services[index]
        if admission:
            start = ready
            for port, _ in admission:
                available = ports[port]
                if available > start:
                    start = available
            if calendar and start > calendar[0][0]:
                heapq.heappush(calendar, (start, cta, index))
                continue
            for port, amount in admission:
                ports[port] = start + amount
            if unissued is not None:
                unissued -= reservations[launched_class[cta]][index]
            ready = start
        if index == len(services) - 1:
            del active[cta]
            end = max(end, ready)
            if certificate is not None:
                unfinished[launched_class.pop(cta)] -= 1
                envelope, ceiling = certificate
                if ((active or launched < blocks) and
                        envelope.bounds_at_retirement(unfinished, resident, end, max(ports, default=0.), ceiling,
                                                      unissued=unissued)):
                    return None, used_classes
            launch(ready, state.slot)
            continue
        for arrival, child in ready_successors(state, index, ready):
            heapq.heappush(calendar, (arrival, cta, child))
    if active or launched != blocks:
        raise ValueError('Local replay did not retire every scheduled CTA')
    return max(end, max(ports, default=0.)), used_classes


def device_cohorts(counts, event_counts, budget, initial_slots, *, per_group_slots=()):
    """Pack full resident windows without charging repeated shapes twice.

    Each cohort drains before the next. The integer class populations and
    total physical port work survive compression; only one calendar per
    distinct cohort shape is evaluated. In particular a regular launch can
    fill a resident window even when a worst-case count of remainder shapes
    would predict that none fits.
    """
    population = sum(counts)
    if not population or not budget:
        return ()
    load = sum(n * events for n, events in zip(counts, event_counts))
    minimum = max(2, (load + budget - 1) // budget)
    maximum = population // max(1, initial_slots)
    if minimum > maximum:
        return ()

    variants = 1 + sum(n > 0 for n in counts)
    share = max(1, budget // variants)
    conservative = min(maximum, max(minimum, (load + share - 1) // share))
    # Most launch class vectors have only a few candidate window counts
    # between these bounds. Bound the probe count on pathological grids;
    # never size or materialize a replay graph during this search.
    probe_end = min(conservative, minimum + 31)
    probes = list(range(minimum, probe_end + 1))
    if conservative > probe_end:
        probes.append(conservative)
    for groups in probes:
        shares = [divmod(n, groups) for n in counts]
        edges = sorted({0, groups, *(r for _, r in shares)})
        batches = [(tuple(q + int(start < r) for q, r in shares), end - start)
                   for start, end in zip(edges, edges[1:])]
        if (all(sum(sizes) >= initial_slots and all(n >= m for n, m in zip(sizes, per_group_slots))
                for sizes, _ in batches) and
                sum(sum(n * e for n, e in zip(sizes, event_counts)) for sizes, _ in batches) <= budget):
            return tuple(batches)
    return ()


def cu_replicas(counts, compute_units, events, budget):
    """Group equivalent CU replicas only with exact integer class counts.

    A virtual CTA represents the same launch class and slot on distinct CUs.
    Their local instructions share a clock; their physical backing requests
    still serialize on the device port. The joined CTA waits for the last
    request in each group. This is a bounded lockstep dispatch scenario,
    not a claim that independent CUs always execute in step.
    """
    return equal_cu_copies(counts, compute_units, (events + budget - 1) // budget)


def equal_cu_copies(counts, compute_units, needed):
    if needed <= 1:
        return 1
    common = math.gcd(compute_units, *counts)
    return next((n for n in range(needed, common + 1) if common % n == 0), common)


def launch_window_replicas(counts, compute_units, max_ctas_per_cu):
    """Choose one exact-population compression for a regular refill launch.

    Physical residency per CU remains unchanged and all backing requests
    keep their physical multiplicity. Avoid draining a full-device cohort
    repeatedly just to satisfy the event budget: combine the largest equal
    sets of CUs first. Leave at least two independently scheduled clients
    when the physical launch uses multiple CUs, so shared-port contention
    does not degenerate into single-client serialization.

    This is a lockstep model, not a hardware claim about CU topology. The
    grouping depends on the architectural first window and integer class
    populations, never the candidate's estimated resource use or DAG size.
    """
    if sum(counts) <= compute_units * max_ctas_per_cu:
        return 1
    common = math.gcd(compute_units, *counts)
    if common < compute_units or common == 1:
        return common
    for divisor in range(2, math.isqrt(common) + 1):
        if common % divisor == 0:
            return common // divisor
    return 1


@dataclass(frozen=True, slots=True)
class RefillPopulation:
    widths: tuple[int, ...]
    per_cu_ctas: tuple[int, ...]

    @property
    def physical_cus(self):
        return sum(self.widths)

    @property
    def physical_ctas(self):
        return sum(width * quota for width, quota in zip(self.widths, self.per_cu_ctas))

    def with_counts(self, counts):
        return RefillPopulation(self.widths, counts)


def balanced_refill_population(counts, compute_units, contexts, replicas, *, budget_pressure=False):
    """Two lockstep groups for the integer balanced regular launch case.

    The quotient CUs execute q identical CTAs each; the remainder CUs
    execute q+1. This is a deterministic balanced refill *scenario*,
    not an assertion about a hardware dispatch quota. Do not use it for
    different launch classes or when it would merge a lone CU with a
    replica read proof. First-window launches retain their distinct CUs
    unless even the coarse device graph exceeds its replay budget.
    """
    if not contexts or len(counts) != 1 or (not budget_pressure and counts[0] <= compute_units * contexts):
        return None
    q, r = divmod(counts[0], compute_units)
    if min(r, compute_units - r) < 2 or 2 * q + 1 >= counts[0] // replicas:
        return None
    return RefillPopulation((compute_units - r, r), (q, q + 1))


def dispatch_units(graph):
    # Only port admissions, plus admission and retirement of the CTA, go
    # into the scheduling queues. Pure max-plus joins do not choose CU
    # replicas or drained cohorts and are bounded during graph construction.
    return 2 + sum(bool(ports) for ports in graph[2])


def clock_event_count(graph):
    uses = graph[0]
    return uses.deferred.event_count if isinstance(uses, ClockInputs) and uses.deferred else len(graph[1])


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
        uses = graph[0]
        timed = []
        for index, ports in enumerate(graph[2]):
            if len(ports) != 1 or not isinstance(ports[0][0], str) or not ports[0][0].startswith('MEMORY_'):
                continue
            wire = timeline.wire_events.get(id(ports))
            if wire is None:
                return None, 0
            if (wire.read_key is not None or wire.cold_delivery_ticks is not None) and wire.l2_reply_ticks is not None:
                if isinstance(uses, ClockInputs):
                    timed.append(index)
                elif any(lag < wire.tail for _, lag in uses[index]):
                    # Moving a dependency earlier (warm or cold) is
                    # only safe if every use is a response edge or later.
                    wire = replace(wire, l2_reply_ticks=None, cold_delivery_ticks=None)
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
        if timed:
            minima = uses.lag_minima(timed)
            for index, lag in minima.items():
                wire = events[index]
                if lag < wire.tail:
                    events[index] = replace(wire, l2_reply_ticks=None, cold_delivery_ticks=None)
        wire_graphs.append(events)
    covers = private_read_covers(projected)
    if covers:
        for events in wire_graphs:
            for index, wire in events.items():
                if wire.private_group_key in covers:
                    events[index] = replace(wire, private_group_covers=covers[wire.private_group_key])
    return wire_graphs, len(identities)


def has_shared_buffer_feed(nodes):
    """Check paced fills which can cross CU groups, without materializing packets."""
    pending, checked = [nodes], set()
    while pending:
        for work in walk(pending.pop()):
            ident = id(work)
            if ident in checked:
                continue
            checked.add(ident)
            wire = work.wire
            if (wire is not None and wire.l2_feed_ticks and wire.read_key is not None
                    and not wire.read_scope & ReadScope.CTA):
                return True
            if work.device_expansion is not None:
                pending.append(work.device_expansion.nodes)
            if work.wave_memory_release is not None:
                pending.append(work.wave_memory_release.parts)
    return False


def replay_streaming_device(domains, blocks, compute_units, resident, *,
                            reuse_capacity=0, read_capacity=0, l2_rate=0.,
                            allow_cohorts=False, expose_loops=False, placement=None,
                            coarse_domains=None, without_wave_values=None, preparation=None, compact_packets=None,
                            totals=None, fair_hbm_ingress=False, allow_cu_share=False, event_budget=None):
    """Replay CTA work with CU-local resources and shared HBM/L2.

    Choose the dispatch population from the bound launch (when its physical
    CTA limit is known), and choose graph/cohort detail separately. Extra
    packet vertices do not change the population or cohort boundaries.
    """
    reference = domains if coarse_domains is None else coarse_domains
    totals = totals if totals is not None else [work_totals(nodes) for nodes, _ in reference]
    if not blocks or not any(key.startswith('MEMORY_') for work in totals for key in work):
        return None, {'reason': 'no streaming device work'}
    prep = preparation or ReplayPreparation(placement, expose_loops)
    selected = prep.proposal(reference, device_queue=True)
    if any(t.opaque for t in selected.shapes):
        return None, {'reason': 'opaque control scope has no streaming event order', 'reason_code': 'opaque_control'}
    admissions = selected.units()
    def visits(sizes, units):
        return sum(n * amount for n, amount in zip(sizes, units))
    launch_counts = apportion_classes([weight for _, weight in reference], blocks)
    load = visits(launch_counts, admissions)
    if event_budget is None:
        event_budget = _DEVICE_EVENT_BUDGET
    compute_units = min(compute_units, blocks)
    contexts = placement.max_ctas_per_cu if placement is not None else 0
    replicas = (launch_window_replicas(launch_counts, compute_units, contexts) if contexts else
                cu_replicas(launch_counts, compute_units, load, event_budget))
    budget_pressure = allow_cohorts and load // replicas > event_budget
    population = (balanced_refill_population(launch_counts, compute_units, contexts, replicas,
                                             budget_pressure=budget_pressure)
                  if fair_hbm_ingress else None)
    paced = bool(population and read_capacity and l2_rate and
                 any(has_shared_buffer_feed(nodes) for nodes, _ in reference))
    if paced:
        # A cross-group fill on the paced L2 path is both a shared
        # readiness witness and serialized admission work. A macro
        # request cannot pace its CU portions and expose intermediate
        # arrivals to the other group. Keep equal-width cohorts here;
        # CTA-private feed cannot unblock a different group's read key.
        population = None
    physical_cus = compute_units
    if population is None:
        compute_units //= replicas
        counts = [n // replicas for n in launch_counts]
        batch_counts, batch_admissions, min_slots = counts, admissions, ()
        widths = (replicas,)
    else:
        compute_units = len(population.widths)
        batch_counts = population.per_cu_ctas
        counts = [sum(batch_counts)]
        batch_admissions = admissions * compute_units
        min_slots = tuple(min(n, resident) for n in batch_counts)
        widths = population.widths
    required = visits(batch_counts, batch_admissions)
    if required > event_budget:
        batches = (device_cohorts(batch_counts, batch_admissions, event_budget, compute_units * resident,
                                  per_group_slots=min_slots) if allow_cohorts else ())
        if not batches:
            return None, {'estimated_dispatch_events': load, 'required_device_events': required,
                          'event_budget_limited': True, 'reason_code': 'event_budget',
                          'reason': 'device event budget exceeded by whole-operation graph'}
    else:
        batches = ((tuple(batch_counts), 1),)

    def graph_counts(batch):
        return (sum(batch),) if population is not None else batch

    coarse_visits = sum(visits(sizes, batch_admissions) for sizes, _ in batches)
    static_cost = {'reference_dispatch_events': load, 'reference_replay_events': coarse_visits,
                   'event_budget_limited': len(batches) > 1 or batches[0][1] > 1}
    if paced:
        static_cost['balanced_refill_unavailable'] = 'cross-group paced L2 fill requires uniform CU replicas'
    if contexts:
        static_cost['replica_contract'] = 'exact class counts / bounded lockstep refill population'
    if population is not None:
        static_cost['balanced_cu_refill_groups'] = tuple(zip(population.widths, population.per_cu_ctas))
    elif replicas > 1:
        static_cost['identical_cu_replicas'] = replicas
    if (allow_cu_share and budget_pressure and population is not None
            and not reuse_capacity and not any(
                getattr(w, 'wire', None) is not None and w.wire.read_key is not None
                for nodes, _ in domains for w in walk(nodes))):
        # The cold graph can use an independent CU's physical quota. It
        # has no keyed route to warm or retime in a lockstep device replay.
        return None, dict(static_cost, reason_code='per_cu_share', event_budget_limited=True,
                          reason='budgeted cold launch uses a per-CU share of device service')
    if max(widths) > 1:
        if reuse_capacity:
            # Store completion belongs to a particular CTA and cannot be
            # inferred from a group request's last-replica clock.
            reuse_capacity = 0
            static_cost['cache_replay_store_note'] = 'no per-CTA store stamp in a replica group'
    if coarse_domains is not None:
        # The extra budget is for readiness detail only. Every graph uses
        # the same CU replicas, batches and canonical launch class counts.
        proposals = (('packets_and_waves', domains), ('packets', without_wave_values))
        if budget_pressure and compact_packets is not None:
            # The full device graph already exceeded its budget. Preserve
            # separately timed memory arrivals but use whole circuit tails
            # for internal scalar ALU nodes. Local replay keeps full detail.
            condensed, detail = compact_packets()
            proposals = (('memory_packets', condensed),)
        selected, level, rejected = packet_graphs(
            selected, proposals,
            lambda fine: sum(visits(graph_counts(sizes), fine) for sizes, _ in batches) <= event_budget + coarse_visits)
        static_cost['replay_graph_detail'] = level
        if level == 'memory_packets':
            static_cost['budgeted_packet_detail'] = detail
        if rejected:
            static_cost['device_packet_fallback'] = rejected
    timelines, graphs = selected.compile()
    static_cost.update(estimated_dispatch_events=sum(n * clock_event_count(g) for n, g in zip(launch_counts, graphs)),
                       physical_dispatch_events=dispatch_event_count(graphs, launch_counts),
                       uncompressed_events=sum(n * len(t.events) for n, t in zip(launch_counts, timelines)),
                       replayed_dispatch_events=sum(dispatch_event_count(graphs, graph_counts(sizes)) for sizes, _ in batches),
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
            if not any(w.read_key is not None and (min(widths) == 1 or not w.read_scope & ReadScope.CTA
                                                     or w.private_group_key is not None)
                       for g in wire_graphs for w in g.values()):
                read_capacity = 0
    variants = [placement.rotations(graph) for graph in graphs] if placement else [(g,) for g in graphs]
    lead = max(widths)
    facts = device_facts(variants, wire_graphs, reuse_capacity, read_capacity, l2_rate, lead)
    by_width = {r: (facts[3] if r == lead else device_facts(variants, wire_graphs, reuse_capacity,
                                                           read_capacity, l2_rate, r)[3])
                for r in set(widths)}
    if (allow_cu_share and population is not None and not reuse_capacity
            and max(population.per_cu_ctas) > resident and batches == ((tuple(batch_counts), 1),)
            and not any(can_reuse_or_retime(table) for table in by_width.values())):
        return None, dict(static_cost, reason_code='per_cu_share',
                          reason='no shared reuse or raw response change in the replicated refill graph')
    compiled = {}

    def dispatch(sizes):
        def compute():
            quotas = population.with_counts(sizes) if population is not None else None
            slots = (max(sizes) if max(sizes) <= resident else None) if quotas else no_refill_slots(sum(sizes), compute_units, resident)
            if slots not in compiled:
                compiled[slots] = device_programs(variants, slots, placement, counts, requests=facts[3],
                                                   alternate_requests=tuple(rows for r, rows in by_width.items() if r != lead))
            return _replay_device_graphs(variants, graph_counts(sizes), compute_units, resident, reuse_capacity, wire_graphs,
                                         placement=placement, read_capacity=read_capacity, l2_rate=l2_rate,
                                         replicas=replicas, facts=facts, programs=compiled[slots],
                                         fair_hbm_ingress=fair_hbm_ingress, population=quotas, request_tables=by_width)
        if sum(sizes) >= 4:
            return replay_result('device', (graphs, wire_graphs, sizes, compute_units, resident, placement,
                                             reuse_capacity, read_capacity, l2_rate, replicas, fair_hbm_ingress, population), compute)
        return compute()

    if len(batches) == 1 and batches[0][1] == 1:
        finish, details = dispatch(batches[0][0])
        if max(widths) > 1:
            details['mode'] = 'replicated_device_ports'
        return finish, dict(static_cost, **details)
    finish = 0.
    totals = Counter()
    ports = Counter()
    minimum, maximum = None, 0
    for sizes, repeats in batches:
        time, proof = dispatch(sizes)
        finish += time * repeats
        for key in ('scheduled_ctas', 'scheduled_events', 'forwarded_load_bytes', 'reload_considered',
                     'reload_within_window', 'mixed_request_hbm_order_ticks', 'stationary_read_l2_bytes', 'private_read_l2_bytes',
                     'overlapped_cold_read_responses',
                     'l2_response_retimed_reads', 'replica_read_fill_events', 'replica_read_footprint_bytes_saved',
                     'replica_private_read_l2_bytes', 'replica_private_cover_l2_bytes',
                     'distinct_residency_l2_bytes', 'projected_private_read_l2_bytes',
                     'buffer_l2_feed_ticks', 'buffer_l2_feed_groups'):
            totals[key] += proof.get(key, 0) * repeats
        ports.update({name: ticks * repeats for name, ticks in proof.get('device_port_work', {}).items()})
        lo = proof.get('reload_min_intervening_bytes')
        if lo is not None:
            minimum = lo if minimum is None else min(minimum, lo)
        maximum = max(maximum, proof.get('reload_max_intervening_bytes', 0))
    details = dict(static_cost, mode='drained_streaming_device_cohorts', active_cus=physical_cus,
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


@dataclass(frozen=True, slots=True)
class DeviceRequest:
    port: str
    wire: object
    request_bytes: int
    read_token: object
    private: bool
    projected: bool
    shared_fill: bool
    footprint: int
    other_footprint: int
    cold: tuple
    cold_per_cu_ticks: float
    hot: tuple | None
    hot_feed: float = 0.
    join_pending: bool = False
    cold_return_after_transport: float | None = None

    @property
    def can_retime_earlier(self):
        return self.cold_return_after_transport is not None or any(
            not math.isfinite(rate[1]) or rate[1] < 0 for rate in (self.cold, self.hot) if rate is not None)


def can_reuse_or_retime(requests):
    """An unrepeated CTA-private read cannot warm itself on a later CTA."""
    for row in requests:
        seen = set()
        for request in row:
            if request is None:
                continue
            if request.cold_return_after_transport is not None:
                return True
            token = request.read_token
            if token is not None:
                if not request.private or request.wire.private_group_covers or token in seen:
                    return True
                seen.add(token)
    return False


def prebind_request(port, single, wire, replicas, reuse_capacity, allow_read, l2_rate, common):
    from .source_cache_replay import common_line_key
    count = wire.bytes * replicas if wire is not None else 0
    token = wire.read_key if allow_read and port == 'MEMORY_HBM' else None
    private = bool(token is not None and wire.read_scope & ReadScope.CTA)
    projected = (private and (replicas == 1 or not reuse_capacity)
                 and wire.private_group_key is not None and wire.immutable_l2_bytes > 0)
    if private:
        token = wire.private_group_key if projected else token if replicas == 1 else None
    shared_fill = (replicas > 1 and token is not None and not private and not reuse_capacity
                   and 0 < wire.immutable_l2_bytes < count)
    footprint = wire.immutable_l2_bytes if shared_fill else count
    if projected:
        footprint = max(footprint, replicas * wire.immutable_l2_bytes)
    other = replicas * wire.l2_line_bound if common and common_line_key(wire) not in common else 0
    cold_per_cu_ticks = single
    amount = single * replicas
    cold = amount, amount - single, False
    delivery = None
    if (port == 'MEMORY_HBM' and wire is not None
            and wire.report_kind in ORDERED_RAW_REPORTS and wire.l2_reply_ticks is not None
            and wire.cold_delivery_ticks is not None and single + wire.cold_delivery_ticks <= wire.tail):
        delivery = wire.cold_delivery_ticks
    hot = None
    if token is not None:
        single = l2_rate * wire.bytes
        amount = single * replicas
        tail = wire.tail if wire.l2_reply_ticks is None else wire.l2_reply_ticks
        response = max(single, tail)
        # Match the original arithmetic grouping exactly.
        hot = amount, (amount - single) + (response - wire.tail), response < wire.tail
    from .source_vmem_response import PLAIN_BUFFER
    # Only a default raw-buffer report with a complete line identity may
    # wait for an admitted fill. A private identity must additionally
    # describe the same affine footprint in every CTA, not just in the
    # numeric representative. Its pending-fill key includes the CTA ID.
    join_pending = bool(token is not None and (not private or projected) and wire.immutable_l2_bytes > 0
                        and wire.report_kind == PLAIN_BUFFER)
    return DeviceRequest(port, wire, count, token, private, projected, shared_fill, footprint, other,
                         cold, cold_per_cu_ticks, hot,
                         wire.l2_feed_ticks * replicas if hot is not None else 0., join_pending, delivery)


def device_facts(variants, wire_graphs, reuse_capacity, read_capacity, l2_rate, replicas):
    from .source_cache_replay import common_line_budget
    largest_device_request = max((amount for family in variants for ports in family[0][2]
                                  for port, amount in ports if isinstance(port, str) and port.startswith('MEMORY_')),
                                 default=0.) if replicas > 1 and read_capacity else 0.
    tail = (max((w.tail for g in wire_graphs for w in g.values()), default=0.)
            + (replicas - 1) * largest_device_request if reuse_capacity or read_capacity else None)
    common, other_capacity = (common_line_budget(wire_graphs, read_capacity)
                              if read_capacity and l2_rate and replicas > 1 else (frozenset(), read_capacity))
    requests = []
    for index, family in enumerate(variants):
        wires = wire_graphs[index] if tail is not None else {}
        requests.append(tuple(prebind_request(ports[0][0], ports[0][1], wires.get(i), replicas, reuse_capacity,
                                               bool(read_capacity and l2_rate), l2_rate, common)
                              if len(ports) == 1 and device_port(ports[0][0]) else None
                              for i, ports in enumerate(family[0][2])))
    return tail, common, other_capacity, requests


def no_refill_slots(blocks, units, resident):
    if units and 0 < blocks <= units * resident:
        return (blocks + units - 1) // units
    return None


def device_programs(variants, slots, placement, counts, *, requests=None, alternate_requests=()):
    graphs = [family[0] for family in variants]
    if slots is not None:
        private = exclusive_ports(graphs, slots, placement)
        for i, graph in enumerate(graphs):
            graphs[i] = ordered_port_projection(graph, private)
        variants = [family if graph is family[0] else placement.rotations(graph) if placement else (graph,)
                    for family, graph in zip(variants, graphs)]
    cuts = ((None,) * len(graphs) if requests is None else
            (frozenset(i for row in rows for i, request in enumerate(row) if request and request.can_retime_earlier)
             for rows in zip(requests, *alternate_requests)))
    return variants, [ClockProgram.compile(graph, share_clocks=count >= 4, cut_events=retimed, reuse_shifted_values=count >= 16)
                      if count else None for graph, count, retimed in zip(graphs, counts, cuts)]


def _replay_device_graphs(variants, counts, compute_units, resident, reuse_capacity, wire_graphs, *,
                          placement=None, read_capacity=0, l2_rate=0., replicas=1, facts=None, programs=None,
                          fair_hbm_ingress=False, population=None, request_tables=None):
    from collections import defaultdict, deque
    from .source_cache_replay import ReadResidency, ReuseClock
    blocks = sum(counts)
    tail, common, other_capacity, requests = facts or device_facts(variants, wire_graphs, reuse_capacity, read_capacity, l2_rate, replicas)
    variants, instructions = programs or device_programs(variants, no_refill_slots(blocks, compute_units, resident),
                                                         placement, counts, requests=requests)
    variants, port_count = bind_port_indices(variants)
    physical_cus = min(compute_units, blocks) * replicas if population is None else population.physical_cus
    per_cu_widths = (replicas,) * min(compute_units, blocks) if population is None else population.widths
    quota = list(population.per_cu_ctas) if population is not None else None
    tables = request_tables if population is not None else {replicas: requests}
    transport_quantum = math.gcd(*per_cu_widths)
    ledger = ReuseClock(tail) if tail is not None else None
    readonly = ReadResidency(read_capacity) if read_capacity and l2_rate else None
    other_ledger = ReuseClock(ledger.tail) if common else None
    other_residency = ReadResidency(other_capacity) if common else None
    stationary_bytes = private_bytes = replica_private_bytes = private_cover_bytes = 0
    distinct_residency_bytes = projected_private_bytes = 0
    retimed_reads = 0
    overlapped_cold_reads = 0
    buffer_feed_free = buffer_feed_work = 0.
    buffer_feed_groups = 0
    replica_fill_events = replica_footprint_saved = 0
    pending_fill_waits = 0
    port_work = defaultdict(float)
    serialized_hbm_order = 0.
    forwarded=attempts=qualified=0
    reuse_min=math.inf
    reuse_max=0
    compute_units = min(compute_units, blocks)
    classes = iter(launch_classes(counts, blocks))
    per_cu = [[0.] * port_count for _ in range(compute_units)]
    calendar = []
    active = {}
    stores = {}
    private_reads = defaultdict(set)
    device = {}
    waiting = defaultdict(deque)
    hbm_key = (-1, 'MEMORY_HBM')
    fair_hbm = None
    hbm = None
    # Cache identity does not choose the HBM arbitration algorithm. Keep
    # store/reload forwarding on its existing FIFO admission clock; in the
    # concurrent scenario immutable fills publish on transfer completion.
    if fair_hbm_ingress and compute_units > 1 and not reuse_capacity:
        from .memory_arbiter import ConcurrentIngress
        hbm = ConcurrentIngress(tuple(width // transport_quantum for width in per_cu_widths)
                                if population is not None else None)
    # Independent CU clients, or *equal-sized* replica groups of clients,
    # compete for the aggregate transport. A group's joined return is
    # still the last replica's result. The ingress order cannot depend on
    # whether a read also has enough address evidence for hot L2 replay.
    # Preserve FIFO when the store-prime protocol relies on that ordering.
    if (hbm is None and compute_units > 1 and not reuse_capacity and
            (fair_hbm_ingress or replicas == 1 and
             any(r is not None and r.join_pending for row in requests for r in row))):
        from .memory_arbiter import FairMemoryQueue
        def origin_of(item):
            return active[item[0]][0]
        def work_of(item):
            cta, index = item
            return active[cta][2][index].cold[0]
        fair_hbm = waiting[hbm_key] = FairMemoryQueue(origin_of, work_of)
    failed_read_route = set()
    inflight_fills = {}  # read key -> transport position, other position, waiters
    wake_id = count()
    launched = physical_launched = 0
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
        nonlocal launched, physical_launched, scheduled_events
        if launched >= blocks or (quota is not None and quota[cu] == 0):
            return
        if quota is not None:
            quota[cu] -= 1
        width = per_cu_widths[cu]
        kind = next(classes)
        graph = variants[kind][placement.slot_offset(slot) if placement else 0]
        active[launched] = (cu, clock_state(graph, instructions[kind], time, slot), tables[width][kind])
        scheduled_events += clock_event_count(graph) * width
        physical_launched += width
        if ledger is not None:
            stores[launched]={}
        heapq.heappush(calendar, (time, launched, 0, ''))
        launched += 1

    for slot in range(min(resident, math.ceil(blocks / compute_units))):
        for cu in range(compute_units):
            launch(cu, 0., slot)
    chronological = 0.
    while calendar or hbm:
        transport_done = None
        if hbm and (not calendar or hbm.finishes_at <= calendar[0][0]):
            transport_done, (cta, index, enqueued, stamp, other_stamp, owns_fill) = hbm.complete()
            ready, wake = transport_done, ''
        else:
            ready, cta, index, wake = heapq.heappop(calendar)
        if hbm is not None:
            # A hot-return retime can rebase a symbolic dependency, not
            # send an already-decoded request back into physical time.
            if ready > chronological:
                chronological = ready
            else:
                ready = chronological
        fair_wake = False
        if wake:
            queue = waiting[wake]
            if not queue:
                continue
            cta, index = queue.popleft()
            fair_wake = fair_hbm is not None and wake == hbm_key
        cu, state, routes = active[cta]
        replicas = per_cu_widths[cu]
        _, _, services = state.graph
        ports = services[index]
        request = routes[index]
        if transport_done is not None:
            amount, extra, _ = request.cold
            # The static graph expects the beginning of the last replica's
            # byte service. Use that clock for its return edge, with an
            # explicit floor at physical completion for subsequent events.
            ready = max(enqueued, transport_done - (amount - extra))
            port_work['MEMORY_HBM'] += amount
            wire = request.wire
            delivery = request.cold_return_after_transport
            if delivery is not None:
                # Group transport has already paid every CU's bytes. Its
                # last return observes both the common issue + isolated RAW
                # and delivery from the completion of the entire group.
                joined = max(enqueued, transport_done + delivery - wire.tail)
                if joined < ready:
                    ready = joined
                    overlapped_cold_reads += replicas
            if request.read_token is not None:
                read_id = request.read_token
                if request.private:
                    read_id = (cta, read_id)
                    private_reads[cta].add(read_id)
                tail = max(0., ready + wire.tail - transport_done)
                readonly.admit(read_id, transport_done, stamp, tail, False)
                if other_residency is not None:
                    other_residency.admit(read_id, transport_done, other_stamp, tail, False)
                if request.shared_fill:
                    replica_fill_events += 1
                    replica_footprint_saved += request.request_bytes - request.footprint
                if owns_fill:
                    _, _, followers = inflight_fills.pop(read_id)
                    # Followers are real VMEM requests. They recheck
                    # residency and pay L2 or HBM at the release clock.
                    for waiter_cta, waiter_index in followers:
                        heapq.heappush(calendar, (transport_done + tail, waiter_cta, waiter_index, ''))
        elif request is not None:
            origin = request.port
            port = wake[1] if wake else origin
            wire, request_bytes = request.wire, request.request_bytes
            read_id = request.read_token
            private, projected_private = request.private, request.projected
            if private and read_id is not None:
                read_id = (cta, read_id)
            shared_fill = request.shared_fill
            footprint, other_footprint = request.footprint, request.other_footprint
            event_key = cta, index
            covered_by_group = covered_by_distinct = False
            if read_id is not None and event_key not in failed_read_route:
                fill = readonly.cover_time(read_id, ledger.total, footprint)
                covered = fill is not None and fill <= ready
                other_fill = None
                if not covered and other_residency is not None:
                    other_fill = other_residency.cover_time(read_id, other_ledger.total, other_footprint)
                    covered_by_distinct = other_fill is not None and other_fill <= ready
                if request.join_pending and not covered and not covered_by_distinct:
                    pending = fill if other_fill is None else other_fill if fill is None else min(fill, other_fill)
                    if pending is not None:
                        # Wait for the original fill, then recheck capacity
                        # and compete for an L2 service slot. This models a
                        # cold miss joining a known in-flight transfer, not
                        # a hot reply before the line or a free second load.
                        if fair_wake:
                            fair_hbm.resolve(False)
                        if wake and waiting[wake]:
                            wake_at(max(device.get(wake[1], 0.), ready), wake)
                        heapq.heappush(calendar, (pending, cta, index, ''))
                        pending_fill_waits += replicas
                        continue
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
                    if fair_wake:
                        fair_hbm.resolve(False)
                        fair_wake = False
                    if waiting[wake]:
                        wake_at(max(device.get(wake[1], 0.), ready), wake)
                    wake = ''
            hot = read_id is not None and port == 'MEMORY_L2'
            amount, join_delay, warmed_response = request.hot if hot else request.cold
            if hbm is not None and port == 'MEMORY_HBM':
                if request.join_pending and event_key not in failed_read_route:
                    pending = inflight_fills.get(read_id)
                    if pending is not None:
                        position, other_position, followers = pending
                        fits = ledger.total - position + footprint <= readonly.capacity
                        fits_other = (other_residency is not None and other_footprint and
                                      other_ledger.total - other_position + other_footprint <= other_residency.capacity)
                        if fits or fits_other:
                            followers.append((cta, index))
                            pending_fill_waits += replicas
                            continue
                stamp = ledger.stamp(ready) if read_id is not None else 0
                other_stamp = (other_ledger.stamp(ready) if read_id is not None and other_residency is not None else 0)
                if ledger is not None:
                    ledger.admit(ready, footprint)
                    if other_ledger is not None and other_footprint:
                        other_ledger.admit(ready, other_footprint)
                owns_fill = request.join_pending and read_id not in inflight_fills
                if owns_fill:
                    inflight_fills[read_id] = stamp, other_stamp, []
                failed_read_route.discard(event_key)
                work = amount if population is None else request.cold_per_cu_ticks * transport_quantum
                hbm.enqueue(ready, cu, work, (cta, index, ready, stamp, other_stamp, owns_fill))
                continue
            busy = device.get(port, 0.)
            feed = request.hot_feed if hot else 0.
            if feed:
                # A calibrated raw-buffer L2 request takes an intake slot
                # and its actual line traffic. Start both services at the
                # same admission, not one added behind the other. The feed
                # cursor paces subsequent groups; it isn't an extra RAW
                # latency and does not replace the byte/response clocks.
                busy = max(busy, buffer_feed_free)
            key = -1, port
            if queue_for(ready, cta, index, key, busy, wake):
                if fair_wake:
                    fair_hbm.resolve(False)
                continue
            if fair_wake:
                fair_hbm.resolve(True)
            if feed:
                buffer_feed_free = ready + feed
                buffer_feed_work += feed
                buffer_feed_groups += replicas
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
                    # after the last copy. A later source-proved request can
                    # wait on this first fill, but has no early return.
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
            if queue_for(ready, cta, index, key, local[port], wake):
                continue
            local[port] = ready + amount
            if waiting[key]:
                wake_at(local[port], key)
        elif ports:
            local = per_cu[cu]
            start = ready
            for port, _ in ports:
                available = local[port]
                if available > start:
                    start = available
            if calendar and start > calendar[0][0]:
                heapq.heappush(calendar, (start, cta, index, ''))
                continue
            for port, amount in ports:
                local[port] = start + amount
            ready = start
        if index == len(services) - 1:
            if transport_done is not None:
                ready = max(ready, transport_done)
            del active[cta]
            if ledger is not None:
                del stores[cta]
            if cta in private_reads:
                keys = private_reads.pop(cta)
                readonly.forget(keys)
                if other_residency is not None:
                    other_residency.forget(keys)
            end = max(end, ready)
            launch(cu, ready, state.slot)
        else:
            if transport_done is None:
                for arrival, child in ready_successors(state, index, ready):
                    heapq.heappush(calendar, (arrival, cta, child, ''))
            else:
                for arrival, child in ready_successors(state, index, ready):
                    heapq.heappush(calendar, (max(arrival, transport_done), cta, child, ''))
    expected = blocks * per_cu_widths[0] if population is None else population.physical_ctas
    if active or inflight_fills or launched != blocks or physical_launched != expected:
        raise ValueError('Device replay did not retire every scheduled CTA')
    finish = max(end, buffer_feed_free, max(device.values(), default=0.),
                 max((max(cu, default=0.) for cu in per_cu), default=0.))
    proof={'mode': 'streaming_device_ports', 'scheduled_ctas': physical_launched,
                    'active_cus': physical_cus, 'scheduled_events': scheduled_events,
                    'contract': 'deterministic ready-time FIFO device service; CU-local issue/LDS clocks remain separate'}
    proof['device_port_work'] = dict(port_work)
    if hbm is not None:
        proof['hbm_ingress'] = ('concurrent physical-CU-weighted head share of the measured aggregate byte port'
                                if population is not None else
                                'concurrent equal CU-head share of the measured aggregate byte port')
        if overlapped_cold_reads:
            proof['overlapped_cold_read_responses'] = overlapped_cold_reads
        proof['contract'] = 'concurrent CU-head byte service; immutable fills publish before L2 recheck'
    elif fair_hbm is not None:
        proof['hbm_ingress'] = ('per-CU virtual finish at the measured aggregate byte port' if replicas == 1 else
                                'equal CU group virtual finish at the measured aggregate byte port')
        if fair_hbm_ingress:
            proof['contract'] = 'HBM issuer-head arbitration; other device ports use ready-time FIFO; CU clocks are local'
    if buffer_feed_groups:
        proof.update(buffer_l2_feed_ticks=buffer_feed_work, buffer_l2_feed_groups=buffer_feed_groups)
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
    if pending_fill_waits:
        proof['exact_pending_fill_waits'] = pending_fill_waits
    if common:
        proof.update(resident_common_lines_reserved_bytes=read_capacity - other_capacity,
                     distinct_residency_l2_bytes=distinct_residency_bytes)
    return finish,proof
