"""Compile the deterministic calendar's invariant graph and request facts.

These plans don't choose an event budget or alter numeric weights. The
original vertex order remains the tie breaker; all runtime queues and
cache fills still belong to a replay, never to a template.
"""
from dataclasses import dataclass
import math
from .clock_factoring import (PullClockWeights, ShiftedClockWeights, factor_clock_links, factor_clock_readiness,
                              factor_clock_rows)
from .clock_rows import ClockInputs, ClockRow, ClockRows, block_origins, successor_links


@dataclass(frozen=True, slots=True)
class ClockProgram:
    links: tuple
    join_slots: tuple
    publish: bytes
    joins: tuple
    weights: PullClockWeights | None = None
    shifted: ShiftedClockWeights | None = None

    @property
    def pull(self):
        return self.weights is not None

    @classmethod
    def compile(cls, graph, *, share_clocks=True, cut_events=None, pull=False, reuse_shifted_values=False):
        uses, pending, services = graph
        terminal = len(services) - 1
        readiness = (factor_clock_readiness(uses, pending, services, device_port)
                     if pull and isinstance(uses, ClockInputs) else None)
        weights = None
        shifted = None
        if readiness is not None:
            factored, weights = readiness
        elif isinstance(uses, ClockInputs):
            # Wide rows already share their predecessor blocks. Preserve
            # that structure even for a launch with few CTA copies.
            bound = factor_clock_rows(uses, pending, services, device_port, share_clocks=share_clocks,
                                      cut_events=cut_events, reuse_shifted_values=reuse_shifted_values)
            factored = None
            if bound is None:
                uses = successor_links(uses.rows, uses.indices)
            else:
                factored, shifted = bound
        else:
            factored = factor_clock_links(uses, pending) if share_clocks else None
        if factored is not None:
            uses, pending = factored
        external = [bool(ports) or event == terminal for event, ports in enumerate(services)]
        external.extend(False for _ in range(len(pending) - len(external)))
        if readiness is None and (share_clocks or factored is not None):
            protected = external
            if shifted is not None:
                protected = [outside or action is not None or i in shifted.stamp_sources
                             for i, (outside, action) in enumerate(zip(external, shifted.actions))]
            uses, pending = forward_zero_joins(uses, pending, protected)
        slots = [-1] * len(pending)
        counts = []
        for event, n in enumerate(pending):
            if n > 1:
                slots[event] = len(counts)
                counts.append(n)
        # Join slots and publication flags belong to the destination clock.
        # Store them once, even when many source rows feed the same clock.
        return cls(tuple(map(tuple, uses)), tuple(slots), bytes(external), tuple(counts), weights, shifted)


def forward_zero_joins(uses, indegrees, external):
    """Flatten zero-lag, single-reader clocks in the execution program.

    All clocks have the same CTA admission floor, so a zero edge lets
    the reader take the maximum directly. Redirect the entire chain in
    one pass over the edges. In particular, don't repeatedly copy the
    growing predecessor set of a long chain of joins.
    """
    next_clock = {}
    for clock, children in enumerate(uses):
        if clock and not external[clock] and indegrees[clock] and len(children) == 1:
            target, lag = children[0]
            if lag == 0 and 0 <= target < len(uses):
                next_clock[clock] = target
    if not next_clock:
        return uses, indegrees

    routes = {}
    for clock in next_clock:
        trail = []
        while clock in next_clock and clock not in routes:
            routes[clock] = None
            trail.append(clock)
            clock = next_clock[clock]
        target = routes.get(clock, clock)
        if target is None:
            return uses, indegrees
        for alias in trail:
            routes[alias] = target

    redirected = list(uses)
    pending = list(indegrees)
    for alias, child in next_clock.items():
        redirected[alias] = ()
        pending[child] -= 1
    for source, children in enumerate(redirected):
        moved = [(child, lag) for child, lag in children if child in routes]
        if not moved:
            continue
        kept = {child: lag for child, lag in children if child not in routes}
        if len(kept) + len(moved) != len(children):
            return uses, indegrees
        for alias, lag in moved:
            target = routes[alias]
            if target == source or not math.isfinite(lag):
                return uses, indegrees
            pending[alias] -= 1
            if target not in kept:
                pending[target] += 1
                kept[target] = lag
            elif math.isfinite(kept[target]):
                # Both terms add to the same source stamp. Keep the
                # larger weight instead of counting that source twice.
                kept[target] = max(kept[target], lag)
            else:
                return uses, indegrees
        redirected[source] = tuple(kept.items())
    if any(pending[alias] != 0 for alias in routes):
        return uses, indegrees
    return redirected, pending


def bind_port_indices(variants):
    """Intern physical port identities across the already-rotated graphs.

    Compilation still sees the named resources and their admission order.
    Replay only needs a clock slot for each name, shared by every graph
    using that physical resource on the same CU.
    """
    ids = {}
    mapped = {}
    bound = []
    for family in variants:
        row = []
        for uses, pending, ports in family:
            # Several rotations can share the entire service table.
            index = id(ports)
            if index not in mapped:
                mapped[index] = tuple(tuple((ids.setdefault(port, len(ids)), time) for port, time in event)
                                      if event else () for event in ports)
            row.append((uses, pending, mapped[index]))
        bound.append(tuple(row))
    return bound, len(ids)


def device_port(port):
    return isinstance(port, str) and port.startswith('MEMORY_')


def exclusive_ports(graphs, slots, placement):
    """Ports that cannot be touched by two initially resident slots on one CU."""
    local = {port for graph in graphs for item in graph[2] for port, _ in item if not device_port(port)}
    if slots == 1:
        return local
    if placement is None or not local:
        return set()
    offsets = [placement.slot_offset(slot) for slot in range(slots)]
    if len(set(offsets)) != len(offsets):
        return set()
    occupants = {}
    for offset in offsets:
        for port in local:
            if isinstance(port, tuple):
                family, lane = port
                key = family, (lane + offset) % placement.simds
                occupants[key] = occupants.get(key, 0) + 1
    return {port for port in local if isinstance(port, tuple) and all(
        occupants[port[0], (port[1] + offset) % placement.simds] == 1 for offset in offsets)}


def ordered_port_projection(graph, exclusive):
    """Compile demonstrably ordered private port admissions to clock edges.

    A port's next user must depend on the previous user. Therefore a private
    port with this proof cannot choose between contenders: it only contributes
    the previous admission plus its service time. Do not project a port of a
    mixed multi-port admission, and never project a device request. This is
    used only without CTA refills; the old final port tail can then be
    accounted for at retirement without changing dispatch order.
    """
    if not exclusive:
        return graph
    uses, indegrees, services = graph
    compressed = isinstance(uses, ClockInputs)
    if compressed:
        rows = uses.rows
        ids, indices = uses.ids, uses.indices
    else:
        rows = [{} for _ in services]
        for parent, children in enumerate(uses):
            for child, lag in children:
                if child <= parent or parent in rows[child]:
                    return graph
                rows[child][parent] = lag
        if list(map(len, rows)) != indegrees:
            return graph
        ids = indices = range(len(services))

    # A field stores one plus the latest ancestor's index for a port.
    # Reserve a high bit in every field to compare all fields without
    # a borrow passing from one port into the next.
    bits = len(rows).bit_length()
    stride = bits + 1
    field = (1 << bits) - 1
    offsets = {port: i * stride for i, port in enumerate(exclusive)}
    guard = sum(1 << (shift + bits) for shift in offsets.values())
    last = {}
    ancestry = []
    block_ancestors = {}
    range_ancestors = {}
    checked = set()
    candidates = set(exclusive)
    following = {}
    coadmitted = {}

    def merge(a, b):
        greater_equal = ((a | guard) - b) & guard
        select = greater_equal - (greater_equal >> bits)
        return b ^ ((a ^ b) & select)

    def inherited(edges):
        facts = 0
        for parent, lag in edges:
            if lag < 0 or not math.isfinite(lag):
                return None
            facts = merge(facts, ancestry[indices[parent]])
        return facts

    def bind_range(region):
        ancestors = 0
        for block in region.blocks:
            if block not in checked:
                if any(lag < 0 or not math.isfinite(lag) for _, lag in block.entries):
                    return None
                checked.add(block)
            shape = block.index, block.origins
            if shape not in block_ancestors:
                facts = 0
                for parent in block_origins(*shape):
                    facts = merge(facts, ancestry[indices[parent]])
                block_ancestors[shape] = facts
            ancestors = merge(ancestors, block_ancestors[shape])
        return ancestors

    for index, (row, ports) in enumerate(zip(rows, services)):
        ancestors = 0
        if isinstance(row, ClockRow):
            for region in row.ranges:
                if region not in range_ancestors:
                    facts = bind_range(region)
                    if facts is None:
                        return graph
                    range_ancestors[region] = facts
                ancestors = merge(ancestors, range_ancestors[region])
        else:
            ancestors = inherited(row.items())
            if ancestors is None:
                return graph
        if ports:
            names = {port for port, _ in ports}
            if len(names) != len(ports) or any(amount < 0 or not math.isfinite(amount) for _, amount in ports):
                return graph
            if len(names) > 1:
                for port in names:
                    coadmitted.setdefault(port, set()).update(names)
            for port, _ in ports:
                if port not in candidates:
                    continue
                predecessor = last.get(port)
                shift = offsets[port]
                if predecessor is not None and ((ancestors >> shift) & field) != predecessor + 1:
                    candidates.discard(port)
                    continue
                if predecessor is not None:
                    following[predecessor, port] = index
                ancestors = (ancestors & ~(field << shift)) | ((index + 1) << shift)
                last[port] = index
        if not candidates:
            return graph
        ancestry.append(ancestors)
    # A coadmitted port can change the old multi-port retry/tie rule. Keep
    # its entire connected admission family if any member needs arbitration.
    rejected = list(coadmitted.keys() - candidates)
    while rejected:
        for port in coadmitted[rejected.pop()] & candidates:
            candidates.remove(port)
            rejected.append(port)
    if not candidates:
        return graph
    terminal = len(services) - 1
    additions = {}
    reservations = list(services)
    for index, ports in enumerate(services):
        if not ports or not all(port in candidates for port, _ in ports):
            continue
        for port, amount in ports:
            successor = following.get((index, port), terminal)
            if successor <= index:
                # Keep the original graph for non-Timeline terminal shapes.
                return graph
            edges = additions.setdefault(successor, {})
            origin = ids[index]
            edges[origin] = max(edges.get(origin, 0.), amount)
        reservations[index] = ()
    clocks = ClockRows()
    result = tuple(clocks.join(row, additions[index]) if index in additions else row
                   for index, row in enumerate(rows))
    edges = ClockInputs(result, ids, indices, uses.deferred) if compressed else successor_links(result)
    return edges, list(map(len, result)), reservations
