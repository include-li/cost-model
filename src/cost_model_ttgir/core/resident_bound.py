"""Bound the same cold CU calendar without evaluating each CTA copy."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import math

from .clock_rows import ClockRow, block_origins


# Use rounded-up fixed-point values only for the bound. The score still
# uses the original float clocks. Two terms up to this limit add exactly
# in binary64, in units of 1 / _SCALE ticks.
_SCALE = 1024
_CLOCK_LIMIT = (1 << 51) - 1
_MAX_CLOCK = _CLOCK_LIMIT / _SCALE
_ORDER_BITS = (64 << 20) * 8


def _ticks(value):
    return math.ceil(value * _SCALE) if 0 <= value <= _MAX_CLOCK else None


def _reservation_rows(events):
    rows = []
    for _, ports in events:
        amounts = tuple((port, _ticks(amount)) for port, amount in ports)
        if any(amount is None for _, amount in amounts) or len(dict(amounts)) != len(amounts):
            return None
        rows.append(amounts)
    return rows


def _span_with_own_port_order(events, reservations, limit):
    ready = []
    previous_end = {}
    block_spans = {}
    range_spans = {}

    def inherited(entries):
        latest = 0
        for origin, lag in entries:
            amount = _ticks(lag)
            if not 0 <= origin < len(ready) or amount is None:
                return None
            latest = max(latest, ready[origin] + amount)
        return latest

    def bind_range(region):
        latest = 0
        for block in region.blocks:
            if block not in block_spans:
                span = inherited(block.entries)
                if span is None:
                    return None
                block_spans[block] = span
            latest = max(latest, block_spans[block])
        return latest

    for (row, _), ports in zip(events, reservations):
        if isinstance(row, ClockRow):
            start = 0
            for region in row.ranges:
                if region not in range_spans:
                    span = bind_range(region)
                    if span is None:
                        return False
                    range_spans[region] = span
                start = max(start, range_spans[region])
        else:
            start = inherited(row.items())
            if start is None:
                return False
        for port, _ in ports:
            start = max(start, previous_end.get(port, 0))
        if start > limit:
            return False
        for port, amount in ports:
            end = start + amount
            if end > limit:
                return False
            previous_end[port] = end
        ready.append(start)
    return True


def _certify_port_order(events, reservations):
    # Only service events are queried. Pure clock joins inherit the bits
    # without introducing another one. A shared weighted row can also
    # reuse ancestry of its unweighted predecessor set.
    physical = sum(bool(row) for row in reservations)
    if len(events) * physical > _ORDER_BITS:
        return False
    ancestors = []
    last = {}
    block_ancestors = {}
    stamp = 1

    # Range entries can be as wide as the port-order proof itself.
    @lru_cache(maxsize=min(1 << 15, _ORDER_BITS // max(1, 8 * physical)))
    def bind_range(region):
        inherited = 0
        for block in region.blocks:
            shape = block.index, block.origins
            if shape not in block_ancestors:
                bits = 0
                for parent in block_origins(*shape):
                    bits |= ancestors[parent]
                block_ancestors[shape] = bits
            inherited |= block_ancestors[shape]
        return inherited

    for (row, _), ports in zip(events, reservations):
        inherited = 0
        if isinstance(row, ClockRow):
            for region in row.ranges:
                inherited |= bind_range(region)
        else:
            for parent in row:
                inherited |= ancestors[parent]
        if ports:
            for port, _ in ports:
                before = last.get(port)
                if before is not None and not inherited & before:
                    return False
                last[port] = stamp
            inherited |= stamp
            stamp <<= 1
        ancestors.append(inherited)
    return True


def cu_resident_is_bounded(timelines, launch_classes, placement, ceiling):
    """Prove the original cold replay fits the ceiling without building it.

    This requires the initial slot assignment to be the entire launch.
    An event can account for its own preceding port reservation as
    another dependency when that reservation is a certified ancestor.
    A critical chain then stays in one CTA apart from delays covered by
    other CTAs' busy intervals on intersecting ports. Those intervals
    charge once along the chain. Coadmitted ports have the same start,
    so the longest intersecting reservation covers them.

    The raw lag path bounds the compacted path even across rounded
    substitutions. Rounding up the reservation endpoints also bounds
    the length of each busy interval. At a first clock beyond the
    ceiling, the prior stamp and the new weight are still within the
    representable range used by the proof.
    """
    if not launch_classes or not ceiling >= 0:
        return False
    limit = math.floor(min(ceiling, _MAX_CLOCK) * _SCALE)
    counts = Counter((kind, placement.slot_offset(slot) if placement else 0)
                     for slot, kind in enumerate(launch_classes))
    reservations = {}
    rotations = {}
    for kind, offset in counts:
        if kind not in reservations:
            rows = _reservation_rows(timelines[kind].events)
            if rows is None:
                return False
            reservations[kind] = rows
        ports = {port for row in reservations[kind] for port, _ in row}
        rotation = {p: placement.rotate_port(p, offset) if placement else p for p in ports}
        if len(set(rotation.values())) != len(ports):
            return False
        rotations[kind, offset] = rotation

    available = {}
    for scope, rotation in rotations.items():
        ports = set(rotation.values())
        headroom = limit
        for other, n in counts.items():
            interfering = n - int(other == scope)
            if not interfering:
                continue
            overlap = {port for port, physical in rotations[other].items() if physical in ports}
            if overlap:
                busy = sum(max((amount for port, amount in row if port in overlap), default=0)
                           for row in reservations[other[0]])
                headroom -= interfering * busy
                if headroom < 0:
                    return False
        kind = scope[0]
        available[kind] = min(available.get(kind, limit), headroom)

    # Assume port order for the cheap numeric rejection, then verify
    # causality only in launches whose bound can affect the decision.
    return all(_span_with_own_port_order(timelines[kind].events, reservations[kind], headroom)
               for kind, headroom in available.items()) and all(
        _certify_port_order(timelines[kind].events, reservations[kind]) for kind in available)



def _slack_ticks(value):
    rounded = _ticks(value)
    # Allow for binary64 endpoint rounding and max-plus contraction of
    # several raw edges. Positive clocks are inside the fixed-point proof
    # range; adding zero to an existing clock needs no allowance.
    return None if rounded is None else rounded + (2 if rounded else 0)


def _idle_path_bound(events, limit):
    paths = []
    by_block = {}

    def inherit(edges):
        result = 0
        for parent, lag in edges:
            amount = _slack_ticks(lag)
            if amount is None or not 0 <= parent < len(paths):
                return None
            result = max(result, paths[parent] + amount)
        return result

    upper = 0
    for row, _ in events:
        if isinstance(row, ClockRow):
            path = 0
            for block in row.iter_blocks():
                span = by_block.get(block)
                if span is None:
                    span = inherit(block.entries)
                    if span is None:
                        return None
                    by_block[block] = span
                path = max(path, span)
        else:
            path = inherit(row.items())
            if path is None:
                return None
        if path > limit:
            return None
        upper = max(upper, path)
        paths.append(path)
    return upper


@dataclass(frozen=True, slots=True)
class RefillEnvelope:
    busy: tuple[int, ...]
    paths: tuple[int, ...]

    def port_work(self, counts):
        return sum(n * work for n, work in zip(counts, self.busy))

    def idle(self, counts, resident):
        tail = max((span for n, span in zip(counts, self.paths) if n), default=0)
        if sum(counts) <= resident:
            return tail
        occupied = sum(n * span for n, span in zip(counts, self.paths))
        return (occupied + (resident - 1) * tail + resident - 1) // resident

    def remaining(self, counts, resident):
        return self.port_work(counts) + self.idle(counts, resident)

    def consume_table(self, graphs, counts):
        """Bind raw port budgets to preserved physical event reservations.

        Zero-clock contraction and SIMD rotation are not a second budget.
        If anything changed the per-CTA total, do not decrement the raw
        certificate from this graph.
        """
        rows = []
        for graph, n, total in zip(graphs, counts, self.busy):
            if not n:
                rows.append(())
                continue
            row = tuple(reservation_bound(ports) for ports in graph[2])
            if any(amount is None for amount in row) or sum(row) != total:
                return None
            rows.append(row)
        return tuple(rows)

    def bounds_at_retirement(self, counts, resident, now, ports_end, ceiling, *, unissued=None):
        # Already committed reservations can extend over the retirement
        # event. Account for their whole remaining union separately from
        # the work that has not yet been admitted.
        origin = _slack_ticks(now)
        held = _slack_ticks(max(0., ports_end - now))
        busy = self.port_work(counts) if unissued is None else unissued
        return (origin is not None and held is not None and busy >= 0
                and origin + held + busy + self.idle(counts, resident) <= _limit(ceiling))


def _limit(ceiling):
    return math.floor(min(ceiling, _MAX_CLOCK) * _SCALE)


def reservation_bound(ports):
    longest = 0
    for _, duration in ports:
        amount = _slack_ticks(duration)
        if amount is None:
            return None
        if amount > longest:
            longest = amount
    return longest


def refill_envelope(timelines, counts, ceiling):
    if not ceiling >= 0:
        return None
    limit = _limit(ceiling)
    busy, paths = [], []
    for timeline, n in zip(timelines, counts):
        work = 0
        for _, ports in timeline.events if n else ():
            duration = reservation_bound(ports)
            if duration is None:
                return None
            work += duration
            if work > limit:
                return None
        path = _idle_path_bound(timeline.events, limit) if n else 0
        if path is None:
            return None
        busy.append(work)
        paths.append(path)
    return RefillEnvelope(tuple(busy), tuple(paths))


def cu_refill_is_bounded(timelines, batches, resident, ceiling, *, envelope=None):
    """Bound the refill calendar by busy port time plus unhidden delay.

    Delete intervals in which any physical port is busy. In the remaining
    time, a resident CTA cannot wait for a port: its clock can advance only
    along a producer edge. Its total share of such idle time is bounded by
    the longest path in its raw readiness graph. As long as there are new
    CTAs to launch, every idle tick is charged to all resident slots. The
    tail after the last admission costs at least one slot and fits within
    one CTA path. All simultaneous ports of an event share a start, so its
    contribution to the busy union is bounded by the longest reservation.

    This certifies the existing refill replay; it neither assumes gangs
    retire together nor changes the score when the proof fails.
    """
    if resident <= 0 or not ceiling >= 0 or not batches:
        return False
    if envelope is None:
        counts = [sum(row[i] * repeat for row, repeat in batches) for i in range(len(timelines))]
        envelope = refill_envelope(timelines, counts, ceiling)
    return (envelope is not None and
            sum(repeat * envelope.remaining(row, resident) for row, repeat in batches) <= _limit(ceiling))
