"""Bind a source-proved scalar instruction graph to CTA replay packets."""

from collections import defaultdict
from functools import lru_cache
import heapq
import math

from .algebra import Work, proved_expansion


# Bound graph construction independently of the candidate's measured or
# predicted speed. For wide values, a packet can carry a burst of identical
# instructions; a consumer waits for that burst, not for the other packets.
_INSTRUCTION_PACKET_BUDGET = 48


@lru_cache(maxsize=256)
def _issue_order(instructions, sizes, intervals):
    """A feasible ready-first ordering for the CTA's local issue clocks.

    Actual admissions and completions are still replayed with the launch
    ports. In particular neither this order nor an isolated latency is a
    reservation of the VALU and SFU simultaneously.
    """
    children = [[] for _ in instructions]
    for i, inst in enumerate(instructions):
        for parent in inst.parents:
            children[parent].append(i)
    remaining = [[len(inst.parents) for inst in instructions] for _ in sizes]
    returns = [[0.] * len(instructions) for _ in sizes]
    ready = [(0., p, i) for p in range(len(sizes)) for i, inst in enumerate(instructions) if not inst.parents]
    heapq.heapify(ready)
    order, free = [], defaultdict(float)
    while ready:
        arrival, p, i = heapq.heappop(ready)
        inst = instructions[i]
        start = max(arrival, free[inst.resource])
        if ready and start > ready[0][0]:
            heapq.heappush(ready, (start, p, i))
            continue
        issue = intervals[i] * sizes[p]
        free[inst.resource] = start + issue
        returns[p][i] = start + max(issue, inst.latency + (sizes[p] - 1) * inst.interval)
        order.append((p, i))
        for child in children[i]:
            remaining[p][child] -= 1
            if not remaining[p][child]:
                heapq.heappush(ready, (max(returns[p][a] for a in instructions[child].parents), p, child))
    return tuple(order)


def expose_component_circuit(work, uid, circuit, *, fragments=()):
    """Require identical whole-component work in each proved owning wave.

    The input and final result retain their original whole-SSA availability.
    Within the lowering, different register packets need not wait for each
    other's intermediate results. Optional fragments carry explicit source
    clock tokens for homogeneous contiguous register groups; without that
    proof every fragment still reads the original whole operands.
    """
    instructions = circuit.instructions
    if (not instructions or len(instructions) > _INSTRUCTION_PACKET_BUDGET
            or work.request or work.reads or work.writes):
        return None
    totals = defaultdict(float)
    for inst in instructions:
        totals[inst.resource] += inst.interval * circuit.count
    if (not all(math.isfinite(amount) and amount > 0 for amount in totals.values())
            or set(totals) != set(work.services) or set(totals) != set(work.issue or ())):
        return None
    by_port = defaultdict(dict)
    for resource, wave, amount in work.wave_services:
        by_port[resource][wave] = amount
    owners = tuple(sorted(by_port[instructions[0].resource]))
    if not owners or any(tuple(sorted(by_port[port])) != owners or
                         any(not math.isclose(amount, total, rel_tol=1e-9, abs_tol=1e-9)
                             for amount in by_port[port].values()) for port, total in totals.items()):
        return None
    if fragments:
        sizes = tuple(size for size, _, _ in fragments)
        if (not all(size > 0 for size in sizes) or sum(sizes) != circuit.count
                or len(sizes) * len(instructions) > _INSTRUCTION_PACKET_BUDGET):
            return None
        count = len(sizes)
    else:
        count = min(circuit.count, _INSTRUCTION_PACKET_BUDGET // len(instructions))
        width, excess = divmod(circuit.count, count)
        sizes = tuple(width + (part < excess) for part in range(count))
    intervals = tuple(max(inst.interval, work.issue[inst.resource] * inst.interval / totals[inst.resource])
                      for inst in instructions)
    order = _issue_order(instructions, sizes, intervals)
    if len(order) != len(instructions) * count:
        return None

    def token(part, number):
        return ('component-circuit', uid, part, number)

    parts = []
    for part, number in order:
        inst = instructions[number]
        size, port = sizes[part], inst.resource
        demand = size * inst.interval
        initial = fragments[part][1] if fragments else work.inputs
        inputs = tuple(token(part, a) for a in inst.parents) if inst.parents else initial
        parts.append(Work(inst.latency + (size - 1) * inst.interval,
                          {port: work.services[port] * demand / totals[port]}, inputs,
                          (token(part, number),), source=work.source,
                          issue={port: intervals[number] * size}, issue_scope=work.issue_scope,
                          service_scope=work.service_scope,
                          wave_services=tuple((port, wave, demand) for wave in owners)))
    result = tuple(token(part, circuit.result) for part in range(count))
    if fragments:
        ready = tuple(result for _, _, result in fragments)
        parts.extend(Work(0., inputs=(token,), outputs=(exported,), source=work.source)
                     for token, exported in zip(result, ready))
        result = ready
    parts.append(Work(0., inputs=result, outputs=work.outputs, source=work.source))
    return proved_expansion(work, parts, 'register_pointwise' if fragments else 'component_circuit',
                            frontier_inputs=(v for _, args, _ in fragments for v in args))
