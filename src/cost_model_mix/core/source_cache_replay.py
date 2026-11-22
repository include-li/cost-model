"""Qualified line residency in an acyclic TTGIR device trace.

The independent gfx936 probe only supports a completed full-line store prime.
An unresolved EXEC bit is not a write: same-predicate coverage is allowed
only when that predicate is the one required to issue the reload of the line.
"""
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from math import gcd
import re

from .memory import Region

LINE_BYTES = 64
_CACHE_CONTROL = re.compile(
    r'\b(?:volatile|isVolatile|is_volatile|cache|cacheModifier|evictionPolicy|evict_first|'
    r'evict_last|glc|slc|dlc|ca|cv|cg|cs|wt|wb)\b')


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

    def port(self, resource):
        if not self.port_bytes:
            return self
        amount = next((n for name, n in self.port_bytes if name == resource), 0)
        return Wire(amount, self.tail) if amount else None


def wire_kind(op, primitive):
    if _CACHE_CONTROL.search(op.text):
        return ''
    if op.opcode == 'hcug.buffer_load' and primitive == 'buffer_load_dword':
        return 'buffer_load'
    if op.opcode == 'hcug.buffer_store' and primitive == 'buffer_store_dwordx4':
        return 'buffer_store'
    if op.opcode == 'tt.load' and primitive in ('global_load_dword', 'global_load_dwordx2', 'global_load_dwordx4'):
        # The probe uses dword. Wider default forms can touch the same
        # retained lines; use their own VMEM issue/return costs, not dword's.
        return 'global_load'
    return ''


def _byte_masks(lo, width):
    first, last = lo // LINE_BYTES, (lo + width - 1) // LINE_BYTES
    for line in range(first, last + 1):
        base = LINE_BYTES * line
        start = max(0, lo - base)
        stop = min(LINE_BYTES, lo + width - base)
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
    full = (1 << LINE_BYTES) - 1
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
        grain = gcd(LINE_BYTES, max(1, alignment), *(abs(value) for _, value in terms))
        worst = [0] * len(misses)
        for phase in range(0, LINE_BYTES, grain):
            hot = _primed_lines(stores.get(terms, ()), phase)
            cold = defaultdict(set)
            for i, wave, lo, width, predicate in addresses:
                for line, _ in _byte_masks(lo + phase, width):
                    primed = hot.get(line, ())
                    if True not in primed and predicate not in primed:
                        cold[i].add((wave, line))
            for i, lines in cold.items():
                worst[i] = max(worst[i], LINE_BYTES * len(lines))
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
                if wire and wire.kind == 'buffer_store' and region.complete and wire.packets and not work.device_packets:
                    work = replace(work, wire=replace(wire, tag=index))
                    producers[region.storage] = work.wire
        if (work.reads and not work.writes and isinstance(region, Region) and region.complete and
                wire and wire.kind == 'global_load' and region.storage in producers):
            writer = producers[region.storage]
            cold = cold_bytes(wire.packets, writer.packets, gcd(wire.alignment, writer.alignment))
            if cold is not None:
                updated = mark(wire, writer, sum(cold))
                packets = work.device_packets
                if len(packets) == len(cold) + 1 and all(p.wire is not None for p in packets[:-1]):
                    packets = tuple(replace(p, wire=mark(p.wire, writer, amount))
                                    for p, amount in zip(packets, cold)) + packets[-1:]
                if updated.hot_bytes or any(p.wire and p.wire.hot_bytes for p in packets):
                    found = True
                    work = replace(work, wire=updated, device_packets=packets)
        out.append(work)
    return out, found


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
