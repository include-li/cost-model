"""Separate wave request charges from exact byte-footprint identities."""
from dataclasses import dataclass
from functools import lru_cache
from math import gcd


_LINE = 64
MAX_COHORT_WAVE_PACKETS = 128


@dataclass(frozen=True, slots=True)
class WaveLines:
    terms: tuple
    spans: tuple  # half-open byte spans, ordered by physical wave
    request_lines: tuple  # original relative-geometry request counts
    alignment: int  # alignment of the raw descriptor (not its ABI storage)
    feasible_mask: bool = False

    def translated(self, delta):
        """Rebind addresses, retaining line topology only at the same phase."""
        if not delta:
            return self
        if delta % _LINE or any(row and row[0][0] + delta < 0 for row in self.spans):
            return None
        return WaveLines(self.terms,
                         tuple(tuple((lo + delta, hi + delta) for lo, hi in row) for row in self.spans),
                         self.request_lines, self.alignment, self.feasible_mask)


@dataclass(frozen=True, slots=True)
class WaveRequests:
    """Already priced request-line bounds, not cache identities or EXEC facts."""

    lines: tuple[int, ...]

    @classmethod
    def from_geometry(cls, waves):
        if not 2 <= len(waves) <= 16:
            return None
        lines = []
        for wave in waves:
            count = wave['lines']
            if (wave['unknown_lanes'] or type(count) is not int or count < 0
                    or bool(count) != bool(wave['active_lanes'])):
                return None
            lines.append(count)
        # No exact OOB-only issuer is proved by a possible traffic record.
        return cls(tuple(lines)) if all(lines) else None

    def admit(self, charged_bytes):
        amounts = tuple(_LINE * n for n in self.lines)
        # A footprint union or residual/cohort bill cannot be deprojected
        # from request counts. Never manufacture a split quota for it.
        return amounts if sum(amounts) == charged_bytes else None


def bind_wave_lines(offsets, active, width, waves, alignment, *, feasible_mask=False):
    """Compress exact addresses for the active or all-feasible lane set."""
    alignment = gcd(max(1, alignment), _LINE)
    if not 2 <= len(waves) <= 16 or alignment < 8:
        return None
    if len(offsets) != len(waves) * 64 or len(active) != len(offsets):
        return None
    terms = None
    spans = []
    for wave, info in enumerate(waves):
        if info['unknown_lanes'] or (info.get('unknown_control_lanes') and not feasible_mask):
            return None
        lanes = range(wave * 64, (wave + 1) * 64)
        enabled = []
        for lane in lanes:
            if not active[lane]:
                continue
            offset = offsets[lane]
            if offset is None or type(offset.const) is not int or offset.const < 0:
                return None
            if terms is None:
                terms = tuple(offset.terms)
            if terms != offset.terms:
                return None
            enabled.append(offset.const)
        if len(enabled) != info['active_lanes']:
            return None
        intervals = []
        for lo in sorted(set(enabled)):
            hi = lo + width
            if intervals and intervals[-1][1] >= lo:
                lo, last = intervals.pop()
                hi = max(last, hi)
            intervals.append((lo, hi))
        spans.append(tuple(intervals))
    if sum(bool(row) for row in spans) < 2:
        return None
    alignment = gcd(alignment, *(step for _, step in terms))
    return WaveLines(terms, tuple(spans), tuple(w['lines'] for w in waves), alignment, feasible_mask)


def wave_admissions(proof, charged_bytes):
    # A translated row has the same topology after a multiple of 64B.
    lo = min(span[0][0] for span in proof.spans if span) // _LINE * _LINE
    spans = tuple(tuple((a-lo, b-lo) for a,b in row) for row in proof.spans)
    return _admissions(spans, proof.request_lines, proof.alignment, charged_bytes)


@lru_cache(maxsize=2048)
def _admissions(spans, requests, alignment, charged_bytes):
    """One conserved byte envelope, and conservative sharing dependencies.

    When the original price is a line union, assign a line to its first
    requesting wave at the common maximum-footprint phase. A neighbour that
    may share it in *any* legal phase still waits for that owner's read.
    Non-union pricing keeps each physical wave's original request charge.
    A scheduling-origin assumption never changes total priced bytes.
    """
    max_union = 0
    admitted = None
    bounds = [0] * len(spans)
    depends = [set() for _ in spans]
    needs_fill = set()
    for residue in range(0, _LINE, alignment):
        owners = {}
        bytes_by_wave = [0] * len(spans)
        for w, row in enumerate(spans):
            lines = {line for lo, hi in row for line in range((lo+residue)//_LINE, (hi-1+residue)//_LINE + 1)}
            bounds[w] = max(bounds[w], _LINE * len(lines))
            for line in lines:
                first = owners.get(line)
                if first is None:
                    owners[line] = w
                    bytes_by_wave[w] += _LINE
                    needs_fill.add(w)
                else:
                    depends[w].add(first)
        footprint = _LINE * len(owners)
        if footprint > max_union:
            max_union, admitted = footprint, tuple(bytes_by_wave)
    if charged_bytes == max_union and admitted is not None:
        aliases = tuple(tuple(sorted(row)) for row in depends)
        covered = frozenset(w for w, row in enumerate(spans) if row and w not in needs_fill)
        return admitted, aliases, tuple(bounds), covered
    if charged_bytes == _LINE * sum(requests) and charged_bytes >= max_union:
        return tuple(_LINE * n for n in requests), ((),) * len(spans), tuple(bounds), frozenset()
    return None


def wave_store_groups(proof, charged_bytes):
    """Exact byte-disjoint stores, grouped only by shared destination lines."""
    origin = min(span[0][0] for span in proof.spans if span) // _LINE * _LINE
    spans = tuple(tuple((lo-origin, hi-origin) for lo, hi in row) for row in proof.spans)
    return _store_groups(spans, proof.request_lines, proof.alignment, charged_bytes)


@lru_cache(maxsize=2048)
def _store_groups(spans, requests, alignment, charged_bytes):
    intervals = sorted((lo, hi) for row in spans for lo, hi in row)
    if any(hi0 > lo1 for (_, hi0), (lo1, _) in zip(intervals, intervals[1:])):
        return None  # No order-free store proof when bytes, not just lines, alias.
    selected = None
    maximum = 0
    footprints = {}
    for residue in range(0, _LINE, alignment):
        writers = {}
        for w, row in enumerate(spans):
            for lo, hi in row:
                for line in range((lo+residue)//_LINE, (hi-1+residue)//_LINE + 1):
                    writers.setdefault(line, set()).add(w)
        groups = {}
        for contributors in writers.values():
            key = tuple(sorted(contributors))
            groups[key] = groups.get(key, 0) + _LINE
        for group, size in groups.items():
            footprints[group] = max(size, footprints.get(group, 0))
        footprint = len(writers) * _LINE
        if footprint > maximum:
            selected, maximum = groups, footprint
    if charged_bytes == maximum and selected:
        # No first-issuer fiction for a coalesced writeback: charge the
        # common-boundary line only once *its contributors* have all posted.
        return tuple((p, n, footprints[p]) for p, n in sorted(selected.items()))
    if charged_bytes == _LINE * sum(requests) and charged_bytes >= maximum:
        return tuple(((w,), _LINE*n, _LINE*n) for w,n in enumerate(requests) if n)
    return None
