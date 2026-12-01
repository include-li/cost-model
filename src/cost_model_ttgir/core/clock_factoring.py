"""Share exact weighted predecessor sets in a ready-clock program.

An event observes the maximum of the launch clock and its completed weighted
predecessors. Several consumers can observe the same partial maximum. Give
that set one internal clock and route its result with zero delay. The original
predecessor additions still happen once, unmodified; no lags are reassociated.
The internal join publishes only after all of its predecessors have resolved.
Consequently each original event still becomes visible on completion of the
same last predecessor, with the same ready time and original tie-break ID.

This is an execution representation, not a Timeline graph rewrite. In
particular the device's request/return proof and the model's replay budgets
continue to use the original graph.
"""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import chain, groupby
import math
from operator import itemgetter
from .clock_rows import BLOCK_BITS, BLOCK_SIZE, RANGE_BITS, RANGE_BLOCK_BITS, ClockRow, block_origins


# Reused dense rows amortize compilation; sparse graphs should not pay for
# another representation. These limits affect work, not scheduling or score.
_MIN_EDGES = 4096
_DOMINANCE_MIN_EDGES = 4_000_000
_FRONTIER_CACHE_SIZE = 1 << 15
_PULL_MIN_EDGES = 4_000_000
_PULL_MAX_BLOCKS = 1 << 20


def _kept_positions(entries, origins):
    return tuple(index for index, (origin, _) in enumerate(entries) if origin in origins)


def _select_positions(entries, positions):
    return entries if len(positions) == len(entries) else tuple(entries[index] for index in positions)


class MonotoneClocks:
    """Prove timestamp order along nonnegative links in an origin range.

    A device request can report a clock earlier than its actual admission.
    Its incoming links cannot establish timestamp order. After that cut,
    an ordinary descendant can still inherit order from the request itself.
    """
    def __init__(self, inputs, services, device_port, *, range_bits=BLOCK_BITS, cut_events=None):
        range_mask = (1 << range_bits) - 1
        bands = range_bits - BLOCK_BITS
        ancestors = [0] * len(inputs.indices)

        def nearby_blocks(row, band):
            for region in reversed(row.ranges):
                for block in reversed(region.blocks):
                    if block.index >> bands < band:
                        return
                    yield from block.entries

        if cut_events is None:
            # Callers that lack the bound request routes must allow for a
            # backwards stamp at every device resource.
            cut_events = {i for i, ports in enumerate(services) if any(device_port(port) for port, _ in ports)}
        for active, (origin, row) in enumerate(zip(inputs.ids, inputs.rows)):
            if active in cut_events:
                continue
            band = origin >> range_bits
            # Increasing IDs make every range convex. A path between
            # two IDs in the range cannot visit a different range.
            entries = nearby_blocks(row, band) if isinstance(row, ClockRow) else row.items()
            history = 0
            for parent, lag in entries:
                if parent >> range_bits == band and lag >= 0 and math.isfinite(lag):
                    history |= ancestors[parent] | (1 << (parent & range_mask))
            ancestors[origin] = history
        self.ancestors = ancestors
        self.range_mask = range_mask
        self.orders = {}
        self.shift_frontiers = {}

    def prune(self, block):
        shape = block.index, block.origins
        mask = block.origins << ((block.index * BLOCK_SIZE) & self.range_mask)
        if shape not in self.orders:
            self.orders[shape] = any(self.ancestors[parent] & mask for parent in block_origins(*shape))
        if not self.orders[shape]:
            return block.entries
        source = block.shift_source
        if source is None:
            return self._prune(block.entries, mask)
        # A shift can turn a strict inequality into a tie. The old
        # frontier still contains every term needed by the new clock.
        if source not in self.shift_frontiers:
            kept = {origin for origin, _ in self._prune(source.entries, mask)}
            self.shift_frontiers[source] = _kept_positions(source.entries, kept)
        return _select_positions(block.entries, self.shift_frontiers[source])

    def prune_range(self, entries):
        mask = sum(1 << (origin & self.range_mask) for origin, _ in entries)
        if not any(self.ancestors[origin] & mask for origin, _ in entries):
            return entries
        return self._prune(entries, mask)

    def _prune(self, entries, left):
        # A causal descendant with no smaller lag dominates both the
        # readiness value and publication of an earlier predecessor.
        # No path lengths are added or regrouped in this proof.
        retained = []
        for origin, lag in sorted(reversed(entries), key=itemgetter(1), reverse=True):
            bit = 1 << (origin & self.range_mask)
            if left & bit:
                retained.append((origin, lag))
                left &= ~(bit | self.ancestors[origin])
                if not left:
                    break
        return tuple(sorted(retained))


class SharedMaxima:
    def __init__(self, visible_count):
        self.visible_count = visible_count  # Includes original pure clocks.
        self.table = {}
        self.parents = []
        self.shifted = {}
        self.variants = {}
        self.emitted_actions = {}

    def intern(self, edges):
        edges = tuple(edges)
        if len(edges) == 1:
            return edges[0]
        ordinal = self.table.get(edges)
        if ordinal is None:
            ordinal = self.table[edges] = len(self.parents)
            self.parents.append(edges)
        return self.visible_count + ordinal, 0.

    def shifted_variant(self, notification, basis, lags, spread):
        key = basis, lags
        ordinal = self.variants.get(key)
        if ordinal is None:
            ordinal = self.variants[key] = len(self.parents)
            self.parents.append((notification,))
            self.shifted[ordinal] = ShiftedVariant(basis, lags, spread)
        return self.visible_count + ordinal, 0.

    def row(self, edges):
        """Group ordered origins by stable ranges, then share ranges of ranges.

        Fixed source-ID boundaries handle partially overlapping rows: insert
        or remove one input without shifting every other block in the row.
        """
        if len(edges) < 2:
            return edges
        chunks = [(block, self.intern(group)) for block, group in
                  groupby(edges, key=lambda pair: pair[0] >> BLOCK_BITS)]
        return self.group(chunks)

    def group(self, chunks):
        while len(chunks) > 1:
            chunks = [(block, self.intern(edge for _, edge in group)) for block, group in
                      groupby(chunks, key=lambda pair: pair[0] >> RANGE_BLOCK_BITS)]
        return (chunks[0][1],)

    def emit(self, rows, original_edges, *, allow_direct=False):
        """Inline single-reader maxima; only repeated work gets a latch."""
        base = self.visible_count
        refs = [0] * len(self.parents)
        total = 0
        for relation in (rows, self.parents):
            for edges in relation:
                total += len(edges)
                for parent, _ in edges:
                    if parent >= base:
                        refs[parent - base] += 1
        dense_ids = {}
        for index, count in enumerate(refs):
            if count > 1 or index in self.shifted:
                dense_ids[index] = base + len(dense_ids)
        if not dense_ids and not allow_direct:
            return None
        # Every constructed group reaches a row. Inlining a group keeps
        # its already-counted predecessors and removes its one reference.
        total -= sum(n == 1 and i not in self.shifted for i, n in enumerate(refs))
        if 8 * total >= 7 * original_edges:
            return None
        uses = [[] for _ in range(base + len(dense_ids))]
        indegrees = [0] * len(uses)

        def attach(edges, target):
            for parent, lag in edges:
                if parent < base:
                    uses[parent].append((target, lag))
                    indegrees[target] += 1
                elif (id_ := dense_ids.get(parent - base)) is not None:
                    uses[id_].append((target, lag))
                    indegrees[target] += 1
                else:
                    # Group-to-consumer edges are always zero; flattening
                    # an unused intermediate never changes an addition.
                    attach(self.parents[parent - base], target)

        for target, edges in enumerate(rows):
            attach(edges, target)
        for index, target in dense_ids.items():
            attach(self.parents[index], target)
        self.emitted_actions = {dense_ids[index]: variant for index, variant in self.shifted.items()}
        return uses, indegrees


def factor_clock_links(uses, indegrees):
    """Return the execution graph, or None for small/noncanonical inputs."""
    edge_count = sum(indegrees)
    if edge_count < _MIN_EDGES or edge_count <= 2 * len(uses):
        return None
    incoming = [[] for _ in uses]
    for source, children in enumerate(uses):
        for target, lag in children:
            if target <= source or not math.isfinite(lag):
                return None
            incoming[target].append((source, lag))
    if any(len(edges) != required for edges, required in zip(incoming, indegrees)):
        return None
    shared = SharedMaxima(len(uses))
    rows = [shared.row(edges) for edges in incoming]
    return shared.emit(rows, edge_count)


@dataclass(frozen=True)
class PullClockBlock:
    entries: tuple
    latest_parents: int | None
    maximum_lag: float


@dataclass(frozen=True)
class PullClockWeights:
    rows: tuple
    blocks: tuple
    shapes: tuple


@dataclass(frozen=True, slots=True)
class ShiftedVariant:
    basis: int
    lags: tuple
    spread: float


@dataclass(frozen=True)
class ShiftedClockWeights:
    bases: tuple
    actions: tuple
    stamp_sources: frozenset

    def value(self, action, stamps, cached, floor):
        basis = action.basis
        terms = self.bases[basis]
        best = cached[basis]
        if best is None:
            leading = next_best = -math.inf
            winner = 0
            for i, (parent, lag) in enumerate(terms):
                tick = stamps[parent] + lag
                if tick > leading:
                    next_best, leading, winner = leading, tick, i
                elif tick > next_best:
                    next_best = tick
            # Bound the difference of the exact sums from the two
            # rounded sums. A tie or an infinite stamp falls back.
            gap = -math.inf
            if math.isfinite(leading) and math.isfinite(next_best):
                gap = math.nextafter(math.nextafter(leading, -math.inf)
                                     - math.nextafter(next_best, math.inf), -math.inf)
            best = cached[basis] = winner, gap
        winner, gap = best
        if gap >= action.spread:
            return max(floor, stamps[terms[winner][0]] + action.lags[winner])
        latest = floor
        for (parent, _), lag in zip(terms, action.lags):
            latest = max(latest, stamps[parent] + lag)
        return latest


def factor_clock_readiness(inputs, indegrees, services, device_port):
    """Compile notifications and bind each weighted subexpression once."""
    rows, indices = inputs.rows, inputs.indices
    edge_count = sum(indegrees)
    if edge_count < _PULL_MIN_EDGES:
        return None
    sampled = [row for row in rows[::max(1, len(rows) // 64)] if isinstance(row, ClockRow)]
    sample_blocks = [block for row in sampled for block in row.iter_blocks()]
    shapes = {(block.index, block.origins) for block in sample_blocks}
    if not shapes or len(sample_blocks) < 2 * len(shapes):
        return None
    shared = SharedMaxima(len(rows))
    order = MonotoneClocks(inputs, services, device_port, cut_events=())
    shapes = {}
    bound_blocks = {}
    bound_ranges = {}
    weight_ids = {}
    weighted_rows = []
    weights = []
    shape_parents = []
    notifications = []

    def weight_slot(entries, shape=None):
        slot = weight_ids.get(entries)
        if slot is None:
            slot = weight_ids[entries] = len(weights)
            maximum = max(lag for _, lag in entries) if shape is not None else 0.
            weights.append(PullClockBlock(entries, shape, maximum))
        return slot

    def bind_block(block, target):
        binding = bound_blocks.get(block)
        if binding is not None:
            return binding
        if block.origins.bit_count() != len(block.entries) or any(
                not math.isfinite(lag) for _, lag in block.entries):
            return None
        shape = block.index, block.origins
        bound_shape = shapes.get(shape)
        if bound_shape is None:
            if any(indices[parent] is None or indices[parent] >= target
                   for parent in block_origins(*shape)):
                return None
            # Only causally maximal parents need to notify the row.
            # Each ancestor has published before its descendant.
            left = block.origins
            base = block.index << BLOCK_BITS
            frontier = []
            latest_parents = []
            while left:
                newest = left.bit_length() - 1
                parent = base + newest
                frontier.append((indices[parent], 0.))
                latest_parents.append(parent)
                left &= ~((1 << newest) | order.ancestors[parent])
            bound_shape = shapes[shape] = shared.intern(reversed(frontier)), len(shape_parents)
            shape_parents.append(tuple(latest_parents))
        signal, shape_id = bound_shape
        binding = bound_blocks[block] = signal, weight_slot(block.entries, shape_id)
        return binding if len(weights) <= _PULL_MAX_BLOCKS else None

    def bind_range(region, target):
        signals, slots = [], []
        for block in region.blocks:
            binding = bind_block(block, target)
            if binding is None:
                return None
            signal, slot = binding
            signals.append(signal)
            slots.append(slot)
        return shared.intern(signals), tuple(slots)

    for target, row in enumerate(rows):
        if isinstance(row, ClockRow):
            chunks = []
            operands = []
            for region in row.ranges:
                binding = bound_ranges.get(region)
                if binding is None:
                    binding = bind_range(region, target)
                    if binding is None:
                        return None
                    bound_ranges[region] = binding
                signal, slots = binding
                chunks.append((region.index, signal))
                operands.extend(slots)
            notifications.append(shared.group(chunks) if chunks else ())
            weighted_rows.append(tuple(operands))
        else:
            if any(indices[parent] is None or indices[parent] >= target or not math.isfinite(lag)
                   for parent, lag in row.items()):
                return None
            notifications.append(shared.row(tuple((indices[parent], 0.) for parent in sorted(row))))
            weighted_rows.append((weight_slot(tuple(row.items())),) if row else ())
            if len(weights) > _PULL_MAX_BLOCKS:
                return None
    execution = shared.emit(notifications, edge_count, allow_direct=True)
    if execution is None:
        return None
    return execution, PullClockWeights(tuple(weighted_rows), tuple(weights), tuple(shape_parents))


def factor_clock_rows(inputs, indegrees, services, device_port, *, share_clocks=True, cut_events=None,
                      reuse_shifted_values=False):
    """Compile directly from the logical clock rows, without an edge expansion."""
    rows, indices = inputs.rows, inputs.indices
    edge_count = sum(indegrees)
    if edge_count < _MIN_EDGES or edge_count <= 2 * len(rows):
        return None
    shared = SharedMaxima(len(rows))
    by_block = {}
    verified = set()
    range_frontiers = {}
    grouped = []
    dense = edge_count >= _DOMINANCE_MIN_EDGES
    wide_frontiers = dense and share_clocks
    bits = RANGE_BITS if wide_frontiers else BLOCK_BITS
    dominance = MonotoneClocks(inputs, services, device_port, range_bits=bits, cut_events=cut_events) if dense else None
    families = set()
    if wide_frontiers and reuse_shifted_values:
        regions = {region for row in rows if isinstance(row, ClockRow) for region in row.ranges}
        counts = Counter(region.shift_source for region in regions if region.shift_source is not None)
        families = {source for source, count in counts.items() if count >= 4}
        del regions, counts
    bases = []
    bound_bases = {}

    @lru_cache(maxsize=_FRONTIER_CACHE_SIZE)
    def bind_block(entries):
        return shared.intern((indices[parent], lag) for parent, lag in entries)

    def finite(block):
        if block not in verified:
            if any(not math.isfinite(lag) for _, lag in block.entries):
                return False
            verified.add(block)
        return True

    def range_frontier(source):
        entries = tuple(chain.from_iterable(block.entries for block in source.blocks))
        kept = {origin for origin, _ in dominance.prune_range(entries)}
        plan = []
        for index, block in enumerate(source.blocks):
            positions = _kept_positions(block.entries, kept)
            if positions:
                plan.append((index, positions))
        return tuple(plan)

    def select_range(region, frontier):
        return tuple(_select_positions(region.blocks[index].entries, positions) for index, positions in frontier)

    def shifted_variant(source, frontier, selected):
        binding = bound_bases.get(source)
        if binding is None:
            terms = tuple((indices[parent], lag) for block in select_range(source, frontier) for parent, lag in block)
        else:
            basis, notification = binding
            terms = bases[basis]
        lags = tuple(lag for block in selected for _, lag in block)
        differences = tuple(lag - original for lag, (_, original) in zip(lags, terms))
        # Bound the spread of the realized changes in weights. Keep
        # the original roundings, including changes in the last bit.
        spread = math.nextafter(math.nextafter(max(differences), math.inf)
                                - math.nextafter(min(differences), -math.inf), math.inf)
        if not math.isfinite(spread):
            return None
        if binding is None:
            basis = len(bases)
            bases.append(terms)
            notification = shared.intern((parent, 0.) for parent, _ in terms)
            bound_bases[source] = basis, notification
        return shared.shifted_variant(notification, basis, lags, spread)

    @lru_cache(maxsize=_FRONTIER_CACHE_SIZE)
    def bind_range(region):
        source = region.shift_source
        if wide_frontiers and source is not None:
            if not all(finite(block) for block in region.blocks):
                return None
            if source not in range_frontiers:
                range_frontiers[source] = range_frontier(source)
            # A common floating-point addition preserves the weight
            # inequalities used in the proof. Evaluate the surviving
            # terms with their realized lags, including each rounding.
            frontier = range_frontiers[source]
            selected = select_range(region, frontier)
            if source in families and sum(map(len, selected)) >= 5:
                derived = shifted_variant(source, frontier, selected)
                if derived is not None:
                    return derived
            return shared.intern(bind_block(block) for block in selected)
        blocks = []
        for block in region.blocks:
            binding = by_block.get(block)
            if binding is None:
                if not finite(block):
                    return None
                entries = dominance.prune(block) if dominance is not None else block.entries
                binding = by_block[block] = entries if wide_frontiers else bind_block(entries)
            blocks.append(binding)
        if not wide_frontiers:
            return shared.intern(blocks)
        if len(blocks) == 1:
            return bind_block(blocks[0])
        entries = tuple(chain.from_iterable(blocks))
        kept = dominance.prune_range(entries)
        if len(kept) == len(entries):
            return shared.intern(bind_block(block) for block in blocks)
        # Keep the same lower-level grouping so unaffected chunks remain
        # shareable with other readers of this range.
        return shared.intern(bind_block(tuple(block)) for _, block in
                             groupby(kept, key=lambda edge: edge[0] >> BLOCK_BITS))

    for row in rows:
        if isinstance(row, ClockRow):
            chunks = []
            for region in row.ranges:
                binding = bind_range(region)
                if binding is None:
                    return None
                chunks.append((region.index, binding))
            grouped.append(shared.group(chunks) if chunks else ())
        else:
            if any(not math.isfinite(lag) for lag in row.values()):
                return None
            grouped.append(shared.row(tuple((indices[parent], lag) for parent, lag in sorted(row.items()))))
    execution = shared.emit(grouped, edge_count, allow_direct=dominance is not None)
    if execution is None:
        return None
    shifted = None
    if bases:
        actions = tuple(shared.emitted_actions.get(index) for index in range(len(execution[0])))
        stamp_sources = frozenset(parent for terms in bases for parent, _ in terms)
        shifted = ShiftedClockWeights(tuple(bases), actions, stamp_sources)
    return execution, shifted
