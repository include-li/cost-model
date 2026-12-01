"""Bounded immutable ownership tables, independent of every SSA/runtime epoch."""
from functools import lru_cache


@lru_cache(maxsize=32)
def owner_coordinates(layout, waves):
    # Do not retain very large layouts merely to remove an index calculation.
    if layout.extent('register') * waves * 64 > 32768:
        return None
    return tuple(tuple(layout.apply(reg, lane, warp)
                       for warp in range(waves) for lane in range(64))
                 for reg in range(layout.extent('register')))


@lru_cache(maxsize=16)
def owner_properties(layout, waves, shape):
    """Immutable shape/canonical-owner flags reused by all exact epochs."""
    coordinates = owner_coordinates(layout, waves)
    if coordinates is None: return None
    valid = tuple(tuple(all(x < n for x, n in zip(c, shape)) for c in row) for row in coordinates)
    canonical = tuple(tuple(layout.canonical_owner(reg, lane, warp)
                            for warp in range(waves) for lane in range(64))
                      for reg in range(layout.extent('register')))
    return valid, canonical
