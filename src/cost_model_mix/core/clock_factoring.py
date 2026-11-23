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


# Reused dense rows amortize compilation; sparse graphs should not pay for
# another representation. These limits affect work, not scheduling or score.
_MIN_EDGES = 4096
_LEAF_BITS = 5
_RADIX_BITS = 3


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
                  groupby(edges, key=lambda pair: pair[0] >> _LEAF_BITS)]
        while len(chunks) > 1:
            chunks = [(block, self.intern(edge for _, edge in group)) for block, group in
                      groupby(chunks, key=lambda pair: pair[0] >> _RADIX_BITS)]
        return (chunks[0][1],)

    def emit(self, rows, original_edges):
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
        if not dense_ids:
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
        # A very small drop isn't worth a separate join/state footprint.
        if 8 * sum(indegrees) >= 7 * original_edges:
            return None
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
