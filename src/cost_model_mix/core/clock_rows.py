"""Persistent predecessor rows for the CTA clock graph.

An LDS publication can leave thousands of weighted predecessors in the
control clock. Until the next gate, many instructions merge that same
clock with a few SSA or issue edges. Store an unchanged range once, even
when the rest of a row changes. The entries still denote the original
origin and offset. In particular shift applies floating-point addition
to each stored offset, before the offset is used by the ready calendar.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import groupby
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .clock_compaction import DeferredJoins


BLOCK_BITS = 5
BLOCK_SIZE = 1 << BLOCK_BITS
_WIDE_ROW = 96
_CACHE_LIMIT = 1 << 17


@dataclass(frozen=True, eq=False, slots=True)
class ClockBlock:
    index: int
    entries: tuple
    origins: int


def block_origins(index, mask):
    """Yield the original event IDs in a predecessor range."""
    base = index << BLOCK_BITS
    while mask:
        bit = mask & -mask
        yield base + bit.bit_length() - 1
        mask ^= bit


@dataclass(frozen=True, eq=False, slots=True)
class ClockRow(Mapping):
    blocks: tuple
    size: int

    def __len__(self):
        return self.size

    def __iter__(self):
        return (origin for origin, _ in self.items())

    def items(self):
        return (item for block in self.blocks for item in block.entries)

    def values(self):
        return (lag for _, lag in self.items())

    def __getitem__(self, origin):
        index = origin >> BLOCK_BITS
        for block in self.blocks:
            if block.index == index:
                for key, lag in block.entries:
                    if key == origin:
                        return lag
                break
            if block.index > index:
                break
        raise KeyError(origin)


class ClockRows:
    """Build immutable wide rows. Narrow clocks remain ordinary maps."""
    def __init__(self):
        self.blocks = {}
        self.shifts = {}

    def block(self, index, entries, origins=None):
        block = self.blocks.get(entries)
        if block is None:
            if origins is None:
                origins = sum(1 << (origin % BLOCK_SIZE) for origin, _ in entries)
            block = ClockBlock(index, entries, origins)
            if len(self.blocks) < _CACHE_LIMIT:
                self.blocks[entries] = block
        return block

    def pack(self, clock):
        blocks = tuple(self.block(index, tuple(entries)) for index, entries in
                       groupby(sorted(clock.items()), key=lambda item: item[0] >> BLOCK_BITS))
        return ClockRow(blocks, len(clock))

    def widen(self, clock):
        return self.pack(clock) if len(clock) >= _WIDE_ROW else clock

    def join(self, *clocks):
        narrow = {}
        wide = []
        for clock in clocks:
            if isinstance(clock, ClockRow):
                wide.append(clock)
            else:
                for origin, lag in clock.items():
                    narrow[origin] = max(narrow.get(origin, -math.inf), lag)
        if not wide:
            return self.widen(narrow)
        result = wide[0]
        for other in wide[1:]:
            result = self.merge(result, other)
        return self.merge(result, self.pack(narrow)) if narrow else result

    def merge(self, left, right):
        if left is right or not right:
            return left
        if not left:
            return right
        a, b = left.blocks, right.blocks
        result = []
        i = j = 0
        while i < len(a) and j < len(b):
            first, second = a[i], b[j]
            if first.index < second.index:
                result.append(first)
                i += 1
            elif second.index < first.index:
                result.append(second)
                j += 1
            else:
                result.append(self.merge_blocks(first, second))
                i += 1
                j += 1
        result.extend(a[i:])
        result.extend(b[j:])
        return ClockRow(tuple(result), sum(len(block.entries) for block in result))

    def merge_blocks(self, first, second):
        if first is None or first is second:
            return second
        entries = dict(first.entries)
        for origin, lag in second.entries:
            if lag > entries.get(origin, -math.inf):
                entries[origin] = lag
        return self.block(first.index, tuple(sorted(entries.items())), first.origins | second.origins)

    def shift(self, clock, amount):
        if not isinstance(clock, ClockRow):
            return {origin: lag + amount for origin, lag in clock.items()}
        shifted = []
        for block in clock.blocks:
            key = block, amount
            new = self.shifts.get(key)
            if new is None:
                new = self.block(block.index, tuple((origin, lag + amount) for origin, lag in block.entries),
                                 block.origins)
                if len(self.shifts) < _CACHE_LIMIT:
                    self.shifts[key] = new
            shifted.append(new)
        return ClockRow(tuple(shifted), len(clock))

    def contract(self, row, removed, masks):
        """Bind earlier eliminated clocks once, at the row's only visit."""
        substitutions = []
        if isinstance(row, ClockRow):
            if not any(block.origins & masks[block.index] for block in row.blocks):
                return row
            blocks = {}
            for block in row.blocks:
                omitted = block.origins & masks[block.index]
                if not omitted:
                    blocks[block.index] = block
                    continue
                entries = []
                for origin, lag in block.entries:
                    if removed[origin] is None:
                        entries.append((origin, lag))
                    else:
                        substitutions.append((removed[origin], lag))
                if entries:
                    blocks[block.index] = self.block(block.index, tuple(entries), block.origins ^ omitted)
        else:
            substitutions = [(removed[origin], lag) for origin, lag in row.items() if removed[origin] is not None]
            if not substitutions:
                return row
            narrow = {origin: lag for origin, lag in row.items() if removed[origin] is None}
            if not any(isinstance(parents, ClockRow) for parents, _ in substitutions):
                for parents, elapsed in substitutions:
                    for origin, lag in parents.items():
                        distance = lag + elapsed
                        if distance > narrow.get(origin, -math.inf):
                            narrow[origin] = distance
                return self.widen(narrow)
            blocks = {block.index: block for block in self.pack(narrow).blocks}
        for parents, elapsed in substitutions:
            shifted = self.shift(parents, elapsed)
            if not isinstance(shifted, ClockRow):
                shifted = self.pack(shifted)
            for block in shifted.blocks:
                blocks[block.index] = self.merge_blocks(blocks.get(block.index), block)
        result = tuple(blocks[index] for index in sorted(blocks))
        return ClockRow(result, sum(len(block.entries) for block in result))


def successor_links(rows, indices=None):
    uses = [[] for _ in rows]
    for child, row in enumerate(rows):
        for parent, lag in row.items():
            uses[parent if indices is None else indices[parent]].append((child, lag))
    return uses


def active_indices(ids, original_count):
    indices = [None] * original_count
    for active, origin in enumerate(ids):
        indices[origin] = active
    return tuple(indices)


def contraction_cost(predecessors, readers):
    operations = predecessors * readers
    degree = predecessors + readers
    return operations + degree if operations <= degree else None


def contract_dense_row(row, removed, masks, remaining_readers):
    """Accumulate a very wide row in one scratch map before sharing blocks."""
    if isinstance(row, ClockRow) and not any(block.origins & masks[block.index] for block in row.blocks):
        return row
    entries = {}
    substitutions = []
    for origin, lag in row.items():
        parents = removed[origin]
        if parents is None:
            entries[origin] = lag
        else:
            substitutions.append((parents, lag))
            # Every raw reader is visited once. Expanded parent maps need
            # only live until their final substitution in this pass.
            remaining_readers[origin] -= 1
            if not remaining_readers[origin]:
                removed[origin] = None
    if not substitutions:
        return row
    for parents, elapsed in substitutions:
        for parent, lag in parents.items():
            distance = lag + elapsed
            if distance > entries.get(parent, -math.inf):
                entries[parent] = distance
    return entries


@dataclass(frozen=True)
class ClockInputs:
    """Logical incoming edges. Share blocks through binding and compilation."""
    rows: tuple
    ids: tuple
    indices: tuple
    deferred: 'DeferredJoins | None' = None

    def __len__(self):
        return len(self.rows)

    def lag_minima(self, sources):
        if self.deferred is not None:
            return self.deferred.lag_minima(self, sources)
        least = {self.ids[active]: math.inf for active in sources}
        seen = set()
        needed = {}
        for origin in least:
            index = origin >> BLOCK_BITS
            needed[index] = needed.get(index, 0) | (1 << (origin % BLOCK_SIZE))

        def record(entries):
            for origin, lag in entries:
                if origin in least:
                    least[origin] = min(least[origin], lag)

        for row in self.rows:
            if isinstance(row, ClockRow):
                for block in row.blocks:
                    if block.origins & needed.get(block.index, 0) and block not in seen:
                        seen.add(block)
                        record(block.entries)
            else:
                record(row.items())
        return {active: least[self.ids[active]] for active in sources}

    def serial_lag_bound(self):
        bounds = {}
        total = 0

        def bound(entries):
            largest = 0
            for _, lag in entries:
                if lag < 0 or not math.isfinite(lag):
                    return None
                largest = max(largest, math.ceil(lag))
            return largest

        for row in self.rows:
            if isinstance(row, ClockRow):
                maximum = 0
                for block in row.blocks:
                    if block not in bounds:
                        bounds[block] = bound(block.entries)
                    value = bounds[block]
                    if value is None:
                        return None
                    maximum = max(maximum, value)
            else:
                maximum = bound(row.items())
                if maximum is None:
                    return None
            total += maximum
        return total
