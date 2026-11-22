"""Same-CTA vector-read return scene after a proved LDS publication.

A publication is neither a blanket vmcnt drain nor an L1 invalidation. Only
loads actually needed by its ordered store are known complete. Count the
whole CTA's intervening/in-flight prefix as a conservative footprint, and
make no admission claim across uncertain control or multiple resident CTAs.
"""
from collections import defaultdict
from dataclasses import dataclass

from .memory import Region, cache_covers


@dataclass(frozen=True)
class ReadWordSet:
    storage: str
    # Each (affine address, byte offset) maps to the predicates allowing it.
    words: dict
    source: int


class ReadOrigins:
    """Track the read *occurrences* required by an SSA value, not source order."""

    def __init__(self):
        self.by_value = {}

    def required(self, inputs):
        return set().union(*(self.by_value.get(v, ()) for v in inputs))

    def bind(self, outputs, parents):
        for value in outputs:
            self.by_value[value] = frozenset(parents)

    def clear(self):
        self.by_value.clear()


class CausalReadWindow:
    """L2 RAW reuse in a proven launch-wide, disjoint read-only footprint.

    The caller proves capacity for the *whole* launch, not the source-order
    prefix. The request must wait for each covering read through its actual
    operands. An independent request after a consumer does not qualify.
    """

    def __init__(self):
        self.origins = ReadOrigins()
        self.reads = {}

    def price(self, region, inputs):
        sources = [self.reads[uid] for uid in self.origins.required(inputs) if uid in self.reads]
        if cache_covers(region, [(old, align) for old, align, _ in sources]):
            return {'source_read_lines': sorted(line for old, _, line in sources if old.storage == region.storage),
                    'contract': 'read-only launch capacity and consumer SSA dependency; backing budget unchanged'}
        return None

    def observe(self, uid, inputs, outputs, load=None):
        parents = self.origins.required(inputs)
        if load is not None:
            self.reads[uid] = load
            parents.add(uid)
        self.origins.bind(outputs, parents)


def read_words(region, packets, source, delta=0):
    if (not isinstance(region, Region) or not region.complete or not region.storage.startswith('global:') or
            region.storage.endswith(':?') or not packets or any(width != 4 or not rows for width, rows in packets)):
        return None
    words = defaultdict(set)
    for _, rows in packets:
        for _, terms, offset, predicate in rows:
            words[terms, offset + delta].add(predicate)
    return ReadWordSet(region.storage, dict(words), source)


class LocalReadWindow:
    def __init__(self, capacity):
        self.capacity = int(capacity)
        self.prefix = 0
        self.reads = {}
        self.completed = set()
        self.origins = ReadOrigins()
        self.disabled = self.capacity <= 0

    @classmethod
    def join_prefixes(cls, capacity, prefixes):
        """Carry only the worst VMEM footprint into a new acyclic block."""
        if not prefixes or any(p is None for p in prefixes) or max(prefixes) > capacity:
            return None
        result = cls(capacity)
        result.prefix = max(prefixes)
        return result

    def stop(self):
        self.disabled = True
        self.reads.clear()
        self.completed.clear()
        self.origins.clear()

    def price(self, load):
        if self.disabled or load is None or self.prefix > self.capacity:
            return None
        # Do not replace an unknown predicate by a store/read seen in the
        # all-active scenario. Every requested word must have a completed
        # producer with the same predicate, or an unconditional producer.
        words = defaultdict(set)
        origins = []
        for key in sorted(self.completed):
            read = self.reads.get(key)
            if read is None or load.storage != read.storage:
                continue
            for addr, predicates in read.words.items():
                if addr in load.words:
                    words[addr].update(predicates - {None})
            origins.append(read.source)
        if not all(True in words[addr] or predicates <= words[addr] for addr, predicates in load.words.items()):
            return None
        return {'source_read_lines': origins, 'cu_prefix_bytes': self.prefix, 'l1_window_bytes': self.capacity,
                'required_dwords': len(load.words),
                'contract': 'default buffer read after an operand-dependent LDS publication; retain backing-port budget'}

    def observe(self, uid, inputs, outputs, *, traffic=0, unknown=False, write=False, load=None, publish=False):
        if self.disabled:
            return
        if unknown or self.prefix + traffic > self.capacity:
            self.stop()
            return
        parent_reads = self.origins.required(inputs)
        self.prefix += traffic
        if write:
            # Hold a conservative traffic prefix, but no cache/storage
            # facts across a global write, even through untracked aliases.
            self.reads.clear()
            self.completed.clear()
        if publish:
            self.completed.update(k for k in parent_reads if k in self.reads)
        if load is not None:
            self.reads[uid] = load
            parent_reads.add(uid)
        self.origins.bind(outputs, parent_reads)
