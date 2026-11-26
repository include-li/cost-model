"""Bind a source-proved scalar instruction graph to CTA replay packets."""

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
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


def expose_component_circuit(work, uid, circuit, *, fragments=(), fixed_state=False):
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
                          wave_services=tuple((port, wave, demand) for wave in owners),
                          wave_state_release=fixed_state and number == circuit.state_release))
    result = tuple(token(part, circuit.result) for part in range(count))
    if fragments:
        ready = tuple(result for _, _, result in fragments)
        parts.extend(Work(0., inputs=(token,), outputs=(exported,), source=work.source)
                     for token, exported in zip(result, ready))
        result = ready
    parts.append(Work(0., inputs=result, outputs=work.outputs, source=work.source))
    return proved_expansion(work, parts, 'register_pointwise' if fragments else 'component_circuit',
                            frontier_inputs=(v for _, args, _ in fragments for v in args))


def uniform_wave_issue(work, waves):
    """Recover one wave's issue amounts without dividing a CU bound."""
    by_wave = {w:{} for w in range(waves)}
    for resource, wave, ticks in work.wave_services:
        if wave not in by_wave or resource in by_wave[wave]:
            return None
        by_wave[wave][resource] = ticks
    if not by_wave[0] or any(row != by_wave[0] for row in by_wave.values()):
        return None
    return by_wave[0]


@dataclass(frozen=True)
class WaveCircuit:
    work: Work
    uid: object
    waves: int
    previous: frozenset
    template: tuple
    fallback: object

    kind = 'wave_local'
    lds_results = ()
    issue_results = ()

    def external(self, v, w):
        return ('wave-value', v, w) if v in self.previous else v

    @cached_property
    def inputs(self):
        return tuple(dict.fromkeys(self.external(v,w) for w in range(self.waves) for v in self.work.inputs))

    @cached_property
    def outputs(self):
        return self.work.outputs + tuple(('wave-value', v, w) for w in range(self.waves) for v in self.work.outputs)

    @property
    def packet_count(self):
        return len(self.template) * self.waves + 1

    def admissions(self, placement, count):
        return self.waves * sum(count(part, placement) for part in self.template)

    @cached_property
    def nodes(self):
        result, all_waves = [], []
        for w in range(self.waves):
            ready = {v:self.external(v,w) for v in self.work.inputs}
            for node in self.template:
                outputs = tuple(('wave-value', v, w) if v in self.work.outputs else
                                ('wave-circuit-step', self.uid, w, v) for v in node.outputs)
                result.append(replace(node, inputs=tuple(ready[v] for v in node.inputs), outputs=outputs,
                                      logical_wave=w, wave_services=tuple((p,w,n) for p,_,n in node.wave_services)))
                ready.update(zip(node.outputs, outputs))
            all_waves.extend(ready[v] for v in self.work.outputs)
        result.append(Work(0., inputs=tuple(all_waves), outputs=self.work.outputs, source=self.work.source,
                           request=self.work.request))
        return tuple(result)


def wave_local_circuit(work, uid, circuit, waves, previous, *, fixed_state=False):
    """Bind whole components to private wave clocks and physical issue."""
    fallback = work.device_expansion
    # One short fixed-state circuit can be used only by an exclusive CTA
    # replay. Do not expand neighbouring components that would share VCC.
    if fixed_state:
        if fallback is not None or not circuit or circuit.count != 1:
            return None
        budget = 192
    else:
        if fallback is None or fallback.kind != 'component_circuit':
            return None
        budget = 128
    if (len(work.outputs) != 1 or any(type(v) is not int for v in (*work.inputs, *work.outputs))
            or not 1 < waves <= 16 or not circuit or len(circuit.instructions) * circuit.count * waves > budget):
        return None
    amounts = uniform_wave_issue(work, waves)
    if amounts is None:
        return None
    local = replace(work, services={p:d/waves for p,d in work.services.items()},
                    issue=amounts, wave_services=tuple((p,0,n) for p,n in amounts.items()),
                    device_expansion=None)
    expansion = expose_component_circuit(local, uid, circuit, fixed_state=fixed_state)
    if expansion is None:
        return None
    template = expansion.nodes
    if fixed_state and circuit.state_release is None:
        # An unqualified last-use boundary retains the result fence
        # with no added service.
        template = (*template[:-1], replace(template[-1], wave_state_release=True))
    return WaveCircuit(work, uid, waves, frozenset(previous), template, fallback)


def wave_local_shuffle(work, uid, waves, previous):
    """Bind an exact pure lane permutation to its own physical wave.

    Byte-lane index preparation does not read the payload. The DS return
    is wave-private; only the original whole-form LGKM report is joined.
    Callers must reject partial LGKM thresholds, which need a different
    report representation, and prove that the conversion is wave-local.
    """
    fallback = work.device_expansion
    if (fallback is None or fallback.kind != 'shuffle_byte_index' or len(work.outputs) != 1
            or work.request not in ('', 'lgkm') or work.reads or work.writes or work.memory
            or work.lds_results or work.issue_results or work.backing_charges
            or not 1 < waves <= 16 or any(type(v) is not int for v in (*work.inputs, *work.outputs))):
        return None
    parts = []
    for node in fallback.nodes:
        if (node.request not in ('', work.request) or node.memory or node.wire or node.reads or node.writes
                or node.lds_results or node.issue_results or node.backing_charges):
            return None
        amounts = uniform_wave_issue(node, waves)
        if amounts is None:
            return None
        parts.append(replace(node, services={p:d/waves for p,d in node.services.items()},
                             issue=amounts, request='',
                             wave_services=tuple((p,0,n) for p,n in amounts.items())))
    return WaveCircuit(work, uid, waves, frozenset(previous), tuple(parts), fallback)
