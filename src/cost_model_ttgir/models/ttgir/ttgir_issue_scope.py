"""TTGIR logical-wave issue obligations, separate from CU service capacity.

Idle waves cannot shorten a real wave's issue FIFO. Conversely, requests from
*different* logical waves are not silently assigned to the same owner. These
bounds reuse existing primitive demand/scene quantities; no new price or SIMD
placement policy is introduced. Unknown owners retain an explicit per-operation
peak, not invented wave IDs or additive co-location.
"""
import math
from ..resource_scopes import SIMD_RESOURCES, issue_capacity as physical_issue_capacity

FRONTEND = SIMD_RESOURCES


def scoped_budget(plan):
    budget=getattr(plan,'issue_demand',{}) or plan.demand
    # LDS_MEMORY is a CU-shared completion service.  Its issue admission is
    # already represented by the LGKM primitive and must not become a second
    # logical-wave FIFO.
    return {key:value for key,value in budget.items() if key in FRONTEND}


def merge_work(target, source, multiplier=1., alternative=False):
    for key, value in source.items():
        value *= multiplier
        target[key] = max(target.get(key, 0.), value) if alternative else target.get(key, 0.)+value


def assign_work(plan, weights):
    """Distribute primitive front-issue work over IR-proven owners. Memory topology service and front issue are distinct budgets."""
    total = sum(weights.values())
    plan.wave_demand = {}
    plan.wave_unknown_peak = {}
    plan.wave_coverage = set()
    if total <= 0:
        return plan
    budget = scoped_budget(plan)
    for family, quantity in budget.items():
        if family in FRONTEND:
            plan.wave_coverage.add(family)
            for wave, weight in weights.items():
                if weight > 0:
                    plan.wave_demand[family, wave] = quantity*weight/total
    return plan


def ensure_scope(hw, op, plan):
    """Also support old/synthetic Plans whose demand has no scope annotation."""
    if getattr(plan, '_issue_scope_ready', False):
        return plan
    if not plan.wave_demand and not plan.wave_unknown_peak:
        scalar_store = op.opcode in ('tt.store', 'hcug.buffer_store')
        if scalar_store:
            typ, _, _, _, _ = hw._memory_spec(op)
            if not typ.shape:
                assign_work(plan, {0: 1.})  # canonical scalar store owner
        if not plan.wave_demand:
            for family, quantity in scoped_budget(plan).items():
                if family not in FRONTEND or quantity <= 0:
                    continue
                waves = [row.get('issued_waves', hw.p.warps) for row in plan.lookups
                         if row.get('price', {}).get('resource') == family]
                if not waves or all(w == hw.p.warps for w in waves):
                    # Default primitive replication is every executing wave.
                    plan.wave_coverage.add(family)
                    for wave in range(hw.p.warps):
                        plan.wave_demand[family, wave] = quantity/hw.p.warps
                else:
                    # Count alone does not identify an owner or prove that two
                    # operations issue in the same wave. Keep a single-op peak.
                    issued = max(waves)
                    plan.wave_unknown_peak[family] = quantity/max(float(issued), 1.)
    plan._issue_scope_ready = True
    return plan


def allocated(plan, family):
    if plan.wave_unknown_peak.get(family, 0.):
        return False
    if family in plan.wave_coverage:
        return True
    budget = scoped_budget(plan).get(family,0.)
    total = sum(value for (key,_),value in plan.wave_demand.items() if key==family)
    return bool(total) and math.isclose(total,budget,rel_tol=1e-12,abs_tol=1e-9)


def issue_capacity(plan, family, warps):
    if allocated(plan, family):
        # CU-wide aggregate bound plus separate, non-divided wave clocks.
        return physical_issue_capacity(family, warps)
    issued = max((row.get('issued_waves', warps) for row in plan.lookups
                  if row.get('price', {}).get('resource') == family), default=warps)
    return physical_issue_capacity(family, issued)


def service_bounds(demand, wave_demand, unknown_peak, warps):
    out = {}
    for family, quantity in demand.items():
        aggregate = quantity/physical_issue_capacity(family, warps) if family in FRONTEND else quantity
        values = [wave_demand.get((family, wave), 0.) for wave in range(warps)]
        # An anonymous operation must cost at least its average per issuing
        # wave, but its owners are not assumed to match other anonymous ops.
        anonymous = min(values, default=0.)+unknown_peak.get(family, 0.)
        out[family] = max(aggregate, max(values, default=0.), anonymous)
    return out


def work_rows(work):
    return [{'resource': family, 'logical_wave': wave, 'work': value}
            for (family, wave), value in sorted(work.items()) if value]
