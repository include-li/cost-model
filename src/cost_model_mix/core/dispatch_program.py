"""Compile the deterministic calendar's invariant graph and request facts.

These plans don't choose an event budget or alter numeric weights. The
original vertex order remains the tie breaker; all runtime queues and
cache fills still belong to a replay, never to a template.
"""
from dataclasses import dataclass
import math
from .clock_factoring import factor_clock_links


@dataclass(frozen=True)
class ClockProgram:
    links: tuple
    joins: tuple

    @classmethod
    def compile(cls, graph, *, share_clocks=True):
        uses, pending, services = graph
        terminal = len(services) - 1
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
    last = {}
    waiting = [None] * len(services)
    candidates = set(exclusive)
    following = {}
    coadmitted = {}
    for index, (children, ports) in enumerate(zip(uses, services)):
        if any(child <= index or delta < 0 or not math.isfinite(delta) for child, delta in children):
            return graph
        ancestors = waiting[index] or {}
        waiting[index] = None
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
        if not ancestors:
            continue
        for child, _ in children:
            facts = waiting[child]
            if facts is None:
                waiting[child] = dict(ancestors)
            else:
                for port, prior in ancestors.items():
                    if prior > facts.get(port, -1):
                        facts[port] = prior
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
    result, pending, reservations = list(uses), list(indegrees), list(services)
    for index, ports in enumerate(services):
        if not ports or not all(port in candidates for port, _ in ports):
            continue
        edges = dict(uses[index])
        for port, amount in ports:
            successor = following.get((index, port), terminal)
            if successor <= index:
                # Keep the original graph for non-Timeline terminal shapes.
                return graph
            if successor not in edges:
                pending[successor] += 1
                edges[successor] = amount
            else:
                # max(t + a, t + b) == t + max(a,b); never sum clock lags.
                edges[successor] = max(edges[successor], amount)
        result[index] = list(edges.items())
        reservations[index] = ()
    return result, pending, reservations
