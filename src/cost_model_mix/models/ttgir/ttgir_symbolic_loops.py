"""Bounded symbolic SCF ordering certificates, never guessed trip counts.

This lifts the existing TTGIR scheduler's stationary-loop inference policy to
exact max-affine expressions. It certifies an *inferred envelope*, not observed
GPU time. Both zero-trip and all positive integer counts are checked. Unsupported
control, masks, memory feedback and non-diagonal carried state remain gaps.
"""
from dataclasses import dataclass, field
from fractions import Fraction
from types import SimpleNamespace
import hashlib
import math

from .ttgir_atomic_contracts import resource_capacity
from .ttgir_ir import known, Pointer
from .ttgir_issue_scope import issue_capacity, service_bounds
from .ttgir_value_paths import load_contract

# A structural proof-complexity limit, not a performance coefficient. Exceeding
# it refuses a certificate; it never drops a term or samples a count instead.
MAX_TERMS = 128


class ProofGap(Exception):
    pass


def rational(value):
    if isinstance(value, Fraction):
        return value
    if not math.isfinite(value):
        raise ProofGap('nonfinite_inferred_quantity')
    return Fraction(value)


def encoded(value):
    value = rational(value)
    return {'value': float(value), 'exact': str(value)}


class MaxAffine:
    """max(a*x+b), x = trip_count-1 >= 0, with exact rational coefficients."""
    def __init__(self, terms=((0, 0),)):
        pairs = {(rational(a), rational(b)) for a, b in terms}
        if not pairs:
            raise ProofGap('empty_symbolic_expression')
        if len(pairs) > MAX_TERMS:
            raise ProofGap('symbolic_expression_budget_exceeded')
        slopes = {}
        for a, b in pairs:
            slopes[a] = max(slopes.get(a, b), b)
        hull, starts = [], []
        for a, b in sorted(slopes.items()):
            start = None  # negative infinity for the first line
            while hull:
                old_a, old_b = hull[-1]
                start = (old_b-b)/(a-old_a)
                if starts[-1] is None or start > starts[-1]:
                    break
                hull.pop(); starts.pop()
            hull.append((a, b)); starts.append(start if len(hull) > 1 else None)
        first = max(i for i, start in enumerate(starts) if start is None or start <= 0)
        self.terms = tuple(hull[first:])
        self.breaks = tuple(starts[first+1:])

    @classmethod
    def constant(cls, value):
        return cls(((0, value),))

    @classmethod
    def linear(cls, slope, intercept):
        return cls(((slope, intercept),))

    def __add__(self, other):
        other = affine(other)
        return MaxAffine((a+c, b+d) for a, b in self.terms for c, d in other.terms)

    __radd__ = __add__

    def scale(self, factor):
        factor = rational(factor)
        if factor < 0:
            raise ProofGap('negative_max_affine_scale')
        return MaxAffine((a*factor, b*factor) for a, b in self.terms)

    def value(self, x):
        x = rational(x)
        if x < 0:
            raise ProofGap('outside_positive_trip_domain')
        return max(a*x+b for a, b in self.terms)

    def constant_value(self):
        if len(self.terms) != 1 or self.terms[0][0] != 0:
            raise ProofGap('nonconstant_startup_state')
        return float(self.terms[0][1])

    def as_dict(self):
        return {'variable': 'trip_count-1', 'domain': 'integers >= 0',
                'max_terms': [{'slope': encoded(a), 'intercept': encoded(b)} for a, b in self.terms]}


def affine(value):
    return value if isinstance(value, MaxAffine) else MaxAffine.constant(value)


def maximum(*values):
    return MaxAffine(term for value in values for term in affine(value).terms)


def integer_difference_range(baseline, candidate):
    """Exact extrema of candidate-baseline on the entire integer half-line.

    Between consecutive upper-hull breakpoints the difference is affine. Its
    integer extrema occur at the first/last integer in that interval. Checking
    floor/ceil of every breakpoint and the final slope therefore constitutes a
    proof, not a finite-count heuristic. Arbitrarily late sign reversals count.
    """
    cuts = sorted(set(baseline.breaks+candidate.breaks))
    endpoints = {0}
    for point in cuts:
        endpoints.update((max(0, math.floor(point)), math.ceil(point)))
    values = {x: candidate.value(x)-baseline.value(x) for x in sorted(endpoints)}
    low_at = min(values, key=values.get); high_at = max(values, key=values.get)
    slope = candidate.terms[-1][0]-baseline.terms[-1][0]
    low = None if slope < 0 else values[low_at]
    high = None if slope > 0 else values[high_at]
    return {'minimum': low, 'maximum': high,
            'minimum_trip_count': None if low is None else low_at+1,
            'maximum_trip_count': None if high is None else high_at+1,
            'asymptotic_slope': slope, 'integer_endpoint_count': len(endpoints),
            'proof': 'Exact upper-hull breakpoints, integer interval endpoints and final affine slope; no sampled-count extrapolation.'}


def range_dict(result):
    return {key: encoded(value) if key in ('minimum', 'maximum', 'asymptotic_slope') and value is not None else value
            for key, value in result.items()}


def type_identity(typ):
    # Ownership is deliberately separate from value/bound correspondence.
    return typ.shape, typ.element, typ.storage, typ.pointer


def bound_contract(program, loop):
    formals = {v.uid: i for i, v in enumerate(program.arguments)}
    active, memo, loads = set(), {}, set()
    uniform = True

    def value_key(value):
        nonlocal uniform
        if value is None:
            raise ProofGap('missing_ssa_bound')
        if value.uid in memo:
            return memo[value.uid]
        if value.uid in active:
            raise ProofGap('cyclic_ssa_bound')
        if value.uid in formals:
            return ('formal', formals[value.uid], type_identity(value.typ))
        op = value.producer
        if op is None:
            raise ProofGap('unbound_ssa_bound_argument')
        allowed = (op.opcode.startswith('arith.') or op.opcode in
                   ('tt.addptr', 'tt.get_program_id', 'tt.get_num_programs',
                    'tt.load', 'hcug.buffer_load', 'tt.splat', 'tt.broadcast',
                    'tt.expand_dims', 'tt.reshape', 'tt.trans', 'tt.make_range',
                    'tt.bitcast', 'ttg.convert_layout', 'tt.reduce'))
        if not allowed or op.regions and op.opcode != 'tt.reduce':
            raise ProofGap('unsupported_ssa_bound_producer:'+op.opcode)
        if op.opcode == 'ttg.convert_layout' and len(op.operands) == 1 and type_identity(value.typ) == type_identity(op.operands[0].typ):
            # Ownership conversion preserves logical values, not their price.
            active.add(value.uid)
            key = value_key(op.operands[0])
            active.remove(value.uid); memo[value.uid] = key
            return key
        if 'volatile' in op.text:
            raise ProofGap('volatile_ssa_bound_load')
        if op.opcode in ('tt.load', 'hcug.buffer_load'):
            loads.add(op.uid)
        if op.opcode == 'tt.get_program_id':
            uniform = False
        active.add(value.uid)
        attrs = tuple(sorted((k, repr(v)) for k, v in op.attrs.items() if k not in ('source', 'loc')))
        combiners = []
        for region in op.regions:
            local = {v.uid: ('combiner_argument', i, type_identity(v.typ)) for i, v in enumerate(region.arguments)}
            operations = []
            for index, child in enumerate(region.operations):
                if child.regions or not (child.opcode.startswith('arith.') or child.opcode == 'tt.reduce.return'):
                    raise ProofGap('unsupported_ssa_bound_reduction_combiner:'+child.opcode)
                operands = tuple(local[v.uid] if v.uid in local else value_key(v) for v in child.operands)
                child_attrs = tuple(sorted((k, repr(v)) for k, v in child.attrs.items() if k not in ('source', 'loc')))
                operations.append((child.opcode, operands, tuple(type_identity(v.typ) for v in child.results), child_attrs))
                for output, v in enumerate(child.results):
                    local[v.uid] = ('combiner_result', index, output)
            combiners.append(tuple(operations))
        key = (op.opcode, value.result_index, type_identity(value.typ), attrs,
               tuple(value_key(v) for v in op.operands), tuple(combiners))
        active.remove(value.uid); memo[value.uid] = key
        return key

    if len(loop.bounds) != 3 or any(v is None or v.typ.shape or not v.typ.element.startswith('i') for v in loop.bounds):
        raise ProofGap('non_scalar_integer_for_bounds')
    bounds = tuple(value_key(v) for v in loop.bounds)
    signature = tuple(type_identity(v.typ) for v in program.arguments)
    digest = hashlib.sha256(repr((program.target, program.wave_size, signature, bounds)).encode()).hexdigest()
    return {'ssa_bound_sha256': digest, 'formal_correspondence': 'same typed formal ordinals; SSA producer DAG, not None values',
            'body_and_layout_excluded_from_bound_identity': True,
            'uniform_across_program_ids': uniform, 'bound_load_operations': sorted(loads),
            'legal_trip_domain': 'all nonnegative integers (conservative superset of legal runtime counts)'}


@dataclass
class SymbolicProfile:
    status: str = 'unsupported'
    reasons: list = field(default_factory=list)
    bounds: dict = field(default_factory=dict)
    zero: object = None
    positive: object = None
    obligations: dict = field(default_factory=dict)

    def as_dict(self):
        out = {'status': self.status, 'reasons': self.reasons, 'bound_correspondence': self.bounds,
               'obligations': self.obligations}
        for name, state in (('zero_trip', self.zero), ('positive_trip', self.positive)):
            if state is not None:
                out[name] = {'dependency_tail': state.critical.as_dict(),
                             'resource_demand': {key: value.as_dict() for key, value in sorted(state.demand.items())},
                             'issue_clock': {key: value.as_dict() for key, value in sorted(state.clock.items())},
                             'wave_issue_clock': [{'resource':key[0],'logical_wave':key[1],'time':value.as_dict()} for key,value in sorted(state.wave_clock.items())],
                             'memory_completion': {key: time.as_dict() for key, (time, _) in sorted(state.store.items())},
                             'memory_publication': {key: value.as_dict() for key, value in sorted(state.fence.items())}}
        return out


@dataclass
class SymbolicState:
    critical: MaxAffine = field(default_factory=MaxAffine)
    ready: dict = field(default_factory=dict)
    demand: dict = field(default_factory=dict)
    clock: dict = field(default_factory=dict)
    wave_clock: dict = field(default_factory=dict)
    store: dict = field(default_factory=dict)
    visible: dict = field(default_factory=dict)
    fence: dict = field(default_factory=dict)
    atomic: dict = field(default_factory=dict)


def _validate_stationarity(scheduler, loop):
    hw = scheduler.hw; body = loop.regions[0]
    if len(body.blocks) != 1:
        raise ProofGap('symbolic_body_cfg_not_certified')
    allowed_regions = ('tt.reduce', 'tt.scan')
    if any(o.regions and o.opcode not in allowed_regions for o in body.operations):
        raise ProofGap('nested_symbolic_control_not_certified')
    if any(o.opcode.startswith('cf.') for o in hw.p.operations):
        raise ProofGap('symbolic_cfg_not_certified')
    tainted = {v.uid for v in loop.loop_arguments+loop.results}
    if loop.induction is not None:
        tainted.add(loop.induction.uid)
    # Reader.operations is in structured preorder, so this also covers an
    # epilogue pointer/mask depending on a loop result.
    for op in hw.p.operations:
        if any(v.uid in tainted for v in op.operands):
            tainted.update(v.uid for v in op.results)
    body_ids = {op.uid for op in body.operations}
    sites = []
    for op in hw.p.root.operations+body.operations:
        if op is loop:
            continue
        plan = scheduler.plan(op)
        if plan.unknown:
            raise ProofGap('unpriced_symbolic_plan:'+op.opcode)
        if op.uid in body_ids and (plan.writes or plan.memory_base.startswith('shared:') or 'atomic' in op.opcode):
            raise ProofGap('iteration_memory_feedback_or_publication_not_certified:'+op.opcode)
        if op.opcode == 'arith.select' and op.operands:
            if op.operands[0].uid in tainted:
                raise ProofGap('iteration_dependent_select_not_certified')
            condition = op.operands[0]
            layout = hw.layout(condition.typ)
            for warp in range(hw.p.warps):
                for lane in range(hw.p.wave_size):
                    for reg in range(layout.extent('register')):
                        if known(hw.eval.evaluate(condition, layout.apply(reg, lane, warp))) is None:
                            raise ProofGap('opaque_symbolic_select_not_certified')
        if plan.reads or plan.writes:
            if op.opcode not in ('tt.load', 'tt.store', 'hcug.buffer_load', 'hcug.buffer_store'):
                raise ProofGap('unsupported_symbolic_memory_site:'+op.opcode)
            typ, pointer, mask, _, _ = hw._memory_spec(op)
            geometry_values = [v for v in pointer if v is not None]+([mask] if mask is not None else [])
            if any(v.uid in tainted for v in geometry_values):
                raise ProofGap('iteration_dependent_memory_geometry:'+op.opcode+':line'+str(op.source_line))
            layout = hw.layout(typ)
            for warp in range(hw.p.warps):
                for lane in range(hw.p.wave_size):
                    for reg in range(layout.extent('register')):
                        coord = layout.apply(reg, lane, warp)
                        if mask is not None and known(hw.eval.evaluate(mask, coord)) is None:
                            raise ProofGap('opaque_symbolic_memory_mask:'+op.opcode+':line'+str(op.source_line))
                        address = hw.eval.evaluate(pointer[0], coord)
                        if not isinstance(address, Pointer):
                            raise ProofGap('opaque_symbolic_memory_address')
                        offset = address.offset
                        if pointer[1] is not None:
                            offset = offset.plus(hw.eval.evaluate(pointer[1], coord))
                        if offset.terms:
                            raise ProofGap('symbolic_memory_translation_not_certified:'+op.opcode+':line'+str(op.source_line))
            sites.append({'op': op.opcode, 'ttgir_line': op.source_line,
                          'geometry': 'iteration invariant, fully known offsets/masks; no tensor values supplied'})
    return sites


def _interpret(scheduler, loop, positive, obligations):
    hw = scheduler.hw; state = SymbolicState()
    for arg in hw.p.arguments:
        state.ready[arg.uid] = affine(0)
    for op in hw.p.root.operations:
        issue_operands,fallback_operands,can_read=load_contract(hw,op)
        arrival = maximum(0, *(state.ready.get(v.uid, state.ready.get(v.initial.uid, affine(0)) if v.initial else affine(0)) for v in issue_operands))
        fallback_ready=maximum(0,*(state.ready.get(v.uid,state.ready.get(v.initial.uid,affine(0)) if v.initial else affine(0)) for v in fallback_operands))
        if op is loop:
            if not positive:
                for result, arg in zip(op.results, op.loop_arguments):
                    state.ready[result.uid] = state.ready.get(arg.initial.uid, arrival) if arg.initial else arrival
                state.critical = maximum(state.critical, arrival)
                continue
            origin = arrival.constant_value()
            child_ready = {uid: max(0., time.constant_value()-origin) for uid, time in state.ready.items()}
            imported = SimpleNamespace(ready=child_ready, seed_ready={}, seed_paths={},
                issue_clock={key: max(0., time.constant_value()-origin) for key, time in state.clock.items()},
                wave_clock={key: max(0., time.constant_value()-origin) for key, time in state.wave_clock.items()},
                memory_store={key: (max(0., time.constant_value()-origin), uid) for key, (time, uid) in state.store.items()},
                memory_visible=dict(state.visible), memory_fence_ready={key: max(0., time.constant_value()-origin) for key, time in state.fence.items()},
                memory_store_atomic=dict(state.atomic))
            body = loop.regions[0]
            carry = list(dict.fromkeys(v.uid for v in loop.loop_arguments+body.arguments))
            child = scheduler.schedule(body, initial=child_ready, seeds=carry, initial_state=imported)
            yielded = next((o for o in reversed(body.operations) if o.opcode == 'scf.yield'), None)
            if child.unknown or not yielded or len(yielded.operands) != len(loop.loop_arguments) or len(op.results) != len(loop.loop_arguments):
                raise ProofGap('incomplete_carried_state_or_body_contract')
            recurrence = 0.
            for index, value in enumerate(yielded.operands):
                origins = {uid: depth for uid, depth in child.seed_paths.get(value.uid, {}).items() if uid in carry}
                if any(uid != loop.loop_arguments[index].uid for uid in origins):
                    raise ProofGap('cross_carried_raw_recurrence_not_diagonal')
                recurrence = max(recurrence, *origins.values()) if origins else recurrence
            service = max(service_bounds(child.demand,child.wave_demand,child.wave_unknown_peak,hw.p.warps).values(),default=0.)
            steady = max(recurrence, service)
            elapsed = MaxAffine.linear(steady, child.critical)
            for key, value in child.demand.items():
                state.demand[key] = state.demand.get(key, affine(0))+MaxAffine.linear(value, value)
            for key, time in child.issue_clock.items():
                if child.demand.get(key, 0.) > 0:
                    state.clock[key] = maximum(state.clock.get(key, 0), arrival+MaxAffine.linear(steady, time))
            for key, time in child.wave_clock.items():
                if child.wave_demand.get(key, 0.) > 0:
                    state.wave_clock[key] = maximum(state.wave_clock.get(key, 0), arrival+MaxAffine.linear(steady, time))
            for key, (time, uid) in child.memory_store.items():
                old = state.store.get(key)
                if old is None or old[1] != uid:
                    # Body writes are rejected above; imported outstanding
                    # memory epochs must not be lost at the SCF boundary.
                    raise ProofGap('unexpected_iteration_write_epoch')
                if child.memory_visible.get(key) == uid:
                    fence = child.memory_fence_ready.get(key)
                    if fence is None or fence > child.critical:
                        raise ProofGap('unsupported_symbolic_publication_endpoint')
                    state.visible[key] = uid; state.fence[key] = arrival+fence
                else:
                    state.visible.pop(key, None)
            for result in op.results:
                state.ready[result.uid] = arrival+elapsed
            state.critical = maximum(state.critical, arrival+elapsed)
            obligations.update({'startup_tail': child.critical, 'true_raw_recurrence': recurrence,
                                'iteration_resource_service': service, 'steady_interval': steady,
                                'carried_state': 'diagonal SSA RAW origins; no cross-carried or induction feedback',
                                'body_issue_and_exit': 'final issue clocks shifted by (count-1)*steady; all yielded state retains loop completion',
                                'memory_state': 'no body write/shared/atomic feedback; imported completion/publication survives; epilogue effects scheduled explicitly',
                                'policy': 'existing stationary SCF scheduler envelope, not an independently observed runtime'})
            continue
        plan = scheduler.plan(op)
        published = None; publication_latency = 0.
        if plan.reads and can_read and plan.memory_base in state.store:
            time, writer = state.store[plan.memory_base]
            arrival = maximum(arrival, time, state.fence.get(plan.memory_base, 0))
            if plan.memory_base.startswith('shared:') and hw.p.warps > 1 and ('atomic' not in op.opcode or not state.atomic.get(plan.memory_base, False)) and state.visible.get(plan.memory_base) != writer:
                from .ttgir_hardware import Plan
                barrier = hw.primitive('s_barrier', 'barrier')
                published = plan.memory_base; publication_latency = barrier.latency
                old = plan; plan = Plan().add(barrier).add(old)
                plan.memory_base = old.memory_base; plan.reads = old.reads; plan.writes = old.writes
                state.visible[published] = writer
        start = maximum(arrival, *(state.clock.get(key, 0) for key, quantity in plan.demand.items() if quantity),
                        *(state.wave_clock.get(key, 0) for key, quantity in plan.wave_demand.items() if quantity))
        finish = start+plan.latency
        if published:
            state.fence[published] = start+publication_latency
        for key, quantity in plan.demand.items():
            state.clock[key] = start+quantity/issue_capacity(plan,key,hw.p.warps)
            state.demand[key] = state.demand.get(key, affine(0))+quantity
        for key,quantity in plan.wave_demand.items():
            if quantity:state.wave_clock[key] = start+quantity
        result_finish=maximum(finish,fallback_ready)
        for value in op.results:
            state.ready[value.uid] = result_finish
        if plan.writes and plan.memory_base:
            state.store[plan.memory_base] = (finish, op.uid); state.atomic[plan.memory_base] = 'atomic' in op.opcode
        state.critical = maximum(state.critical, result_finish)
    return state


def build_profile(scheduler):
    profile = SymbolicProfile()
    try:
        root = scheduler.hw.p.root
        loops = [op for op in root.operations if op.opcode in ('scf.for', 'scf.while')]
        if len(root.blocks) != 1 or len(loops) != 1 or loops[0].opcode != 'scf.for':
            raise ProofGap('requires_one_top_level_symbolic_for')
        loop = loops[0]
        if scheduler.hw.eval.loop_count(loop)[0] is not None:
            raise ProofGap('loop_count_already_instantiated')
        if len(loop.regions) != 1:
            raise ProofGap('missing_symbolic_for_body')
        profile.bounds = bound_contract(scheduler.hw.p, loop)
        step = known(scheduler.hw.eval.evaluate(loop.bounds[2]))
        if not isinstance(step, int) or isinstance(step, bool) or step <= 0:
            raise ProofGap('positive_integer_step_not_proven')
        if any(op is not loop and op.regions and op.opcode not in ('tt.reduce', 'tt.scan') for op in root.operations):
            raise ProofGap('other_structured_control_not_certified')
        if profile.bounds['bound_load_operations'] and any(scheduler.plan(op).writes for op in root.operations[:root.operations.index(loop)]):
            raise ProofGap('mutable_loaded_bound_source_not_certified')
        profile.obligations['memory_geometry_sites'] = _validate_stationarity(scheduler, loop)
        profile.positive = _interpret(scheduler, loop, True, profile.obligations)
        profile.zero = _interpret(scheduler, loop, False, profile.obligations)
        profile.status = 'stationary_envelope_certified'
    except ProofGap as exc:
        profile.reasons.append(str(exc))
        profile.zero = profile.positive = None
    return profile


def _aggregate(profiles, name):
    critical = affine(0); demand = {}
    for profile, weight in profiles:
        state = getattr(profile, name)
        critical = critical+state.critical.scale(weight)
        for key, value in state.demand.items():
            demand[key] = demand.get(key, affine(0))+value.scale(weight)
    return critical, demand


def stream_expression(model, profiles, context, name):
    critical, demand = _aggregate(profiles, name)
    service = maximum(0, *(value.scale(1/rational(model._service_capacity(key, context))) for key, value in demand.items()))
    tail = maximum(critical, service)
    return tail+service.scale(max(context.incoming_blocks, 1.)-1)


def compare_profiles(model, baseline, candidate, baseline_context, candidate_context):
    """Discharge loop gaps only for strict sign (or equality) on both domains."""
    out = {'status': 'unsupported', 'prediction_usable': False,
           'scope': 'TTGIR stationary-loop inferred stream envelope; no runtime trip count supplied'}
    try:
        all_profiles = [p for p, _ in baseline+candidate]
        if not baseline or not candidate or any(p.status != 'stationary_envelope_certified' for p in all_profiles):
            raise ProofGap('stationary_profile_obligations_not_discharged')
        keys = {p.bounds['ssa_bound_sha256'] for p in all_profiles}
        if len(keys) != 1:
            raise ProofGap('ssa_bounds_do_not_correspond')
        if any(not p.bounds['uniform_across_program_ids'] for p in all_profiles) and max(len(baseline), len(candidate)) > 1:
            raise ProofGap('nonuniform_symbolic_counts_across_program_domain_not_certified')
        bp = stream_expression(model, baseline, baseline_context, 'positive')
        cp = stream_expression(model, candidate, candidate_context, 'positive')
        bz = stream_expression(model, baseline, baseline_context, 'zero')
        cz = stream_expression(model, candidate, candidate_context, 'zero')
        zero = cz.value(0)-bz.value(0)
        bounds = integer_difference_range(bp, cp)
        eps = rational(1e-9)  # existing model distinguishability, not a new gate
        low, high = bounds['minimum'], bounds['maximum']
        if zero < -eps and high is not None and high < -eps:
            status, usable = 'candidate_better_all_legal_counts', True
        elif zero > eps and low is not None and low > eps:
            status, usable = 'baseline_better_all_legal_counts', True
        elif zero == 0 and low == high == 0:
            status, usable = 'identical_all_legal_counts', True
        elif zero <= 0 and high is not None and high <= 0:
            status, usable = 'candidate_non_worsening_with_possible_ties', False
        elif zero >= 0 and low is not None and low >= 0:
            status, usable = 'baseline_non_worsening_with_possible_ties', False
        else:
            status, usable = 'not_strictly_ordered_over_legal_counts', False
        out.update(status=status, prediction_usable=usable, ssa_bound_sha256=next(iter(keys)),
                   zero_trip_delta=encoded(zero), positive_trip_delta_range=range_dict(bounds),
                   one_iteration_diagnostic_delta=encoded(cp.value(0)-bp.value(0)),
                   baseline_positive_envelope=bp.as_dict(), candidate_positive_envelope=cp.as_dict(),
                   zero_trip_required=True, body_layout_equality_required=False,
                   proof='Bound-corresponding stationary transition, full startup/issue/completion/diagonal RAW obligations, exact integer-envelope extrema including infinity.')
    except ProofGap as exc:
        out['reason'] = str(exc)
    return out


def aggregate_comparisons(differences):
    """Conservative all-count interval for a serial caller's changed stages.

    Stage-local direction proofs cannot simply be added at count=1: a fixed
    epilogue or an opposing symbolic stage may reverse the whole comparison.
    Treating distinct counts as independent is conservative even when they are
    correlated; no undocumented cross-stage count equality is assumed.
    """
    low = high = Fraction(0)
    symbolic_stages = 0
    for diff in differences:
        proof = diff.get('symbolic_loop_comparison')
        interval = diff.get('common_loop_contextual_interval')
        if diff.get('discharged_symbolic_loop_gaps') and interval and interval['interval_certified']:
            symbolic_stages += 1
            a, b = Fraction(interval['minimum']['exact']), Fraction(interval['maximum']['exact'])
        elif diff.get('discharged_symbolic_loop_gaps') and proof and proof['prediction_usable']:
            symbolic_stages += 1
            positive = proof['positive_trip_delta_range']
            zero = Fraction(proof['zero_trip_delta']['exact'])
            a = None if positive['minimum'] is None else min(zero, Fraction(positive['minimum']['exact']))
            b = None if positive['maximum'] is None else max(zero, Fraction(positive['maximum']['exact']))
        else:
            a = b = rational(diff['delta'])
        low = None if low is None or a is None else low+a
        high = None if high is None or b is None else high+b
    eps = rational(1e-9)
    if high is not None and high < -eps:
        status, usable = 'candidate_better_all_stage_counts', True
    elif low is not None and low > eps:
        status, usable = 'baseline_better_all_stage_counts', True
    elif low == high == 0:
        status, usable = 'identical_all_stage_counts', True
    else:
        status, usable = 'serial_stage_sum_not_strictly_ordered', False
    return {'status': status, 'prediction_usable': usable,
            'minimum': None if low is None else encoded(low),
            'maximum': None if high is None else encoded(high),
            'symbolic_stage_count': symbolic_stages,
            'count_correlation_assumed': False,
            'proof': 'Sum of conservative zero/positive all-count stage intervals; fixed changed stages retained; not a sum of guessed count=1 rankings.'}
