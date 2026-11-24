"""Compile the deterministic calendar's invariant graph and request facts.

These plans don't choose an event budget or alter numeric weights. The
original vertex order remains the tie breaker; all runtime queues and
cache fills still belong to a replay, never to a template.
"""
from dataclasses import dataclass
import math
from .clock_factoring import factor_clock_links, factor_clock_rows
from .clock_rows import ClockInputs, ClockRow, ClockRows, block_origins, successor_links


@dataclass(frozen=True)
class ClockProgram:
    links: tuple
    joins: tuple

    @classmethod
    def compile(cls, graph, *, share_clocks=True):
        uses, pending, services = graph
        terminal = len(services) - 1
        if isinstance(uses, ClockInputs):
            # Wide rows already share their predecessor blocks. Preserve
            # that structure even for a launch with few CTA copies.
            factored = factor_clock_rows(uses, pending, services, device_port)
            if factored is None:
                uses = successor_links(uses.rows, uses.indices)
        else:
            factored = factor_clock_links(uses, pending) if share_clocks else None
        if factored is not None:
            uses, pending = factored
        slots = [-1] * len(pending)
        counts = []
        for event, n in enumerate(pending):
            if n > 1:
                slots[event] = len(counts)
                counts.append(n)
        external = [bool(ports) or event == terminal for event, ports in enumerate(services)]
        external.extend(False for _ in range(len(pending) - len(external)))
        links = tuple(tuple((target, delta, slots[target], external[target]) for target, delta in children)
                      for children in uses)
        return cls(links, tuple(counts))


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

    last = {}
    ancestry = []
    block_ancestors = {}
    checked = set()
    candidates = set(exclusive)
    following = {}
    coadmitted = {}

    def merge(into, facts):
        for port, prior in facts.items():
            if prior > into.get(port, -1):
                into[port] = prior

    def inherited(into, edges):
        for parent, lag in edges:
            if lag < 0 or not math.isfinite(lag):
                return False
            merge(into, ancestry[indices[parent]])
        return True

    for index, (row, ports) in enumerate(zip(rows, services)):
        ancestors = {}
        if isinstance(row, ClockRow):
            for block in row.blocks:
                if block not in checked:
                    if any(lag < 0 or not math.isfinite(lag) for _, lag in block.entries):
                        return graph
                    checked.add(block)
                shape = block.index, block.origins
                if shape not in block_ancestors:
                    facts = {}
                    for parent in block_origins(*shape):
                        merge(facts, ancestry[indices[parent]])
                    block_ancestors[shape] = facts
                merge(ancestors, block_ancestors[shape])
        elif not inherited(ancestors, row.items()):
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
                if predecessor is not None and ancestors.get(port) != predecessor:
                    candidates.discard(port)
                    continue
                if predecessor is not None:
                    following[predecessor, port] = index
                ancestors[port] = last[port] = index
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
    edges = ClockInputs(result, ids, indices) if compressed else successor_links(result)
    return edges, list(map(len, result)), reservations
