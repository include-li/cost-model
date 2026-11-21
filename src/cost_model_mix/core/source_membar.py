"""Workgroup LDS publication from traceable TTGIR allocations.

HCU inserts local barriers after its shared-allocation effect analysis.
Model the subset provable before allocation: RAW, WAR and WAW on the same
explicit allocation, with path/loop joins. Allocation reuse and async-memory
filters require backend facts and are not invented by this pass.
"""
from dataclasses import dataclass, replace

from .algebra import Flow, Loop, Work


@dataclass(frozen=True)
class Effects:
    reads: frozenset = frozenset()
    writes: frozenset = frozenset()

    def union(self, other):
        return Effects(self.reads | other.reads, self.writes | other.writes)

    def conflicts(self, other):
        return bool(self.writes & (other.reads | other.writes) or self.reads & other.writes)


def _merge(states):
    reads = frozenset()
    writes = frozenset()
    for state in states:
        reads |= state.reads
        writes |= state.writes
    return Effects(reads, writes)


def local_barriers(nodes, latency):
    """Infer static rendezvous sites, including loop-carried publication.

    An explicit buffer's effect in HCU Membar is the allocation interval,
    not a sampled tile address. A loop header receives both the incoming
    state and the backedge. Converge monotonically on the effect sets;
    a newly required static barrier remains at that site for all iterations.
    """
    sites = {}
    empty = Effects()

    def analyze(sequence, entry):
        state = entry
        for item in sequence:
            if isinstance(item, Loop):
                if item.count <= 0:
                    continue
                if item.count == 1:
                    state = analyze(item.body, state)
                    continue
                header = state
                while True:
                    carried = analyze(item.body, header)
                    combined = header.union(carried)
                    if combined == header:
                        state = carried
                        break
                    header = combined
                continue
            if isinstance(item, Flow):
                end = {}
                referenced = set()
                for block, body, parents in item.blocks:
                    preds = [end[key] for key in parents if key in end]
                    referenced.update(parents)
                    end[block] = analyze(body, _merge(preds) if preds else state)
                state = _merge([effect for key, effect in end.items() if key not in referenced])
                continue
            if item.barrier:
                state = empty
            if not item.shared_allocations:
                continue
            roots = frozenset(item.shared_allocations)
            current = Effects(roots if item.reads else frozenset(), roots if item.writes else frozenset())
            if id(item) not in sites and state.conflicts(current):
                sites[id(item)] = {'line': item.source, 'allocations': tuple(sorted(roots)),
                                   'read': item.reads, 'write': item.writes}
            if id(item) in sites:
                state = empty
            state = state.union(current)
        return state

    analyze(nodes, empty)

    def render(sequence):
        out = []
        for item in sequence:
            if isinstance(item, Loop):
                out.append(replace(item, body=render(item.body)))
            elif isinstance(item, Flow):
                out.append(Flow(tuple((block, render(body), parents) for block, body, parents in item.blocks)))
            else:
                if id(item) in sites:
                    out.append(Work(latency, barrier=True, source=item.source, waits=(('lgkm', 0),),
                                    barrier_scope='lds_publication', gate=True))
                out.append(item)
        return out

    if not sites:
        return nodes, ()
    return render(nodes), tuple(sites.values())
