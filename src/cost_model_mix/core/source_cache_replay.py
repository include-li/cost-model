"""Qualified line residency in an acyclic TTGIR device trace.

The independent gfx936 probe only supports a completed full-line store prime.
An unresolved EXEC bit is not a write: same-predicate coverage is allowed
only when that predicate is the one required to issue the reload of the line.
"""
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from math import gcd

from .memory import CACHE_LINE_BYTES, Region
from .source_read_reuse import ReadScope


@dataclass(frozen=True)
class Wire:
    bytes: int
    tail: float
    kind: str = ''
    alignment: int = 1
    packets: tuple = ()  # (width, ((wave, affine terms, byte offset, EXEC predicate), ...))
    tag: object = None
    reload_of: object = None
    hot_bytes: int = 0
    hot_ticks: float = 0.
    port_bytes: tuple = ()  # optional explicit split; never forward an already mixed burst
    read_key: object = None  # identical immutable load footprint in the replay scope
    read_scope: ReadScope = ReadScope.ITERATION
    immutable_l2_bytes: int = 0  # a bound on distinct 64B lines of one identical read
    report_kind: str = ''   # one source-proved request of a known result-return class
    l2_reply_ticks: float | None = None  # matched L2 RAW, not a service-clock credit
    private_projection: object = None  # symbolic byte geometry; freeze at counted-loop emission
    private_group_key: object = None  # bound launch-relative identity, never shared between CTAs
    private_group_covers: tuple = ()  # candidate line-cover witnesses in the same private group
    l2_line_bound: int = 0  # distinct backing-line upper bound across all representative translations
    l2_feed_ticks: float = 0.  # independent full-wave raw read feed, only on a confirmed L2 route

    def port(self, resource):
        if not self.port_bytes:
            return self
        amount = next((n for name, n in self.port_bytes if name == resource), 0)
        return Wire(amount, self.tail) if amount else None


def _byte_masks(lo, width):
    first, last = lo // CACHE_LINE_BYTES, (lo + width - 1) // CACHE_LINE_BYTES
    for line in range(first, last + 1):
        base = CACHE_LINE_BYTES * line
        start = max(0, lo - base)
        stop = min(CACHE_LINE_BYTES, lo + width - base)
        yield line, ((1 << (stop - start)) - 1) << start


def _primed_lines(writer, phase):
    """Line coverage in a single producer wave, like the prime witness."""
    by_line = defaultdict(lambda: defaultdict(dict))
    for wave, lo, predicate in writer:
        if predicate is None:
            continue
        for line, mask in _byte_masks(lo + phase, 16):
            states = by_line[line][wave]
            states[predicate] = states.get(predicate, 0) | mask
    full = (1 << CACHE_LINE_BYTES) - 1
    hot = {}
    for line, waves in by_line.items():
        predicates = set()
        for states in waves.values():
            always = states.get(True, 0)
            if always == full:
                predicates = {True}
                break
            predicates.update(key for key, mask in states.items() if mask | always == full)
        hot[line] = predicates
    return hot


def cold_bytes(read_packets, write_packets, alignment):
    """Upper bound on the unprimed request lines, not a cache-hit fraction.

    The pricing contract counts packet lines or their first-touch union. Sum
    per-wave packet misses (which also bounds misses in the union) and take
    the worst allowed phase independently per affine address class.
    """
    if not read_packets or not write_packets or any(width != 16 for width, _ in write_packets):
        return None
    stores = defaultdict(list)
    for _, accesses in write_packets:
        for wave, terms, lo, predicate in accesses:
            stores[terms].append((wave, lo, predicate))
    misses = [0] * len(read_packets)
    loads = defaultdict(list)
    for i, (width, accesses) in enumerate(read_packets):
        if width not in (4, 8, 16) or not accesses:
            return None
        for wave, terms, lo, predicate in accesses:
            loads[terms].append((i, wave, lo, width, predicate))
    for terms, addresses in loads.items():
        grain = gcd(CACHE_LINE_BYTES, max(1, alignment), *(abs(value) for _, value in terms))
        worst = [0] * len(misses)
        for phase in range(0, CACHE_LINE_BYTES, grain):
            hot = _primed_lines(stores.get(terms, ()), phase)
            cold = defaultdict(set)
            for i, wave, lo, width, predicate in addresses:
                for line, _ in _byte_masks(lo + phase, width):
                    primed = hot.get(line, ())
                    if True not in primed and predicate not in primed:
                        cold[i].add((wave, line))
            for i, lines in cold.items():
                worst[i] = max(worst[i], CACHE_LINE_BYTES * len(lines))
        misses = [a + b for a, b in zip(misses, worst)]
    return tuple(misses)


def annotate_reload_pairs(nodes, rate):
    """Attach evidence without changing the packet graph on a cache miss."""
    producers = {}
    out = []
    found = False

    def mark(wire, writer, cold):
        hot = max(0, wire.bytes - cold)
        return replace(wire, reload_of=writer.tag, hot_bytes=hot, hot_ticks=rate * hot) if hot else wire

    for index, work in enumerate(nodes):
        wire, region = work.wire, work.memory
        if work.writes:
            if not isinstance(region, Region) or region.storage == 'global:?':
                producers.clear()
            elif region.storage.startswith('global:'):
                producers.pop(region.storage, None)
                # No completion marker is available for a split writer.
                if wire and wire.kind == 'buffer_store' and region.complete and wire.packets and work.device_expansion is None:
                    work = replace(work, wire=replace(wire, tag=index))
                    producers[region.storage] = region, work.wire
        if (work.reads and not work.writes and isinstance(region, Region) and region.complete and
                wire and wire.kind == 'global_load' and region.storage in producers):
            target, writer = producers[region.storage]
            # This is the same alias edge used by Schedule.issue to wait for
            # store completion, not merely source order or a port stamp.
            cold = (cold_bytes(wire.packets, writer.packets, gcd(wire.alignment, writer.alignment))
                    if region.overlaps(target) else None)
            if cold is not None:
                updated = mark(wire, writer, sum(cold))
                expansion = work.device_expansion
                steps = expansion.nodes if expansion is not None and expansion.kind == 'vmem_requests' else ()
                reads = tuple(i for i, part in enumerate(steps) if part.reads)
                packets = steps
                if len(reads) == len(cold) and all(steps[i].wire is not None for i in reads):
                    marks = dict(zip(reads, cold))
                    packets = tuple(replace(p, wire=mark(p.wire, writer, marks[i])) if i in marks else p
                                    for i, p in enumerate(steps))
                if updated.hot_bytes or any(p.wire and p.wire.hot_bytes for p in packets):
                    found = True
                    if packets:
                        expansion = replace(expansion, nodes=packets)
                    work = replace(work, wire=updated, device_expansion=expansion)
        out.append(work)
    return (nodes if all(a is b for a, b in zip(nodes, out)) else out), found


class ReuseClock:
    """Traffic since a store, including earlier arrivals still in flight."""
    def __init__(self, tail):
        self.total = 0
        self.pending = deque()
        self.inflight = 0
        self.tail = tail

    def stamp(self, now):
        while self.pending and self.pending[0][0] <= now:
            _, amount = self.pending.popleft()
            self.inflight -= amount
        return self.total - self.inflight

    def admit(self, now, amount):
        self.stamp(now)
        self.pending.append((now + self.tail, amount))
        self.total += amount
        self.inflight += amount


class DistinctReadPressure:
    """An upper bound on distinct admitted bytes, deduplicated within blocks.

    Only exact immutable *physical line identities* can repeat. Never
    subtract across blocks, because the queried interval may start part-way
    through a block. The first incomplete block and the current block keep
    their full byte bill. Different identities may alias; counting them twice
    only makes this capacity proof more conservative. No read transaction,
    inflight request, or physical backing-port service is removed.
    """

    BLOCK_EVENTS = 64

    def __init__(self):
        self.seen = {}
        self.prefix = [0]
        self.step = self.saved = 0

    def mark(self):
        """First complete block eligible for the next fill's query."""
        return len(self.prefix)-1+bool(self.step)

    def admit(self, identity, footprint):
        if identity is not None:
            previous = self.seen.get(identity, 0)
            # Same physical set, with two possibly different upper bounds:
            # retain the larger bound once, never assume a precise size.
            self.saved += min(previous, footprint)
            if footprint > previous:
                self.seen[identity] = footprint
        self.step += 1
        if self.step == self.BLOCK_EVENTS:
            self.prefix.append(self.prefix[-1]+self.saved)
            self.seen.clear()
            self.step = self.saved = 0

    def duplicates_since(self, mark):
        return self.prefix[-1]-self.prefix[mark] if mark < len(self.prefix) else 0


class ReadResidency:
    """A repeated load can use L2 only after a completed cold fill.

    Count all interfering traffic including outstanding requests. The capacity
    is the measured L2 plateau; this is a retention scenario, not a measured
    hit rate or a claim that a pending miss merges with another wave's miss.
    """
    def __init__(self, capacity, pressure=None):
        self.capacity = capacity
        self.fills = {}
        self.pressure = pressure
        self.pressure_marks = {} if pressure is not None else None
        self.deduplicated_checks = 0

    def covers(self, key, ready, admitted_bytes, request_bytes):
        if key is None or key not in self.fills:
            return False
        complete, position = self.fills[key]
        if complete > ready:
            return False
        interference = admitted_bytes - position + request_bytes
        if interference <= self.capacity:
            return True
        if self.pressure is not None:
            if interference-self.pressure.duplicates_since(self.pressure_marks[key]) <= self.capacity:
                self.deduplicated_checks += 1
                return True
        return False

    def forget(self, keys):
        for key in keys:
            self.fills.pop(key, None)
            if self.pressure_marks is not None:
                self.pressure_marks.pop(key, None)

    def admit(self, key, ready, position, raw, hot):
        if key is None:
            return
        previous = self.fills.get(key)
        if hot or previous is None or previous[0] <= ready:
            self.fills[key] = (ready if hot else ready + raw), position
            if self.pressure is not None:
                self.pressure_marks[key] = self.pressure.mark()


def common_line_key(wire):
    # A numerically equal representative packet may still be CTA private.
    # Test the actual event's scope even after identities are interned.
    return (wire.read_key if wire.read_key is not None and not wire.read_scope & ReadScope.CTA
            and wire.immutable_l2_bytes > 0 else None)


def common_line_budget(graphs, capacity):
    """Reserve the entire proven immutable set once, independent of recency.

    Covers only byte identities that are shared by every physical CTA. For
    all other device requests require a translated line-footprint bound; a
    byte charge, first-touch quota or one sampled address union is insufficient.
    Unknown writes, split bursts and unbound packet geometry disable the
    extra capacity certificate, not the existing chronological replay.
    """
    common = {}
    for graph in graphs:
        for wire in graph.values():
            key = common_line_key(wire)
            if key is not None:
                common[key] = max(common.get(key, 0), wire.immutable_l2_bytes)
            elif wire.l2_line_bound <= 0:
                return frozenset(), capacity
    total = sum(common.values())
    if not 0 < total < capacity:
        return frozenset(), capacity
    return frozenset(common), capacity - total
