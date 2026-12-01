"""Keep zero-delay joins in the executable graph without expanding them."""

from dataclasses import dataclass
from functools import lru_cache
import math

from .clock_rows import BLOCK_BITS, BLOCK_SIZE, ClockRow, block_origins, contraction_cost


_MAX_SUPPORT_BITS = (96 << 20) * 8
_MAX_EXACT_LAG = 1 << 52


@dataclass(frozen=True)
class DeferredJoins:
    """The original contraction choices, used for counts and wire guards."""
    masks: tuple
    event_count: int

    def lag_minima(self, inputs, sources):
        """Project the original contracted weights onto the requested origins.

        An eliminated join adds zero. Its weights are combined by max
        at each original retained reader, then by min across readers.
        Taking a min at the intervening joins would change the L2 guard.
        """
        least = {inputs.ids[active]: math.inf for active in sources}
        wanted = [0] * len(self.masks)
        for origin in least:
            wanted[origin >> BLOCK_BITS] |= 1 << (origin % BLOCK_SIZE)
        prior = {}
        available = [0] * len(wanted)
        direct_blocks = {}
        inherited_blocks = {}

        def merge(row, terms):
            for source, lag in terms:
                row[source] = max(row.get(source, -math.inf), lag)

        # Each member precedes its reader, so the inherited values are
        # complete at the first use and stay fixed across all later uses.
        @lru_cache(maxsize=1 << 15)
        def project(region):
            weights = {}
            for block in region.blocks:
                band = block.index
                if block.origins & wanted[band]:
                    if block not in direct_blocks:
                        direct_blocks[block] = tuple((p, w) for p, w in block.entries if p in least)
                    merge(weights, direct_blocks[block])
                inherited = block.origins & available[band]
                if inherited:
                    shape = band, inherited
                    if shape not in inherited_blocks:
                        projected = {}
                        for parent in block_origins(*shape):
                            merge(projected, prior[parent].items())
                        inherited_blocks[shape] = tuple(projected.items())
                    merge(weights, inherited_blocks[shape])
            return tuple(weights.items())

        for origin, row in zip(inputs.ids, inputs.rows):
            weights = {}
            if isinstance(row, ClockRow):
                for region in row.ranges:
                    merge(weights, project(region))
            else:
                for parent, lag in row.items():
                    if parent in least:
                        merge(weights, ((parent, lag),))
                    if parent in prior:
                        merge(weights, prior[parent].items())
            band, bit = origin >> BLOCK_BITS, 1 << (origin % BLOCK_SIZE)
            if self.masks[band] & bit:
                if weights:
                    prior[origin] = weights
                    available[band] |= bit
            else:
                for source, lag in weights.items():
                    least[source] = min(least[source], lag)
        return {active: least[inputs.ids[active]] for active in sources}


def defer_zero_joins(incoming, removable, fanout, work_left):
    """Identify dense contractions that only substitute with zero delay.

    The original degree test and work budget need the normalized support,
    not the weights. Bitsets compute those choices before any expansion.
    A retained executable join at a zero edge gives the same maximum,
    including the common CTA admission floor and readiness notifications.
    """
    n = len(incoming)
    if n * sum(removable) > _MAX_SUPPORT_BITS:
        return None
    pure = [0] * ((n + BLOCK_SIZE - 1) // BLOCK_SIZE)
    for origin, eligible in enumerate(removable):
        if eligible:
            pure[origin >> BLOCK_BITS] |= 1 << (origin % BLOCK_SIZE)

    nonzero = [0] * len(pure)
    checked = set()
    checked_ranges = set()
    for target, row in enumerate(incoming):
        if isinstance(row, ClockRow):
            for region in row.ranges:
                if region in checked_ranges:
                    continue
                for block in region.blocks:
                    if block in checked:
                        continue
                    mask = 0
                    if block.origins.bit_count() != len(block.entries):
                        return None
                    for parent, lag in block.entries:
                        if not 0 <= parent < target or not 0 <= lag <= _MAX_EXACT_LAG:
                            return None
                        if lag != 0. or math.copysign(1., lag) < 0.:
                            mask |= 1 << (parent % BLOCK_SIZE)
                    nonzero[block.index] |= mask & pure[block.index]
                    checked.add(block)
                checked_ranges.add(region)
        else:
            for parent, lag in row.items():
                if not 0 <= parent < target or not 0 <= lag <= _MAX_EXACT_LAG:
                    return None
                if removable[parent] and (lag != 0. or math.copysign(1., lag) < 0.):
                    nonzero[parent >> BLOCK_BITS] |= 1 << (parent % BLOCK_SIZE)

    supports, shapes = {}, {}
    eliminated = [0] * len(pure)
    count = n

    def union(origins):
        result = 0
        for origin in origins:
            inherited = supports.get(origin)
            result |= inherited if inherited is not None else 1 << origin
        return result

    for i, row in enumerate(incoming):
        if not removable[i]:
            continue
        if isinstance(row, ClockRow):
            support = 0
            for block in row.iter_blocks():
                shape = block.index, block.origins
                if shape not in shapes:
                    shapes[shape] = union(block_origins(*shape))
                support |= shapes[shape]
        else:
            support = union(row)
        cost = contraction_cost(support.bit_count(), fanout[i])
        if cost is None or cost > work_left:
            continue
        band, bit = i >> BLOCK_BITS, 1 << (i % BLOCK_SIZE)
        if nonzero[band] & bit:
            return None
        if fanout[i]:
            supports[i] = support
        work_left -= cost
        eliminated[band] |= bit
        count -= 1
    return DeferredJoins(tuple(eliminated), count) if count < n else None
