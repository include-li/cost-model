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
from itertools import groupby
import math
from operator import itemgetter
from .clock_rows import BLOCK_BITS, BLOCK_SIZE, ClockRow, block_origins


# Reused dense rows amortize compilation; sparse graphs should not pay for
# another representation. These limits affect work, not scheduling or score.
_MIN_EDGES = 4096
_RADIX_BITS = 3
_DOMINANCE_MIN_EDGES = 4_000_000


class MonotoneClocks:
    """Prove timestamp order along nonnegative links within an origin block.

    A device request can report a clock earlier than its actual admission.
    Its incoming links cannot establish timestamp order. After that cut,
    an ordinary descendant can still inherit order from the request itself.
    """
    def __init__(self, inputs, services, device_port):
        within_block = [0] * len(inputs.indices)
        for origin, row, ports in zip(inputs.ids, inputs.rows, services):
            if any(device_port(port) for port, _ in ports):
                continue
            band = origin >> BLOCK_BITS
            if isinstance(row, ClockRow):
                # Increasing event IDs make the range convex. A path
                # between two IDs in the range cannot visit another range.
                entries = row.blocks[-1].entries if row.blocks and row.blocks[-1].index == band else ()
            else:
                entries = row.items()
            history = 0
            for parent, lag in entries:
                if parent >> BLOCK_BITS == band and lag >= 0 and math.isfinite(lag):
                    history |= within_block[parent] | (1 << (parent % BLOCK_SIZE))
            within_block[origin] = history
        self.within_block = within_block
        self.orders = {}

    def prune(self, block):
        shape = block.index, block.origins
        if shape not in self.orders:
            self.orders[shape] = any(self.within_block[parent] & block.origins for parent in block_origins(*shape))
        if not self.orders[shape]:
            return block.entries
        # A causal descendant with no smaller lag dominates both the
        # readiness value and publication of an earlier predecessor.
        # No path lengths are added or regrouped in this proof.
        left = block.origins
        retained = []
        for origin, lag in sorted(reversed(block.entries), key=itemgetter(1), reverse=True):
            bit = 1 << (origin % BLOCK_SIZE)
            if left & bit:
                retained.append((origin, lag))
                left &= ~(bit | self.within_block[origin])
                if not left:
                    break
        return tuple(sorted(retained))


class SharedMaxima:
    def __init__(self, visible_count):
        self.visible_count = visible_count  # Includes original pure clocks.
        self.table = {}
        self.parents = []

    def intern(self, edges):
        edges = tuple(edges)
        if len(edges) == 1:
            return edges[0]
        ordinal = self.table.get(edges)
        if ordinal is None:
            ordinal = self.table[edges] = len(self.parents)
            self.parents.append(edges)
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
                      groupby(chunks, key=lambda pair: pair[0] >> _RADIX_BITS)]
        return (chunks[0][1],)

    def emit(self, rows, original_edges, *, allow_direct=False):
        """Inline single-reader maxima; only repeated work gets a latch."""
        base = self.visible_count
        refs = [0] * len(self.parents)
        for relation in (rows, self.parents):
            for edges in relation:
                for parent, _ in edges:
                    if parent >= base:
                        refs[parent - base] += 1
        dense_ids = {}
        for index, count in enumerate(refs):
            if count > 1:
                dense_ids[index] = base + len(dense_ids)
        if not dense_ids and not allow_direct:
            return None
        inline_sizes = []

        def size(edges):
            return sum(1 if parent < base or parent - base in dense_ids else inline_sizes[parent - base]
                       for parent, _ in edges)

        for edges in self.parents:
            inline_sizes.append(size(edges))
        total = sum(map(size, rows)) + sum(inline_sizes[i] for i in dense_ids)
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


def factor_clock_rows(inputs, indegrees, services, device_port):
    """Compile directly from the logical clock rows, without an edge expansion."""
    rows, indices = inputs.rows, inputs.indices
    edge_count = sum(indegrees)
    if edge_count < _MIN_EDGES or edge_count <= 2 * len(rows):
        return None
    shared = SharedMaxima(len(rows))
    by_block = {}
    grouped = []
    dominance = MonotoneClocks(inputs, services, device_port) if edge_count >= _DOMINANCE_MIN_EDGES else None
    for row in rows:
        if isinstance(row, ClockRow):
            chunks = []
            for block in row.blocks:
                if block not in by_block:
                    if any(not math.isfinite(lag) for _, lag in block.entries):
                        return None
                    entries = dominance.prune(block) if dominance is not None else block.entries
                    by_block[block] = shared.intern((indices[parent], lag) for parent, lag in entries)
                chunks.append((block.index, by_block[block]))
            grouped.append(shared.group(chunks) if chunks else ())
        else:
            if any(not math.isfinite(lag) for lag in row.values()):
                return None
            grouped.append(shared.row(tuple((indices[parent], lag) for parent, lag in sorted(row.items()))))
    return shared.emit(grouped, edge_count, allow_direct=dominance is not None)
