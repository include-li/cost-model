"""Relational bounds for a shared unknown loop and changed suffix.

The loop is NOT priced at a guessed count. Its complete outgoing state and
resource work are common symbolic variables. A drained common boundary bounds
all issue clocks. Tropical suffix coefficients then bound the difference for
EVERY such boundary, including zero iterations and distinct counts across CTAs.
This is an inferred-scheduler/scenario certificate, not measured GPU runtime.
"""
from dataclasses import dataclass
from fractions import Fraction
from types import SimpleNamespace

from .ttgir_atomic_contracts import resource_capacity
from .ttgir_ir import known
from .ttgir_symbolic_loops import ProofGap, rational, encoded
from .ttgir_issue_scope import issue_capacity, service_bounds
from .ttgir_value_paths import load_contract


@dataclass
class Tropical:
    offsets: dict

    @classmethod
    def constant(cls, value):
        return cls({'constant_zero': rational(value)})

    @classmethod
    def variable(cls, name):
        return cls({name: Fraction(0)})

    def delay(self, value):
        return Tropical({name: offset+rational(value) for name, offset in self.offsets.items()})


def join(*values):
    out = {}
    for value in values:
        if not isinstance(value, Tropical):
            value = Tropical.constant(value)
        for name, offset in value.offsets.items():
            out[name] = max(out.get(name, offset), offset)
    return Tropical(out)


def base_identity(program, base):
    for index, arg in enumerate(program.arguments):
        if arg.name.lstrip('%') == base:
            return ('formal', index)
    raise ProofGap('nonformal_common_loop_memory_base')


def prefix_and_suffix(scheduler):
    p = scheduler.hw.p; root = p.root
    loops = [op for op in root.operations if op.opcode in ('scf.for', 'scf.while')]
    if len(root.blocks) != 1 or len(loops) != 1 or loops[0].opcode != 'scf.for':
        raise ProofGap('common_interval_requires_one_top_level_for')
    loop = loops[0]
    if scheduler.hw.eval.loop_count(loop)[0] is not None or loop.results or loop.loop_arguments or len(loop.regions) != 1:
        raise ProofGap('common_interval_requires_unknown_loop_without_carried_results')
    step = known(scheduler.hw.eval.evaluate(loop.bounds[2])) if len(loop.bounds) == 3 else None
    if not isinstance(step, int) or isinstance(step, bool) or step <= 0:
        raise ProofGap('common_interval_positive_step_not_proven')
    index = root.operations.index(loop)
    prefix, suffix = root.operations[:index], root.operations[index+1:]
    if any(op.regions for op in prefix+suffix):
        raise ProofGap('common_interval_other_structured_control')
    for op in prefix+suffix+loop.regions[0].operations:
        if scheduler.plan(op).unknown:
            raise ProofGap('common_interval_unpriced_plan')
    # Prefix timing/effects must really agree, not just two None bounds or
    # first-iteration aggregate costs. Free definitions are represented by
    # the external SSA graphs in the paid/effectful operation keys.
    signatures = []
    for op in prefix:
        plan = scheduler.plan(op)
        if plan.writes or plan.memory_base.startswith('shared:'):
            raise ProofGap('common_interval_prefix_memory_mutation')
        if plan.latency or plan.demand or plan.reads:
            signatures.append((p.loop_semantic_key(op), rational(plan.latency),
                               tuple(sorted((key, rational(value)) for key, value in plan.demand.items())),
                               plan.reads, base_identity(p, plan.memory_base) if plan.memory_base else None,
                               tuple(sorted(plan.wave_demand.items())),tuple(sorted(plan.wave_unknown_peak.items()))))
    # Preserve exactly the coarse parent scheduler, not a packet-scheduled
    # suffix with a different ordering policy. The full region contains SCF.
    coarse = type(scheduler)(scheduler.hw, component_scheduling=False)
    coarse.plan_cache = scheduler.plan_cache
    pregion = SimpleNamespace(operations=prefix, arguments=root.arguments, blocks={'prefix': prefix})
    before = coarse.schedule(pregion)
    if before.unknown or any(time > before.critical for time in list(before.issue_clock.values())+list(before.wave_clock.values())):
        raise ProofGap('common_interval_prefix_not_drained')
    body = loop.regions[0]
    if len(body.blocks) != 1 or any(op.regions or op.opcode.startswith('cf.') for op in body.operations):
        raise ProofGap('common_interval_body_control_not_certified')
    # A single paid SSA chain cannot change packet issue order with an
    # imported readiness. Uniform unmasked scalar stores have one canonical
    # owner independent of the unknown induction/address value. The common
    # store scene may vary with count; it remains *the same* on both sides.
    previous = None; write_bases = set(); body_signatures = []
    for op in body.operations:
        plan = scheduler.plan(op)
        if plan.reads or plan.memory_base.startswith('shared:') or 'atomic' in op.opcode:
            raise ProofGap('common_interval_body_memory_feedback')
        if plan.writes:
            if op.opcode != 'tt.store':
                raise ProofGap('common_interval_non_scalar_store')
            typ, pointer, mask, _, _ = scheduler.hw._memory_spec(op)
            if typ.shape or typ.bytes > 16 or mask is not None:
                raise ProofGap('common_interval_non_uniform_store_geometry')
            identity = base_identity(p, plan.memory_base)
            formal = p.arguments[identity[1]]
            if formal.alignment < typ.bytes:
                raise ProofGap('common_interval_unaligned_scalar_store')
            write_bases.add(identity)
        if plan.latency or plan.demand or plan.writes:
            if any(value.typ.shape for value in op.results):
                raise ProofGap('common_interval_tensor_body_issue_order')
            if previous is not None and not any(v.uid in previous for v in op.operands):
                raise ProofGap('common_interval_body_not_single_paid_chain')
            service = max(service_bounds(plan.demand,plan.wave_demand,plan.wave_unknown_peak,p.warps).values(),default=0.)
            if plan.latency < service:
                raise ProofGap('common_interval_instruction_completion_before_service')
            previous = {v.uid for v in op.results}
        body_signatures.append((op.opcode, rational(plan.latency),
                                tuple(sorted((key, rational(value)) for key, value in plan.demand.items())),
                                tuple(sorted(plan.wave_demand.items())),tuple(sorted(plan.wave_unknown_peak.items()))))
    for op in suffix:
        plan = scheduler.plan(op)
        if plan.memory_base and base_identity(p, plan.memory_base) in write_bases:
            raise ProofGap('common_interval_suffix_aliases_loop_write')
    origin = max([before.ready.get(v.uid, 0.) for v in loop.operands] or [0.])
    imported_ready = {uid: max(0., time-origin) for uid, time in before.ready.items()}
    from .ttgir_model import Schedule
    imported = Schedule(ready=imported_ready,
                        issue_clock={key: max(0., time-origin) for key, time in before.issue_clock.items()},
                        wave_clock={key: max(0.,time-origin) for key,time in before.wave_clock.items()})
    body_state = coarse.schedule(body, initial=imported_ready, initial_state=imported)
    # The parent translates only engines actually used in the body. Untouched
    # imported clocks remain at their drained prefix time, including n=0.
    if body_state.unknown or any(time > body_state.critical for key, time in body_state.issue_clock.items() if body_state.demand.get(key, 0.) > 0) or any(time > body_state.critical for key,time in body_state.wave_clock.items() if body_state.wave_demand.get(key,0.) > 0):
        raise ProofGap('common_interval_body_exit_not_drained')
    return loop, before, suffix, signatures, body_signatures, write_bases


def suffix_transfer(scheduler, before, suffix, families):
    ready = {uid: Tropical.constant(time) for uid, time in before.ready.items()}
    clock = {key: Tropical.variable('issue:'+key) for key in families}
    wave_clock = {(key,wave):Tropical.variable('wave_issue:'+key+':'+str(wave)) for key in families for wave in range(scheduler.hw.p.warps)}
    # At a drained boundary, boundary_tail >= every issue clock and >= 0.
    # Adding these redundant terms guarantees equal supports for the exact
    # coefficient-difference theorem, without assuming their numeric values.
    critical = join(Tropical.variable('boundary_tail'), 0, *clock.values(), *wave_clock.values())
    store, visible, fence, atomic = {}, {}, {}, {}
    demand = {}
    for op in suffix:
        plan = scheduler.plan(op)
        issue_operands,fallback_operands,can_read=load_contract(scheduler.hw,op)
        arrival = join(0, *(ready.get(v.uid, ready.get(v.initial.uid, Tropical.constant(0)) if v.initial else Tropical.constant(0)) for v in issue_operands))
        fallback_ready=join(0,*(ready.get(v.uid,ready.get(v.initial.uid,Tropical.constant(0)) if v.initial else Tropical.constant(0)) for v in fallback_operands))
        published = None; publication = 0.
        if plan.reads and can_read and plan.memory_base in store:
            time, writer = store[plan.memory_base]
            arrival = join(arrival, time, fence.get(plan.memory_base, 0))
            if plan.memory_base.startswith('shared:') and scheduler.hw.p.warps > 1 and ('atomic' not in op.opcode or not atomic.get(plan.memory_base, False)) and visible.get(plan.memory_base) != writer:
                from .ttgir_hardware import Plan
                barrier = scheduler.hw.primitive('s_barrier', 'barrier')
                published = plan.memory_base; publication = barrier.latency
                original = plan; plan = Plan().add(barrier).add(original)
                plan.memory_base = original.memory_base; plan.reads = original.reads; plan.writes = original.writes
                visible[published] = writer
        start = join(arrival, *(clock[key] for key, quantity in plan.demand.items() if quantity),
                     *(wave_clock[key] for key,quantity in plan.wave_demand.items() if quantity))
        finish = start.delay(plan.latency)
        if published:
            fence[published] = start.delay(publication)
        for key, quantity in plan.demand.items():
            clock[key] = start.delay(quantity/issue_capacity(plan,key,scheduler.hw.p.warps))
            demand[key] = demand.get(key, Fraction(0))+rational(quantity)
        for key,quantity in plan.wave_demand.items():
            if quantity:wave_clock[key] = start.delay(quantity)
        result_finish=join(finish,fallback_ready)
        for value in op.results:
            ready[value.uid] = result_finish
        if plan.writes and plan.memory_base:
            store[plan.memory_base] = (finish, op.uid); atomic[plan.memory_base] = 'atomic' in op.opcode
        critical = join(critical, result_finish)
    return critical, demand


def compare_common_loop_intervals(model, baseline, candidate, cb, cc):
    out = {'status': 'unsupported', 'interval_certified': False,
           'scope': 'shared unknown SCF state under the existing inferred primitive/cache/routing policy; not measured runtime'}
    try:
        if not baseline or len(baseline) != len(candidate) or cb.grid_shape != cc.grid_shape or cb.incoming_blocks != cc.incoming_blocks:
            raise ProofGap('common_interval_program_domains_not_corresponding')
        low = high = Fraction(0); changed = {}; obligations = []
        for (bs, weight), (cs, other_weight) in zip(baseline, candidate):
            if weight != other_weight or bs.hw.eval.pid != cs.hw.eval.pid or bs.hw.eval.grid != cs.hw.eval.grid:
                raise ProofGap('common_interval_program_weights_or_coordinates_not_corresponding')
            bl, bp, bops, bpre, bbody, bwrites = prefix_and_suffix(bs)
            cl, cp, cops, cpre, cbody, cwrites = prefix_and_suffix(cs)
            if bs.hw.p.loop_semantic_key(bl) != cs.hw.p.loop_semantic_key(cl) or bpre != cpre or bbody != cbody or bwrites != cwrites:
                raise ProofGap('common_interval_actual_prefix_loop_contracts_differ')
            if bp.critical != cp.critical or bp.issue_clock != cp.issue_clock or bp.wave_clock != cp.wave_clock or bp.demand != cp.demand or bp.wave_demand != cp.wave_demand:
                raise ProofGap('common_interval_incoming_timing_or_work_differ')
            families = set(bp.issue_clock) | set(cp.issue_clock)
            for sched, ops in ((bs, bops), (cs, cops)):
                for op in ops:
                    families.update(sched.plan(op).demand)
            bf, bd = suffix_transfer(bs, bp, bops, families)
            cf, cd = suffix_transfer(cs, cp, cops, families)
            if set(bf.offsets) != set(cf.offsets):
                raise ProofGap('common_interval_tropical_supports_differ')
            differences = {key: cf.offsets[key]-bf.offsets[key] for key in bf.offsets}
            lo, hi = min(differences.values()), max(differences.values())
            low += rational(weight)*lo; high += rational(weight)*hi
            for key in set(bd) | set(cd):
                changed[key] = changed.get(key, Fraction(0))+rational(weight)*(cd.get(key, 0)-bd.get(key, 0))
            obligations.append({'program_domain_point': list(bs.hw.eval.pid), 'domain_weight': weight,
                                'prefix_and_loop_semantics_and_costs_identical': True,
                                'boundary_tail_dominates_issue_and_completion': True,
                                'zero_and_positive_counts_included': True,
                                'common_loop_memory_not_observed_by_suffix': True,
                                'coefficient_deltas': {key: encoded(value) for key, value in sorted(differences.items())}})
        services = [Fraction(0)]
        for key, value in changed.items():
            bc, ccapa = model._service_capacity(key, cb), model._service_capacity(key, cc)
            if bc != ccapa:
                raise ProofGap('common_interval_resource_capacities_differ')
            services.append(value/rational(bc))
        # Capacities also have to agree on common-body-only resources.
        for sched, _ in baseline+candidate:
            for op in sched.hw.p.operations:
                for key in sched.plan(op).demand if not op.regions else ():
                    if model._service_capacity(key, cb) != model._service_capacity(key, cc):
                        raise ProofGap('common_interval_resource_capacities_differ')
        sl, sh = min(services), max(services)
        tl, th = min(low, sl), max(high, sh)
        length = rational(max(cb.incoming_blocks, 1.)-1)
        lower, upper = tl+length*sl, th+length*sh
        out.update(status='all_count_contextual_interval_certified', interval_certified=True,
                   minimum=encoded(lower), maximum=encoded(upper),
                   dependency_delta_interval={'minimum': encoded(low), 'maximum': encoded(high)},
                   service_delta_interval={'minimum': encoded(sl), 'maximum': encoded(sh)},
                   obligations=obligations, runtime_trip_count_supplied=False,
                   count_equality_across_program_ids_assumed=False,
                   runtime_value_correspondence='Aligned stage formal ordinals under the equal logical input contract; contents not read or guessed',
                   proof='Identical drained common prefix/loop; shared symbolic clocks/work. Tropical max coefficient difference bounds every boundary; max-envelope and serial-stream interval algebra retain the changed suffix.')
    except ProofGap as exc:
        out['reason'] = str(exc)
    return out
