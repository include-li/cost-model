"""Balanced gfx936 SIMD placement for the TTGIR issue calendar.

Logical wave ownership is carried from lowering. Placement is a reproducible
residency scenario: live CTAs have balanced slots and a refill inherits the
departed slot's placement. It is not a claim about the hardware arbiter's
exact wave or CU choices. Anonymous wave work uses a fluid allocation with
the same total cost and keeps its own per-operation issue floor.
"""
from dataclasses import dataclass
import math

from ..models.resource_scopes import SIMD_RESOURCES


def wave_services(plan, waves):
    """Bind only complete lowering-proved wave owners to physical issue work."""
    claims = tuple(plan.wave_demand.items())
    result = []
    for family in sorted(SIMD_RESOURCES):
        total = plan.demand.get(family, 0.) + plan.conditional_demand.get(family, 0.)
        if not total:
            continue
        if waves == 1:
            result.append((family, 0, total))
            continue
        if plan.wave_unknown_peak.get(family, 0.):
            continue
        owners = [(family, wave, amount) for (name, wave), amount in claims if name == family and amount]
        if (all(0 <= wave < waves for _, wave, _ in owners)
                and math.isclose(math.fsum(amount for _, _, amount in owners), total,
                                 rel_tol=1e-9, abs_tol=1e-9)):
            result.extend(owners)
    return tuple(result)


@dataclass(frozen=True)
class WavePlacement:
    simds: int
    waves: int
    fluid_capacity: float
    wave_dispatch_quantum: float = 0.  # one CU arbitration turn
    max_ctas_per_cu: int = 0  # architecture limit, independent of layout residency
    shared_scalar_issue: bool = False

    @property
    def wave_revisit_ticks(self):
        # The scheduler selects one SIMD per arbitration turn. Other
        # waves can use different ports while this wave waits its turn.
        return self.wave_dispatch_quantum * (self.simds if self.shared_scalar_issue else 1)

    def slot_offset(self, slot):
        return slot * self.waves % self.simds

    def lanes(self, claims):
        """Each SIMD serves the summed work of its assigned logical waves."""
        lanes = {}
        for family, wave, amount in claims:
            key = family, wave % self.simds
            lanes[key] = lanes.get(key, 0.) + amount
        return lanes

    def issue_floor(self, issue, lanes):
        if not lanes:
            return issue
        result = dict(issue)
        for (family, _), amount in lanes.items():
            result[family] = max(result.get(family, 0.), amount)
        if self.shared_scalar_issue and 'SALU' in issue:
            # A grouped scalar operation returns after its participating
            # waves have all had a turn on the scalar execution lane.
            result['SALU'] = max(result['SALU'],
                                 math.fsum(n for (p, _), n in lanes.items() if p == 'SALU'))
        return result

    def ports(self, services, lanes):
        result = []
        bound = {family for family, _ in lanes}
        for family, amount in sorted(services.items()):
            if not amount:
                continue
            if self.shared_scalar_issue and family == 'SALU':
                # Keep wave-local issue/readiness, but reserve one common
                # scalar execution lane with the total wave instruction work.
                total = (math.fsum(n for (port, _), n in lanes.items() if port == family)
                         if family in bound else amount * self.fluid_capacity)
                result.append((family, total))
            elif family not in SIMD_RESOURCES:
                result.append((family, amount))
            elif family not in bound:
                # Keep the anonymous operation's total issue budget, without
                # guessing its logical wave IDs or disjointness from known work.
                per_lane = amount * self.fluid_capacity / self.simds
                result.extend(((family, lane), per_lane) for lane in range(self.simds))
        result.extend((key, amount) for key, amount in lanes.items()
                      if not (self.shared_scalar_issue and key[0] == 'SALU'))
        return tuple(result)

    def rotations(self, graph):
        uses, indegrees, services = graph

        def rotate(ports, offset):
            if not any(isinstance(port, tuple) for port, _ in ports):
                return ports
            return tuple((self.rotate_port(port, offset), amount)
                         for port, amount in ports)

        offsets = {self.slot_offset(slot) for slot in range(self.simds)}
        return tuple((uses, indegrees, [rotate(ports, offset) for ports in services])
                     if offset and offset in offsets else graph for offset in range(self.simds))

    def rotate_port(self, port, offset):
        return (port[0], (port[1] + offset) % self.simds) if offset and isinstance(port, tuple) else port
