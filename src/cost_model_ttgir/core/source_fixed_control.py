"""Replay proved loop trip counts using the symbolic address schedule."""
from dataclasses import dataclass, replace
from itertools import groupby

from .algebra import Flow, Loop, Work


# Single-CTA replay evaluates the longest path. Bound the number of compact
# transfers it builds even when the input proof can enumerate many CTAs.
MAX_REPLAY_PATHS = 8


@dataclass(frozen=True)
class LoopVisits:
    operation: int
    segments: tuple  # (repetitions, child loop visits for one cycle)


def _period(sequence):
    border = [0] * len(sequence)
    for index in range(1, len(sequence)):
        length = border[index - 1]
        while length and sequence[index] != sequence[length]:
            length = border[length - 1]
        border[index] = length + (sequence[index] == sequence[length])
    return len(sequence) - border[-1]


def loop_segments(iterations):
    """Keep the entry and exit and fold an exactly repeating middle."""
    sequence = tuple(iterations)
    count = len(sequence)
    groups = tuple((sum(1 for _ in same), (iteration,)) for iteration, same in groupby(sequence))
    work = len(groups) * 2
    for start, stop in ((0, count), (1, count), (0, count - 1), (1, count - 1)):
        if stop - start < 2:
            continue
        period = _period(sequence[start:stop])
        copies = (stop - start) // period
        if copies < 2:
            continue
        end = start + copies * period
        head, tail = sequence[:start], sequence[end:]
        size = period + 1 + len(head) + bool(head) + len(tail) + bool(tail)
        if size < work:
            groups = tuple((repeat, cycle) for repeat, cycle in
                           ((1, head), (copies, sequence[start:start + period]), (1, tail)) if cycle)
            work = size
    return groups


class _IncompatibleLoopTemplate(Exception):
    pass


def specialize_control_paths(nodes, paths):
    """Bind proved counts while reusing the same per-iteration work.

    One cycle of child visits shares a max-plus transfer. Keep the original
    outer scope around the segments and pass its carried clocks from the
    entry through each segment to the result.
    """
    cache = {}

    def bind(body, visits):
        key = id(body), visits
        if key in cache:
            return cache[key]
        pending = iter(visits)
        result = []
        for node in body:
            if isinstance(node, Flow):
                raise _IncompatibleLoopTemplate
            if not isinstance(node, Loop):
                result.append(node)
                continue
            visit = next(pending, None)
            if (visit is None or visit.operation != node.control_site
                    or sum(count * len(cycle) for count, cycle in visit.segments) > node.count):
                raise _IncompatibleLoopTemplate
            if not visit.segments:
                result.append(replace(node, body=[], count=0))
            elif len(visit.segments) == 1:
                repeat, cycle = visit.segments[0]
                result.append(bind_cycle(node, repeat, cycle, node.carried))
            else:
                chunks = []
                for index, (repeat, cycle) in enumerate(visit.segments):
                    carried = tuple((arg, arg if index == 0 else out, step, out)
                                    for arg, _, step, out in node.carried)
                    chunks.append(bind_cycle(node, repeat, cycle, carried))
                carried = tuple((arg, initial, out, out) for arg, initial, _, out in node.carried)
                result.append(replace(node, body=chunks, count=1, carried=carried))
        if next(pending, None) is not None:
            raise _IncompatibleLoopTemplate
        cache[key] = result
        return result

    def bind_cycle(node, repeat, cycle, carried):
        if len(cycle) == 1:
            return replace(node, body=bind(node.body, cycle[0]), count=repeat, carried=carried)
        steps = []
        backedge = tuple(((step,), arg, None) for arg, _, step, _ in carried)
        for index, children in enumerate(cycle):
            if index and backedge:
                steps.append(Work(0., inputs=tuple(values[0] for values, _, _ in backedge),
                                  outputs=tuple(arg for _, arg, _ in backedge), clock_transfers=backedge))
            steps.extend(bind(node.body, children))
        return replace(node, body=steps, count=repeat, carried=carried)

    try:
        total = sum(paths.values())
        return [(bind(nodes, visits), count / total) for visits, count in paths.items()]
    except _IncompatibleLoopTemplate:
        return None
