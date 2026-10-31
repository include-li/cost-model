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
