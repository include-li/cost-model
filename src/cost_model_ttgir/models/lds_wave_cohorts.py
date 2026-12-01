"""Concurrent-wave LDS service from the independent native burst controls.

Single-wave drain slopes measure one requester, not saturated CU capacity.
The attached archive measures the same DS instruction and nominal bank degree
with 1/4/8/16 waves in a block. This module uses only that verified primitive
probe, never a candidate's assembly or measured operator cost.
"""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class WaveCohort:
    # Per wave number of independent requests n. Increment of the slowest
    # wave's completion for n:8->16; ticks per extra request *on each wave*.
    points: tuple

    def service_ratio(self, waves):
        """Convert summed isolated-wave work to a CU completion-service point."""
        waves = min(float(waves), self.points[-1][0])
        if waves <= 1:
            return 1.
        before, after = next((a, b) for a, b in zip(self.points, self.points[1:]) if a[0] <= waves <= b[0])
        # Interpolate the elapsed batch slope, not an unexplained port count.
        slope = before[1] + (after[1] - before[1]) * (waves - before[0]) / (after[0] - before[0])
        return slope / (waves * self.points[0][1])


def _slope(rows, waves):
    def tail(n):
        deltas = []
        for w in range(waves):
            a, b = (rows.get((n, waves, w, mode)) for mode in ('test', 'control'))
            # Missing or mismatched samples are not a measured wave cohort.
            if (not a or not b or not a.get('count') or a.get('count') != b.get('count')):
                return None
            delta = a['median'] - b['median']
            if not math.isfinite(delta) or delta <= 0:
                return None
            deltas.append(delta)
        return max(deltas)

    small, large = tail(8), tail(16)
    return (large - small) / 8 if small is not None and large is not None and large > small else None


def derive_wave_cohorts(evidence):
    """Use complete, already hash-verified probe summaries in timer ticks."""
    if evidence.get('complete') is not True or evidence.get('operator_timings_read') is not False:
        return {}
    cohorts = {}
    for case in evidence.get('ops', ()):
        if case.get('verified') is not True:
            continue
        rows = {(r['N'],r['waves'],r['wave'],r['mode']): r['completion'] for r in case.get('statistics', ())}
        points = []
        for waves in (1, 4, 8, 16):
            slope = _slope(rows, waves)
            if slope is None:
                break
            # Do not infer faster same-wave completion by adding contenders.
            points.append((waves, max(points[-1][1], slope) if points else slope))
        if len(points) >= 2:
            cohorts[case['opcode'], case['nominal_bank_degree']] = WaveCohort(tuple(points))
    return cohorts


def matching_wave_cohort(cohorts, opcode, phases, waves):
    """Opt in only for phase-proven, full, homogeneous packets.

    Uniform non-anchor degrees use the next measured conflict cohort. Mixed
    or inactive phases, and out-of-domain degrees, have no matched curve;
    do not grant a throughput credit across a different arbitration scene.
    """
    if waves <= 1 or not phases or not phases[0] or any(d != phases[0] for d in phases):
        return None
    degree = next((d for d in (1, 2, 4, 8) if d >= phases[0]), None)
    cohort = cohorts.get((opcode, degree))
    if cohort is None:
        return None
    return {'ratio': cohort.service_ratio(waves), 'anchor_bank_degree': degree,
            'waves': waves, 'points': cohort.points,
            'contract': 'slowest wave, verified control-subtracted completion slope, N=8..16'}
