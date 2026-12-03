"""Persistent predecessor rows for the CTA clock graph.

An LDS publication can leave thousands of weighted predecessors in the
control clock. Until the next gate, many instructions merge that same
clock with a few SSA or issue edges. Store unchanged ranges of blocks
once, even when the rest of a row changes. The entries still denote the
original origin and offset. Shift applies floating-point addition to
each stored offset before it is used by the ready calendar.
"""
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import groupby
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .clock_compaction import DeferredJoins


BLOCK_BITS = 5
BLOCK_SIZE = 1 << BLOCK_BITS
RANGE_BLOCK_BITS = 3
RANGE_BITS = BLOCK_BITS + RANGE_BLOCK_BITS
_WIDE_ROW = 96
_CACHE_LIMIT = 1 << 17
_CONTRACTION_CACHE_EDGES = 1 << 17


@dataclass(frozen=True, eq=False, slots=True)
class ClockBlock:
    index: int
    entries: tuple
    origins: int
    shift_source: 'ClockBlock | None' = field(default=None, repr=False)

    def __reduce__(self):
        # Only the realized weights belong in the replay cache key.
        return ClockBlock, (self.index, self.entries, self.origins)


def block_origins(index, mask):
    """Yield the original event IDs in a predecessor range."""
    base = index << BLOCK_BITS
    while mask:
        bit = mask & -mask
        yield base + bit.bit_length() - 1
        mask ^= bit


@dataclass(frozen=True, eq=False, slots=True)
class ClockRange:
    index: int
    blocks: tuple
    size: int
    shift_source: 'ClockRange | None' = field(default=None, repr=False)

    def __reduce__(self):
        return ClockRange, (self.index, self.blocks, self.size)


@dataclass(frozen=True, eq=False, slots=True)
class ClockRow(Mapping):
    ranges: tuple
    size: int

    def iter_blocks(self):
        return (block for region in self.ranges for block in region.blocks)

    def __len__(self):
        return self.size

    def __iter__(self):
        return (origin for origin, _ in self.items())

    def items(self):
        return (item for block in self.iter_blocks() for item in block.entries)

    def values(self):
        return (lag for _, lag in self.items())

    def __getitem__(self, origin):
        index = origin >> BLOCK_BITS
        band = origin >> RANGE_BITS
        for region in self.ranges:
            if region.index > band:
                break
            if region.index == band:
                for block in region.blocks:
                    if block.index == index:
                        for key, lag in block.entries:
                            if key == origin:
                                return lag
                        break
                    if block.index > index:
                        break
                break
        raise KeyError(origin)


def _merge_by_index(left, right, merge_equal):
    merged = []
    i = j = 0
    while i < len(left) and j < len(right):
        a, b = left[i], right[j]
        if a.index < b.index:
            merged.append(a)
            i += 1
        elif b.index < a.index:
            merged.append(b)
            j += 1
        else:
            merged.append(a if a is b else merge_equal(a, b))
            i += 1
            j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return tuple(merged)


class ClockRows:
    """Build immutable wide rows. Narrow clocks remain ordinary maps."""
    def __init__(self):
        self.blocks = {}
        self.shifts = {}
        self.ranges = {}
        self.range_shifts = {}
        self.contraction_parents = None
        self.contracted_ranges = {}
        self.contracted_edges = 0

    def block(self, index, entries, origins=None, *, shift_source=None):
        block = self.blocks.get(entries)
        if block is None:
            if origins is None:
                origins = sum(1 << (origin % BLOCK_SIZE) for origin, _ in entries)
            block = ClockBlock(index, entries, origins, shift_source)
            if len(self.blocks) < _CACHE_LIMIT:
                self.blocks[entries] = block
        return block

    def _range(self, index, blocks, *, shift_source=None):
        region = self.ranges.get(blocks)
        if region is None:
            region = ClockRange(index, blocks, sum(len(block.entries) for block in blocks), shift_source)
            if len(self.ranges) < _CACHE_LIMIT:
                self.ranges[blocks] = region
        return region

    def _row(self, blocks):
        regions = tuple(self._range(index, tuple(group)) for index, group in
                        groupby(blocks, key=lambda block: block.index >> RANGE_BLOCK_BITS))
        return ClockRow(regions, sum(region.size for region in regions))

    def pack(self, clock):
        return self._row(self.block(index, tuple(entries)) for index, entries in
                         groupby(sorted(clock.items()), key=lambda item: item[0] >> BLOCK_BITS))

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
        regions = _merge_by_index(left.ranges, right.ranges, self._merge_ranges)
        return ClockRow(regions, sum(region.size for region in regions))

    def _merge_ranges(self, first, second):
        blocks = _merge_by_index(first.blocks, second.blocks, self.merge_blocks)
        if blocks == first.blocks:
            return first
        if blocks == second.blocks:
            return second
        return self._range(first.index, blocks)

    def merge_blocks(self, first, second):
        if first is None or first is second:
            return second
        entries = dict(first.entries)
        for origin, lag in second.entries:
            if lag > entries.get(origin, -math.inf):
                entries[origin] = lag
        return self.block(first.index, tuple(sorted(entries.items())), first.origins | second.origins)

    def _shift_block(self, block, amount):
        key = block, amount
        shifted = self.shifts.get(key)
        if shifted is None:
            shifted = self.block(block.index, tuple((origin, lag + amount) for origin, lag in block.entries),
                                 block.origins, shift_source=block.shift_source or block)
            if len(self.shifts) < _CACHE_LIMIT:
                self.shifts[key] = shifted
        return shifted

    def shift(self, clock, amount):
        if not isinstance(clock, ClockRow):
            return {origin: lag + amount for origin, lag in clock.items()}
        regions = []
        for region in clock.ranges:
            key = region, amount
            shifted = self.range_shifts.get(key)
            if shifted is None:
                blocks = tuple(self._shift_block(block, amount) for block in region.blocks)
                shifted = self._range(region.index, blocks, shift_source=region.shift_source or region)
                if len(self.range_shifts) < _CACHE_LIMIT:
                    self.range_shifts[key] = shifted
            regions.append(shifted)
        return ClockRow(tuple(regions), len(clock))

    def contract(self, row, removed, masks):
        """Bind earlier eliminated clocks once, at the row's only visit."""
        if isinstance(row, ClockRow):
            return self._contract_wide(row, removed, masks)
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
        blocks = {block.index: block for block in self.pack(narrow).iter_blocks()}
        self._merge_substitutions(blocks, substitutions)
        return self._row(blocks[index] for index in sorted(blocks))

    def _merge_substitutions(self, blocks, substitutions):
        for parents, elapsed in substitutions:
            shifted = self.shift(parents, elapsed)
            if not isinstance(shifted, ClockRow):
                shifted = self.pack(shifted)
            for block in shifted.iter_blocks():
                blocks[block.index] = self.merge_blocks(blocks.get(block.index), block)

    def _contract_range(self, region, omissions, removed):
        key = region, omissions
        cached = self.contracted_ranges.get(key)
        if cached is not None:
            return cached
        kept, substitutions = [], []
        for block, omitted in zip(region.blocks, omissions, strict=True):
            if not omitted:
                kept.append(block)
                continue
            entries = []
            for origin, lag in block.entries:
                if omitted & (1 << (origin % BLOCK_SIZE)):
                    substitutions.append((removed[origin], lag))
                else:
                    entries.append((origin, lag))
            if entries:
                kept.append(self.block(block.index, tuple(entries), block.origins ^ omitted))
        expanded = {}
        self._merge_substitutions(expanded, substitutions)
        direct = self._range(region.index, tuple(kept)) if kept else None
        result = direct, self._row(expanded[index] for index in sorted(expanded))
        edges = (direct.size if direct is not None else 0) + len(result[1])
        if self.contracted_edges + max(1, edges) <= _CONTRACTION_CACHE_EDGES:
            self.contracted_ranges[key] = result
            self.contracted_edges += max(1, edges)
        return result

    def _contract_wide(self, row, removed, masks):
        # A compact_clock_events pass visits events in topological order.
        # Earlier parents keep their exact shifted clocks for the whole pass.
        if removed is not self.contraction_parents:
            self.contracted_ranges.clear()
            self.contracted_edges = 0
            self.contraction_parents = removed
        if not any(block.origins & masks[block.index] for block in row.iter_blocks()):
            return row
        direct = {}
        expansions = []
        for region in row.ranges:
            omissions = tuple(block.origins & masks[block.index] for block in region.blocks)
            if not any(omissions):
                direct[region.index] = region
                continue
            kept, expanded = self._contract_range(region, omissions, removed)
            if kept is not None:
                direct[region.index] = kept
            expansions.append(expanded)
        # As in the narrow path, all original weights precede substituted
        # weights. This also preserves the tie rule on identical lags.
        for expanded in expansions:
            for region in expanded.ranges:
                prior = direct.get(region.index)
                direct[region.index] = region if prior is None else self._merge_ranges(prior, region)
        regions = tuple(direct[index] for index in sorted(direct))
        return ClockRow(regions, sum(region.size for region in regions))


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
    if isinstance(row, ClockRow) and not any(block.origins & masks[block.index] for block in row.iter_blocks()):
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
                for block in row.iter_blocks():
                    if block.origins & needed.get(block.index, 0) and block not in seen:
                        seen.add(block)
                        record(block.entries)
            else:
                record(row.items())
        return {active: least[self.ids[active]] for active in sources}

    def serial_lag_bound(self, *, limit=None):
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
                for block in row.iter_blocks():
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
            if limit is not None and total > limit:
                return None
        return total
