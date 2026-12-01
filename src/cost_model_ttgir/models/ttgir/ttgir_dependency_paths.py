"""Longest RAW paths tagged by their SSA recurrence origins.

A nested region keeps the enclosing origins. A loop adds its own block-argument
origins, measures only those for its recurrence, and removes them at its exit.
These are dependency latencies, not resource issue clocks or fitted weights.
"""


def merge_paths(*paths):
    result = {}
    for path in paths:
        for origin, depth in path.items():
            result[origin] = max(result.get(origin, 0.), depth)
    return result


def delay_paths(paths, latency):
    return {origin: depth + latency for origin, depth in paths.items()}


def path_depth(paths):
    return max(paths.values(), default=0.)
