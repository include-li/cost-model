"""TTGIR facts and lowering, without the legacy score/scheduling engine."""
from collections import Counter
from dataclasses import replace
from itertools import groupby
import math
from types import SimpleNamespace
from ..storage import identity
from ..models.ttgir.program import TTGIRProgramModel
from ..models.ttgir.ttgir_hardware import HardwareInference
from ..models.ttgir.ttgir_ir import Evaluator, known, SSAValueBinding, Pointer
from ..models.ttgir.geometry import Expr
from ..models.ttgir.ttgir_division import order_integer_quotients
from ..models.ttgir.memory_access import MEMORY_OPS, default_cache
from ..models.ttgir.runtime_estimates import prepare_dependencies, runtime_dependent
from ..models.ttgir.ttgir_pressure import width_adjusted_trace
from ..models.grid_domain import domain_scenes, coordinates, iteration_classes, DomainError, MAX_DOMAIN_CLASSES
from ..plan_inputs import Unscorable
from ..models.static_memory import bind as bind_static_memory,uniform_trip_count
from . import VERSION
from .algebra import Work, Loop, Flow, phases, proved_expansion, work_totals
from .dispatch import WavePlacement, wave_services
from .hardware import Hardware, normalized_services
from .memory import Region, from_geometry, storage_byte_offset
from .source_lds_address import share_lds_read_bases
from .source_lds_read_packing import pack_scalar_lds_reads
from .source_scalar_controls import prove_scalar_controls
from .source_integer_packets import prove_integer_packets
from .source_membar import (large_conversion_at_zero, local_barriers, only_transient_lds,
                           plain_explicit_lds_ceiling, scratch_last_phase)
from .source_frontiers import register_group_budget
from .source_device_packets import attach_memory_packets, expand_memory, expand_mixed_cohort, packet_proof, single_masked_reply_quota
from .source_ticket_packets import ticket_packets
from .source_vmem_response import buffer_replies, masked_cohort_replies, priced_return, scalar_global_reply
from .source_wave_memory import bind_wave_memory
from .source_epilogue import schedule_store_preparation
from .source_register_pointwise import PACKET_POINTWISE, POINTWISE_REGISTERS, expose_register_pointwise
from .source_relative_reads import PrivateReadFrame, repeat_token
from .source_cache_replay import Wire
from .source_l2_feed import buffer_l2_feed_ticks
from .source_circuits import expose_component_circuit
from .source_access import bound_packets, price_buffer_cohort, price_paired_lines
from .source_local_reads import CausalReadWindow, LocalReadWindow, read_words
from .source_read_reuse import ReadScope, immutable_footprint_bound, immutable_load_scopes, read_key
from .source_operand_frontier import expose_frontiers
from .source_view_frontier import expose_register_views
from .source_wave_frontier import expose_wave_frontiers
from .source_store_frontier import expose_store_packets
from .source_smem_packets import combine_entry_smem
from .source_reduce_frontier import expose_register_reductions, paired_widen_add, scaled_weight_product
from .source_packed_arithmetic import loop_pairs, packed_arithmetic, widening_source
from .source_prefetch import (layout_prefetch_body, retime_entry_addresses, retime_entry_scalar_read,
                              retime_loop_entries)
from .source_stream_feed import matched_read, rectangle_for_launch
from .source_launch import price_launch
from .source_fixed_control import (LoopVisits, MAX_REPLAY_PATHS, control_shape, freeze_control,
                                   loop_segments, rebind_control, unbound_control_shape)
from .source_loop_control import retained_for_control, synchronous_tensor_recurrence
from .control import condition, flow, loop_bindings, incoming_values, prepare_loop_bindings
from .source_grid import AccessWindow, resident_capacity
from ..models.ttgir.ttgir_integer_loops import resolve as fixed_integer_loop
from ..models.ttgir.ttgir_while import analyze_while


POLICY = dict(runtime_data_estimates=True, sample_loop_geometry=True,
              nonlinear_runtime_value_atoms=True)
_UNCHECKED_CONTROL = object()


def _region_operations(region):
    for op in region.operations:
        yield op
        for child in op.regions:
            yield from _region_operations(child)


def _unbound_loop(op):
    return Unscorable('Loop count depends on runtime tensor contents', 'runtime_data_dependent_control',
                      {'line': op.source_line, 'operation': op.opcode})


def check_control(program, instance, grid):
    """Reject unbounded dynamic repetition, not finite conditional work.

    An unknown finite branch has a structural execution envelope. It is not
    evidence that layouts cannot be compared. No payload or branch likelihood
    is substituted: extraction records and prices the feasible acyclic paths.
    """
    if grid is not None and not math.prod(grid):
        return
    prepare_dependencies(program)
    cache=getattr(program,'control_checks',None)
    if cache is None:cache={};program.control_checks=cache
    key=identity((instance,grid,getattr(program,'analysis_policy',{})))
    if key in cache:return cache[key]
    from ..execution import control_failure_facts
    static_memory = bind_static_memory(instance)
    failures = control_failure_facts() if static_memory is None else None
    failure_shape = unbound_control_shape(program, instance) if failures else None
    if failure_shape is not None:
        signature, sites = failure_shape
        failure_key = key, signature
        if failure_key in failures:
            uid = sites[failures[failure_key]]
            failures.move_to_end(failure_key)
            raise _unbound_loop(next(op for op in program.operations if op.uid == uid))
    evaluator = Evaluator(program, instance.get('sizes', {}), coordinates(None, grid or (1,)), grid or (1,),
                          static_memory=static_memory)
    # Only the exhaustive fallback supplies a launch-wide visit count. Local
    # address inference still needs a common induction range for each site.
    envelope = {}
    visits = Counter()
    branch_outcomes = {}
    collect = False
    nested_series = False
    retain_paths = True
    unbound_upper = None

    def walk(region, ev, repetitions=1, path=None):
        nonlocal nested_series, retain_paths, unbound_upper
        if len(region.blocks)>1:
            if collect:
                retain_paths = False
            _,_,_,reachable,_,_=flow(region,ev)
            operations=[op for block in region.blocks if block in reachable for op in region.blocks[block]]
        else:operations=region.operations
        for op in operations:
            if not retain_paths:
                path = None
            if collect:
                visits[op.uid] += repetitions
            predicate = None
            if op.opcode in ('scf.if', 'cf.cond_br', 'scf.condition') and op.operands:
                predicate = op.operands[0]
            if op.opcode in ('scf.for', 'scf.while'):
                count, proof = ev.loop_count(op)
                bounds = proof.get('bounds', ())
                if count is None and op.opcode == 'scf.for':
                    count, proof = uniform_trip_count(ev, op)
                dependencies = list(op.bounds)
                if op.opcode == 'scf.while':
                    dependencies += [term.operands[0] for child in op.regions for term in child.operations
                                     if term.opcode == 'scf.condition' and term.operands]
                if count is None and any(runtime_dependent(value) for value in dependencies):
                    if (failures is not None and op.opcode == 'scf.for' and len(bounds) == 3
                            and type(bounds[0]) is int and bounds[1] is None and type(bounds[2]) is int and bounds[2] > 0
                            and runtime_dependent(op.bounds[1])):
                        unbound_upper = op.uid
                    raise _unbound_loop(op)
                if op.opcode == 'scf.while' and count is not None:
                    plan, _ = analyze_while(ev, op)
                    if collect:
                        envelope[op.uid] = None  # The fixed-for template cannot represent two regions.
                        retain_paths = False
                    indices = range(count) if plan.states is not None else (None,)
                    bounds = dict(getattr(ev, 'symbol_bounds', {}))
                    bounds[plan.token(op, ev)] = (0, max(0, count - 1))
                    for index in indices:
                        before = ev.fork(plan.before_bindings(op, ev, index),
                                         ev.evaluation_epoch + ((op.uid, 'while-before', index),))
                        before.symbol_bounds = bounds
                        times = repetitions * (count if index is None else 1)
                        walk(op.regions[0], before, times)
                        after = before.fork(plan.after_bindings(op, before))
                        after.symbol_bounds = bounds
                        walk(op.regions[1], after, times)
                    final = ev.fork(plan.before_bindings(op, ev, count),
                                    ev.evaluation_epoch + ((op.uid, 'while-exit', count),))
                    final.symbol_bounds = bounds
                    walk(op.regions[0], final, repetitions)
                    continue
                if collect:
                    bounds = tuple(known(v) for v in proof.get('bounds', ()))
                    prior = envelope.get(op.uid, ())
                    if (count is None or op.opcode != 'scf.for' or len(bounds) != 3 or
                            not all(type(v) is int for v in bounds) or prior is None or
                            prior and (prior[1][0], prior[1][2]) != (bounds[0], bounds[2])):
                        envelope[op.uid] = None
                    elif not prior or count > prior[0]:
                        envelope[op.uid] = (count, bounds)
                if count == 0:
                    if path is not None:
                        path.append(LoopVisits(op.uid, ()))
                    continue
                if count is not None:
                    if any(child_op.opcode in ('scf.for', 'scf.while')
                           for child in op.regions for child_op in _region_operations(child)):
                        resolved = fixed_integer_loop(ev, op, count, proof)
                        if resolved is not None:
                            if collect:
                                nested_series = True
                            iterations = [] if path is not None else None
                            for i, bindings in enumerate(resolved.states):
                                child_ev = ev.fork(bindings, ev.evaluation_epoch+((op.uid, 'control', i),))
                                children = [] if iterations is not None else None
                                for child in op.regions:
                                    walk(child, child_ev, repetitions, children)
                                if children is not None:
                                    iterations.append(tuple(children))
                            if iterations is not None and retain_paths:
                                path.append(LoopVisits(op.uid, loop_segments(iterations)))
                            continue
                    bindings,bounds,_=loop_bindings(program,op,ev,count,proof)
                    child_ev=ev.fork(bindings,ev.evaluation_epoch+((op.uid,'control'),))
                    child_ev.symbol_bounds=bounds
                    children = [] if path is not None else None
                    for child in op.regions:
                        walk(child, child_ev, repetitions * count, children)
                    if children is not None and retain_paths:
                        path.append(LoopVisits(op.uid, ((count, (tuple(children),)),)))
                    continue
            if op.opcode == 'scf.if' and predicate is not None:
                value = condition(predicate,ev)
                if collect and branch_outcomes.setdefault(op.uid, value) != value:
                    branch_outcomes[op.uid] = None
                if collect and branch_outcomes[op.uid] is None:
                    retain_paths = False
                if value is not None:
                    index = 0 if value else 1
                    if index < len(op.regions):
                        walk(op.regions[index], ev, repetitions, path if retain_paths else None)
                    continue
            for child in op.regions:
                walk(child, ev, repetitions, path if retain_paths else None)
    certificate = None
    try:
        walk(program.root, evaluator)
    except Unscorable as error:
        if unbound_upper is not None:
            if not failures:
                failure_shape = unbound_control_shape(program, instance)
            if failure_shape is not None:
                signature, sites = failure_shape
                if len(failures) >= 64:
                    failures.popitem(last=False)
                failures[key, signature] = sites.index(unbound_upper)
        if error.code != 'runtime_data_dependent_control' or evaluator.static_memory is None:
            raise
        if math.prod(grid or (1,)) > MAX_DOMAIN_CLASSES:
            raise
        from ..execution import control_facts
        shared = control_facts()
        form = control_shape(program) if shared is not None else None
        reusable = (form[0], key) if form is not None else None
        if reusable is not None and reusable in shared:
            shared.move_to_end(reusable)
            certificate = rebind_control(shared[reusable], *form[1:])
        else:
            collect = True
            paths = Counter()
            for point in range(math.prod(grid or (1,))):
                path = [] if retain_paths else None
                walk(program.root, Evaluator(program, instance.get('sizes', {}), coordinates(point, grid or (1,)),
                                             grid or (1,), static_memory=evaluator.static_memory), path=path)
                if retain_paths:
                    paths[tuple(path)] += 1
                    retain_paths = len(paths) <= MAX_REPLAY_PATHS
            valid = nested_series and all(row is not None for row in envelope.values())
            certificate = SimpleNamespace(
                loops=envelope if valid else {},
                visits={op.uid: visits[op.uid] for op in program.operations} if valid else {},
                branches={uid: value for uid, value in branch_outcomes.items() if value is not None} if valid else {},
                paths=dict(paths) if valid and retain_paths else {},
            )
            if reusable is not None and valid:
                if len(shared) >= 64:
                    shared.popitem(last=False)
                shared[reusable] = freeze_control(certificate, *form[1:])
    if len(cache) >= 64:
        cache.pop(next(iter(cache)))
    cache[key]=certificate
    return certificate


class SourceModel(TTGIRProgramModel):
    VERSION = VERSION

    def __init__(self, calibration):
        super().__init__(calibration)
        self.cal = Hardware(self.cal)
        self.analysis_policy = dict(POLICY)

    def kernel(self, record, instance, *, program=None):
        if program is None:
            program = self.program(record)
        policy = tuple(sorted(getattr(program, 'analysis_policy', {}).items()))
        if program.resource_estimate is None or getattr(program, 'resource_estimate_policy', None) != policy:
            program.resource_estimate = Inference(program, self.cal).analyze_resources()
            program.resource_estimate_policy = policy
        return program, SimpleNamespace(resources=dict(program.resource_estimate.estimate),
                                        pressure_recipe=program.resource_estimate.pressure_recipe, hashes=program.hashes, metadata={})


class Inference(HardwareInference):
    bind_vmem_return_geometry = True
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.eval.static_memory = bind_static_memory(self.instance)
        self.mechanism_facts = {}
        from ..models.memory_service import active_compute_units
        self.active_cus = active_compute_units(self.cal, self.eval.grid)
        self.local_read_window = None
        self.causal_read_window = None
        self.prime_stores = None
        self.paired_reads = False
        self.buffer_cohort_capacity = 0
        self.private_read_frame = None

    def runtime_context(self, bindings, evaluation_epoch):
        child = super().runtime_context(bindings, evaluation_epoch)
        child.local_read_window = child.causal_read_window = None
        child.prime_stores = set() if self.prime_stores is not None else None
        return child

    def clear_read_history(self):
        self.causal_read_window = None
        if self.prime_stores is not None:
            self.prime_stores.clear()

    def cache_scene(self, base):
        return 'HBM', {'evidence': 'backing_memory_without_reuse_proof',
                       'capacity_source': self.cal.cache_knees['source']}

    def credit_return(self, plan, scene, witness):
        # Reprice only a measured RAW tail. Cache service is a separate
        # channel decision and is not paid a second time here.
        response = priced_return(self, plan, scene)
        if response is None or response[0] >= plan.latency:
            return plan
        latency, source = response
        cold = plan.latency if plan.cold_raw is None else plan.cold_raw
        proof = dict(witness, scene=scene, previous_raw_ticks=cold,
                     proved_cu_raw_ticks=latency, timing_source=source)
        return replace(plan, latency=latency, cold_raw=cold,
                       geometry=[*(row for row in plan.geometry if 'local_read_return' not in row),
                                 {'local_read_return': proof}])

    def bound_plan(self, op):
        """A cached hardware template has no observed read/write history.

        Bind proofs only while visiting the current operation. In particular,
        a recursive lowering query (e.g. FMA pricing a product) must not
        mark any read complete or publish a store a second time.
        """
        self.memory_frame = {'operation': op, 'evaluator': self.eval} if op.opcode in MEMORY_OPS else None
        try:
            return self._bind_plan(op)
        finally:
            self.memory_frame = None

    def _bind_plan(self, op):
        plan = self.plan(op)
        window, causal = self.local_read_window, self.causal_read_window
        local = window is not None and not window.disabled
        base = plan.memory_base
        device_effect = (plan.reads or plan.writes) and not base.startswith('shared:')
        traffic = sum(charge.bytes for charge in plan.backing_charges)
        scalar_cache = bool(plan.lookups) and all(row['kind'] == 'smem' for row in plan.lookups)
        unknown = device_effect and (not base or not traffic) and not scalar_cache
        inputs, outputs = tuple(v.uid for v in op.operands), tuple(v.uid for v in op.results)
        words = load = None
        if device_effect and base and op.opcode in MEMORY_OPS:
            typ, _, _, _, _ = self._memory_spec(op)
            region = from_geometry(base, plan.geometry, self.instance, element_bytes=typ.bytes)
            plan = replace(plan, bound_region=(typ.bytes, region))
            if self.buffer_cohort_capacity:
                plan = price_buffer_cohort(self, op, plan, region, typ.bytes)
            witness, paired = bound_packets(self, op, plan, local_return=local, paired_reads=self.paired_reads,
                                            prime_stores=self.prime_stores, storage=region.storage)
            if witness is not None:
                plan = replace(plan, access_packets=witness)
                if paired is not None:
                    plan = price_paired_lines(self, plan, paired)
                if witness.kind == 'buffer_load':
                    words = read_words(region, witness.packets, op.source_line)
            if (causal is not None and plan.reads and not plan.writes and traffic and default_cache(op)
                    and region.complete and not any(row.get('unknown_control') for row in plan.geometry)):
                argument = self.arguments.get(base)
                align = math.gcd(64, getattr(argument, 'alignment', 1), storage_byte_offset(self.instance, base, typ.bytes))
                load = region, align, op.source_line
                proof = causal.price(region, inputs)
                if proof is not None:
                    plan = self.credit_return(plan, 'L2', proof)
        if causal is not None:
            if unknown or device_effect and plan.writes:
                self.causal_read_window = CausalReadWindow()
            else:
                causal.observe(op.uid, inputs, outputs, load)
        if local:
            proof = window.price(words) if not unknown and window.prefix + traffic <= window.capacity else None
            if proof is not None:
                plan = self.credit_return(plan, 'L1', proof)
            # An ordered store consumes its data before publication. A plain
            # barrier with no operand path never primes a VMEM return.
            phases = plan.ordered_phases
            publish = bool(phases and any(part.barriers for part in phases[1:]) and
                           any(r['kind'] == 'lds_store' for r in phases[0].lookups))
            window.observe(op.uid, inputs, outputs, traffic=traffic, unknown=unknown,
                           write=device_effect and plan.writes, load=words, publish=publish)
        return plan


def _facts(details):
    from ..execution import shadow_enabled
    result = {'details': details, 'operations': [], 'loops': [], 'instructions': Counter(),
              'primitives': set(), 'widths': set(), 'banks': set(), 'conditional_controls': []}
    if shadow_enabled():
        result['approximation_kinds'] = set()
        result['price_evidence'] = set()
    return result


def _merge_facts(target, rows, instruction_counts=None):
    """Path envelope for counts; union diagnostic locations and mechanisms."""
    for field in ('primitives','widths','banks'):
        target[field].update(value for row in rows for value in row[field])
    if 'approximation_kinds' in target:
        for field in ('approximation_kinds', 'price_evidence'):
            target[field].update(value for row in rows for value in row[field])
    for field in ('operations','loops','conditional_controls','local_read_returns','read_line_bursts','loop_entry_layouts'):
        values = [value for row in rows for value in row.get(field, ())]
        if values:
            target.setdefault(field, []).extend(values)
    if instruction_counts is None:
        instruction_counts={opcode:max(row['instructions'].get(opcode,0.) for row in rows)
                            for opcode in {key for row in rows for key in row['instructions']}}
    target['instructions'].update(instruction_counts)


def local_services(hw, plan, waves, wave_limits):
    amounts = normalized_services(plan, waves, wave_limits=wave_limits, contract=hw.cal.contract)
    # Source packet plans include device service multiplied by active CUs.
    # A local consumer waits on its own request only. Whole-grid occupation
    # is composed after CTA replay, without duplicating it in every clock.
    active_cus = getattr(hw, 'active_cus', None) or 1
    return {key: ticks / active_cus if key.startswith('MEMORY_') else ticks
            for key, ticks in amounts.items()}


def backing_bytes(work):
    result = Counter()
    for charge in work.backing_charges:
        result[charge.port] += charge.bytes
    return result


def backing_read_alignment(hw, base):
    """Translate alignment on a formal argument back to the ABI storage base."""
    argument = hw.arguments.get(base)
    if argument is None:
        return 1
    offset = storage_byte_offset(hw.instance, base, argument.typ.loaded().bytes)
    return math.gcd(argument.alignment, offset)


def packet_read_geometry(hw, op, plan):
    # One geometry row per register group; inactive groups do not emit a
    # packet. Never divide a whole-operation address span into fake packets.
    rows = {r['register_group']: r for r in plan.geometry if 'register_group' in r and 'waves' in r}
    base = plan.memory_base
    argument = hw.arguments.get(base)
    if argument is None:
        return ()
    alignment = backing_read_alignment(hw, base)
    scopes = getattr(hw, 'immutable_read_scopes', {})
    width = argument.typ.loaded().bytes
    result = []
    for packet in plan.issue_packets:
        geometry = rows.get(packet['register_group'])
        if geometry is None:
            result.append((None, None, 0))
        else:
            region = from_geometry(base, [geometry], hw.instance, element_bytes=width)
            key = read_key(op, region, [geometry], scopes, alignment=alignment)
            frame = getattr(hw, 'private_read_frame', None)
            private_scope = key is not None and scopes[op.uid] & ReadScope.CTA
            proof = (frame.project(op, region, hw.eval.pid, alignment)
                     if frame is not None and (key is None or private_scope) else None)
            private = proof if private_scope else None
            result.append((key, private, proof.line_bound() if proof is not None else 0))
    return tuple(result)


def replay_work(hw, op, plan, inputs, outputs):
    services = local_services(hw, plan, hw.service_waves, False)
    issue = local_services(hw, plan, hw.p.warps, True)
    price_rows = [row['price'] for row in plan.lookups if row.get('price')]
    scalar_instructions = 1
    if (getattr(hw, 'source_wave_dispatch', False) and issue.keys() == {'SALU'}
            and not (plan.reads or plan.writes or plan.barriers) and len(plan.lookups) == 1):
        row, = plan.lookups
        count = float(row['inferred_instructions_per_wave'])
        if row['issued_waves'] == hw.p.warps and count.is_integer() and count > 1:
            scalar_instructions = int(count)
    atomic = 'LDS_ATOMIC_SHARED' in services
    if atomic:
        # The isolated last-enqueue endpoint is a CTA issue bound. Do not
        # reserve that measured span again as CU-wide atomic bank service.
        enqueue = max((row.get('atomic_burst_contract', {}).get('measured_last_issue_delta_ticks', 0.)
                       for row in plan.lookups), default=0.)
        if enqueue:
            issue['LGKM'] = max(enqueue, issue.get('LGKM', 0.))

    def uniform(field):
        values = {row[field] for row in price_rows if row.get(field)}
        return next(iter(values)) if len(values) == 1 else 'mixed'

    if any(not math.isfinite(x) or x < 0 for x in (plan.latency, *services.values())):
        raise Unscorable('Invalid primitive cost', 'invalid_cost_domain')
    control = op.opcode in ('cf.br', 'cf.cond_br')
    region = ''
    if plan.memory_base:
        argument = hw.arguments.get(plan.memory_base)
        width = argument.typ.loaded().bytes if argument is not None else 1
        bound = getattr(plan, 'bound_region', None)
        region = (bound[1] if bound is not None and bound[0] == width else
                  from_geometry(plan.memory_base, plan.geometry, hw.instance, element_bytes=width))
    elif (plan.reads or plan.writes) and op.opcode in MEMORY_OPS:
        _, (pointer, _), _, _, _ = hw._memory_spec(op)
        region = Region('shared:?' if pointer.typ.address_space == 3 else 'global:?')
    # LDS and SMEM share the gfx936 LGKM counter. An aggregate plan is
    # represented by its latest completion; this is sufficient for cnt(0),
    # but not for claiming a candidate's exact partial wait instruction.
    request = 'lgkm' if atomic or plan.counter == 'lgkm' or services.get('LDS_MEMORY', 0.) or issue.get('LGKM', 0.) else ''
    barrier = bool(plan.barriers)
    publication = barrier and bool(price_rows) and all(row.get('kind') == 'barrier' for row in plan.lookups)
    storage = getattr(region, 'storage', '')
    explicit_shared = isinstance(storage, str) and storage.startswith('shared:') and not storage.endswith(':?')
    if storage.startswith('global:') and not storage.endswith(':?'):
        for geometry in plan.geometry:
            if 'atomic_fixed_byte_offset' in geometry:
                displacement = storage_byte_offset(hw.instance, plan.memory_base, 4)
                byte = displacement + geometry['atomic_fixed_byte_offset']
                port = f'MEMORY_ATOMIC_WORD:{storage}:{byte}'
                amount = geometry['atomic_device_port_ticks']
                services[port] = services.get(port, 0.) + amount
                issue[port] = issue.get(port, 0.) + amount
    wire = None
    replies = feed_ticks = ()
    if plan.backing_charges and not explicit_shared:
        by_port = backing_bytes(plan)
        count = sum(by_port.values())
        tail = max([plan.latency, *[v for k, v in issue.items() if k.startswith('MEMORY_')]])
        witness = plan.access_packets
        if count and count == int(count):
            if len(by_port) > 1:
                # A burst already assigned to several ports cannot be priced
                # once more as an HBM request eligible for store priming.
                wire = Wire(int(count), tail, port_bytes=tuple(by_port.items()))
            elif witness is not None and isinstance(region, Region) and region.complete:
                wire = Wire(int(count), tail, witness.kind, witness.alignment, witness.packets)
            else:
                wire = Wire(int(count), tail)
            key, scope = None, ReadScope.LAUNCH
            alignment = backing_read_alignment(hw, plan.memory_base)
            if len(by_port) == 1 and 'MEMORY_HBM' in by_port and plan.reads and not plan.writes:
                scopes = getattr(hw, 'immutable_read_scopes', {})
                key = read_key(op, region, plan.geometry, scopes, alignment=alignment)
                if key is not None:
                    scope = scopes[op.uid]
            frame = getattr(hw, 'private_read_frame', None)
            footprint = (frame.project(op, region, hw.eval.pid, alignment, capacity_only=True)
                         if frame is not None and len(by_port) == 1 and (key is None or scope & ReadScope.CTA)
                         else None)
            if key is not None or footprint is not None:
                wire = replace(wire, read_key=key, read_scope=scope,
                               immutable_l2_bytes=0 if scope & ReadScope.CTA else immutable_footprint_bound(key),
                               private_projection=footprint if scope & ReadScope.CTA else None,
                               l2_line_bound=footprint.line_bound() if footprint is not None else 0)
                if plan.reads and not plan.writes and 'MEMORY_HBM' in by_port and len(by_port) == 1:
                    feed_ticks = buffer_l2_feed_ticks(hw, op, plan)
                    if feed_ticks and all(feed_ticks):
                        wire = replace(wire, l2_feed_ticks=math.fsum(feed_ticks))
            if plan.cold_raw is None:
                replies = buffer_replies(hw, op, plan)
            if len(replies) == 1 and set(services) == {'VMEM', 'MEMORY_HBM'}:
                packet = plan.issue_packets[0]
                if 'address_setup' not in packet:
                    report, hot = replies[0]
                    wire = wire.with_buffer_reply(report, hot, issue.get('MEMORY_HBM', 0.))
            elif (op.opcode == 'tt.load' and wire.read_key is not None and plan.cold_raw is None
                  and set(services) == {'VMEM', 'MEMORY_HBM'}):
                report, hot = scalar_global_reply(hw, op, plan)
                if report:
                    wire = replace(wire, report_kind=report, l2_reply_ticks=hot)
    store_ack = False
    if plan.writes and op.opcode in ('hcug.buffer_store', 'tt.store') and hw.p.target == 'hip:gfx936':
        store_prices = [row for row in plan.lookups if row['kind'] == 'vmem_store']
        store_ack = (default_cache(op) and bool(store_prices)
                     and all('completion_contract' in row for row in store_prices))
    work = Work(plan.latency, services, inputs, outputs, region if not plan.oob_buffer_report else '',
                plan.reads and not plan.oob_buffer_report, plan.writes,
                barrier, op.source_line, issue=issue, in_order=control, gate=control or publication,
                request=request, waits=(('lgkm', 0),) if publication else (),
                completion={key: value for key, value in issue.items()
                            if key.startswith('MEMORY_') or key in ('LDS_MEMORY', 'LDS_ATOMIC_SHARED', 'VMEM_ATOMIC_CU')},
                issue_scope=uniform('issue_scope'), service_scope=uniform('service_scope'),
                counter=uniform('counter'), lds_completion_tail=plan.lds_completion_tail,
                shared_allocations=(storage,) if explicit_shared else (),
                barrier_scope='lds_publication' if publication else '', source_operation=op.uid,
                wire=wire, cold_raw=plan.cold_raw, backing_charges=plan.backing_charges,
                oob_buffer_report=plan.oob_buffer_report,
                vmem_store_ack=store_ack,
                cache_fill_then_reuse=(wire is not None and bool(wire.port_bytes)
                                       and any('buffer_cohort_fill' in row for row in plan.geometry)),
                wave_services=wave_services(plan, hw.p.warps),
                scalar_instructions=scalar_instructions,
                relaxed_lds_atomic=(getattr(hw, 'tle_membar', False) and explicit_shared and atomic
                                    and op.opcode == 'tt.atomic_rmw' and op.attrs.get('atomic_order') == 'relaxed'
                                    and op.attrs.get('atomic_scope') == 'cta'),
                atomic_wave_release=plan.atomic_wave_release)
    if explicit_shared and plan.ticket_store is not None:
        if storage == f'shared:{plan.ticket_store.destination}':
            work.lds_ticket_packets = ticket_packets(hw, plan)
            work.ticket_store_bank_guard = True
    if plan.component_circuit is not None:
        work.device_expansion = expose_component_circuit(work, op.uid, plan.component_circuit)
    if plan.mixed_shuffle_pipeline and getattr(hw, 'source_operand_frontiers', False):
        prepare, transfer, wait, finish = plan.mixed_shuffle_pipeline
        pre = ('shuffle-preselect', op.uid)
        issued, returned, waited = (('shuffle-' + phase, op.uid) for phase in ('issued', 'return', 'wait-issued'))
        setup = replay_work(hw, op, prepare, inputs, (pre,))
        shuffle = replace(replay_work(hw, op, transfer, (pre,), (returned,)), issue_results=(issued,))
        wait_issue = replay_work(hw, op, wait, (issued,), (waited,))
        select = replay_work(hw, op, finish, (returned, waited), outputs)
        work.device_expansion = proved_expansion(work, (setup, shuffle, wait_issue, select), 'shuffle_lgkm_pipeline')
    if plan.independent_shuffle_index and getattr(hw, 'source_operand_frontiers', False):
        # The lane byte index comes from the ABI thread ID, not the payload.
        # Keep it as an independent input of the real DS request.
        index, transfer = plan.independent_shuffle_index
        lane_address = ('shuffle-byte-index', op.uid)
        address = replay_work(hw, op, index, (), (lane_address,))
        shuffle = replay_work(hw, op, transfer, (*inputs, lane_address), outputs)
        work.device_expansion = proved_expansion(work, (address, shuffle), 'shuffle_byte_index')
    if (getattr(hw, 'source_operand_frontiers', False) and not explicit_shared
            and op.opcode in ('tt.load', 'hcug.buffer_load')
            and (plan.mixed_cohort_quota is not None or packet_proof(plan) is not None
                 or single_masked_reply_quota(work, plan, replies) is not None)):
        charges = [(local_services(hw, packet['plan'], hw.service_waves, False),
                    local_services(hw, packet['plan'], hw.p.warps, True)) for packet in plan.issue_packets]
        owners = tuple(wave_services(packet['plan'], hw.p.warps) for packet in plan.issue_packets)
        prep = tuple(replay_work(hw, op, packet['address_setup'], inputs,
                                 (('packet_address', op.uid, i),)) if 'address_setup' in packet else None
                     for i, packet in enumerate(plan.issue_packets))
        read_rows = packet_read_geometry(hw, op, plan) if work.wire and (work.wire.read_key is not None
                                                                       or work.wire.l2_line_bound) else ()
        if plan.mixed_cohort_quota is not None:
            expansion = expand_mixed_cohort(work, op, plan, charges, wave_claims=owners, address_setup=prep,
                                            l2_replies=masked_cohort_replies(hw, op, plan))
        else:
            expansion = expand_memory(work, op, plan, charges, wave_claims=owners, address_setup=prep,
                                      read_keys=tuple(k for k, _, _ in read_rows) if work.wire and work.wire.read_key is not None else (),
                                      replies=replies, private_projections=tuple(p for _, p, _ in read_rows),
                                      l2_line_bounds=tuple(b for _, _, b in read_rows), l2_feed_ticks=feed_ticks)
        work = attach_memory_packets(work, expansion)
        scene = getattr(hw, 'strided_feed', None)
        if scene is not None and work.device_expansion:
            work.stream_feed = matched_read(hw, scene, op, plan)
    return bind_wave_memory(hw, work, op, plan, alignment) if wire is not None else work


def private_work(hw, op, words, inputs, outputs, store):
    """Price an unproved private-cache scene via independent VMEM primitives.

    A private dword is lane-interleaved within a wave on gfx936. One grouped
    transfer per slot/wave is the conservative scalar lowering. No backend
    slot width, L2 residency or actual spilled instruction is assumed.
    """
    opcode = 'scratch_store_dword' if store else 'scratch_load_dword'
    price = hw.cal.vmem(opcode, 4, 'HBM', store)
    requests = words * hw.p.warps
    occupancy = requests * price.interval
    budget = {'VMEM':occupancy / hw.cal.contract.issue_capacity('VMEM', hw.service_waves)}
    issue = {'VMEM':max(words * price.interval, occupancy / hw.cal.contract.issue_capacity('VMEM', hw.p.warps))}
    channel, ticks, _ = hw.cal.memory_service_contract.bound(requests * hw.p.wave_size * 4,
        'store' if store else 'load', 'HBM', 1)
    budget[channel] = issue[channel] = ticks
    tail = price.latency + (words - 1) * price.interval
    return Work(tail, budget, inputs, outputs, Region('global:private-cta'), not store, store,
                source=op.source_line, source_operation=op.uid, issue=issue, issue_scope='simd_issue',
                service_scope='device_shared', counter='vmem')


def scalar_narrow_load(op, plan):
    if op.opcode not in ('tt.load', 'hcug.buffer_load', 'ttg.local_load') or len(op.results) != 1:
        return False
    typ = op.results[0].typ
    if not typ.shape or typ.bytes >= 4:
        return False
    if op.opcode == 'ttg.local_load':
        kind = 'lds_load'
        narrow = ('ds_read_u8', 'ds_read_i8', 'ds_read_b8',
                  'ds_read_u16', 'ds_read_i16', 'ds_read_b16')
    else:
        kind = 'vmem_load'
        narrow = ('ubyte', 'sbyte', 'ushort', 'sshort')
    loads = [row['primitive'] for row in plan.lookups if row.get('kind') == kind]
    return bool(loads) and all(name.endswith(narrow) for name in loads)



def restore_cold_reads(nodes):
    restored = []
    for node in nodes:
        if isinstance(node, Loop):
            node = replace(node, body=restore_cold_reads(node.body))
        elif isinstance(node, Flow):
            node = Flow(tuple((key, restore_cold_reads(body), parents) for key, body, parents in node.blocks))
        elif node.cold_raw is not None:
            node = replace(node, latency=node.cold_raw, cold_raw=None)
        restored.append(node)
    return restored

def materialization_pressure(hw, nodes, evidence):
    recipe=getattr(hw, 'pressure_recipe', None)
    if recipe is None:
        return nodes, None
    scalar=getattr(hw,'scalar_pressure_loads',())
    capacity = hw.cal.contract.single_cta_vgpr_capacity(hw.p.warps)
    events=width_adjusted_trace(hw.p,recipe,scalar,capacity)
    if not events:
        return nodes, None
    private = {}

    def transfer(op, event, inputs, outputs, store):
        words = sum(count for _, count in event)
        work = private_work(hw, op, words, inputs, outputs, store)
        private[id(work)] = {'stores' if store else 'reloads': words}
        return work

    def project(body):
        out = []
        for uid, batch in groupby(body, key=lambda node: node.source_operation if isinstance(node, Work) else None):
            group = list(batch)
            pressure = events.get(uid)
            if pressure is None:
                for node in group:
                    if isinstance(node, Loop):
                        node = replace(node, body=project(node.body))
                    elif isinstance(node, Flow):
                        node = Flow(tuple((key, project(arm), parents) for key, arm, parents in node.blocks))
                    out.append(node)
                continue
            op = SimpleNamespace(uid=uid, source_line=group[0].source)
            prerequisite = ()
            if pressure.before:
                prerequisite = (('pressure-eviction', uid),)
                out.append(transfer(op, pressure.before, tuple(v for v, _ in pressure.before), prerequisite, True))
            if pressure.reloads:
                done = (('pressure-refill', uid),)
                out.append(transfer(op, pressure.reloads, prerequisite, done, False))
                prerequisite = done
            if prerequisite:
                # Split requests must keep any newly exposed register dependency.
                group[0] = replace(group[0], inputs=group[0].inputs + prerequisite, device_expansion=None)
            out.extend(group)
            if pressure.after:
                inputs = group[-1].outputs + tuple(v for v, _ in pressure.after)
                out.append(transfer(op, pressure.after, inputs, (), True))
        return out

    out = project(nodes)
    if not private:
        return nodes, None
    pressure_summary = {'stores': 0, 'reloads': 0, **work_totals(out, measure=lambda work: private.get(id(work), {})),
                        'scalar_memory_results': len(scalar)}
    for key, opcode in (('stores', 'scratch_store_dword'), ('reloads', 'scratch_load_dword')):
        if pressure_summary[key]:
            evidence['instructions'][opcode] += pressure_summary[key] * hw.p.warps
            evidence['primitives'].add(opcode)
    # The L1 witness counted all visible VMEM traffic before this pass.
    # Synthetic private requests are additional traffic, so withdraw the
    # short return latency rather than treating it as prefix-proved.
    out = restore_cold_reads(out)
    evidence.pop('local_read_returns', None)
    for row in evidence['operations']:
        returns = [item['local_read_return'] for item in row['geometry'] if 'local_read_return' in item]
        if returns:
            row['latency'] = returns[0]['previous_raw_ticks']
            row['geometry'] = [item for item in row['geometry'] if 'local_read_return' not in item]
    return out, pressure_summary


def extract_while(hw, op, evidence, multiplier):
    plan, proof = analyze_while(hw.eval, op)
    if plan is None:
        raise Unscorable('Loop trip count is not bound by the instance', 'unbound_loop_count', proof)
    before_region, after_region = op.regions
    count = plan.count
    hw.clear_read_history()
    bounds = dict(getattr(hw.eval, 'symbol_bounds', {}))
    bounds[plan.token(op, hw.eval)] = (0, max(0, count - 1))

    def before_context(index, phase):
        child = hw.runtime_context(plan.before_bindings(op, hw.eval, index),
                                   hw.eval.evaluation_epoch + ((op.uid, phase, index),))
        child.eval.symbol_bounds = bounds
        child.private_read_frame = None
        return child

    # A while can forward a different number or type of results than it
    # carries. Keep the backedge clocks on the before arguments and publish
    # the actual forwarded SSA values only after the final condition.
    carries = tuple((arg.uid, arg.initial.uid, yielded.uid, arg.uid)
                    for arg, yielded in zip(op.loop_arguments, plan.yielded))
    cycle = []
    repetitions = 1 if plan.states is not None else count
    control = Work(0., inputs=(plan.condition.operands[0].uid,), gate=True, source=plan.condition.source_line)
    if count:
        indices = range(count) if plan.states is not None else (None,)
        for index in indices:
            before = before_context(index, 'while-before')
            if index:
                cycle.extend(Work(0., inputs=(yielded.uid,), outputs=(arg.uid,))
                             for arg, yielded in zip(op.loop_arguments, plan.yielded))
            cycle.extend(extract(before, before_region, evidence, multiplier * repetitions))
            cycle.append(control)
            after = before.runtime_context(plan.after_bindings(op, before.eval),
                                           hw.eval.evaluation_epoch + ((op.uid, 'while-after', index),))
            after.eval.symbol_bounds = bounds
            cycle.extend(Work(0., inputs=(source.uid,), outputs=(arg.uid,))
                         for arg, source in zip(after_region.arguments, plan.forwarded))
            cycle.extend(extract(after, after_region, evidence, multiplier * repetitions))
    nodes = [Loop(cycle, repetitions if count else 0, carries, op.source_line)]
    final = before_context(count, 'while-exit')
    nodes.extend(extract(final, before_region, evidence, multiplier))
    nodes.append(control)
    nodes.extend(Work(0., inputs=(source.uid,), outputs=(result.uid,))
                 for result, source in zip(op.results, plan.forwarded))
    evidence['loops'].append({'line': op.source_line, 'count': count, 'geometry': proof['source'],
                              'geometry_classes': count if plan.states is not None else 1})
    return nodes


def extract(hw, region, evidence, multiplier=1, *, packed_recurrences=None):
    packed_loads, packed_values = {}, set()
    widened = {}
    from ..execution import selection_only
    summarize = not selection_only()
    nodes = []
    if len(region.blocks) > 1:
        labels, successors, parents, _, ordered, remaining = flow(region, hw.eval)
        if remaining:
            raise Unscorable('TTGIR CFG cycle needs a finite iteration proof', 'unbound_control_flow')
        if any(len(successors[key])>1 for key in ordered):
            window = getattr(hw, 'local_read_window', None)
            capacity = window.capacity if window is not None and not window.disabled else 0
            entry_prefix = window.prefix if capacity else None
            if window is not None:
                window.stop()  # never carry ready values across a CFG join
            blocks=[];block_facts=[];path_counts={};l1_prefix={}
            for block in ordered:
                incoming=incoming_values(region,block,parents[block])
                bindings={uid:hw.eval.snapshot_binding(values[0]) for uid,values in incoming.items()
                          if values and all(value.uid==values[0].uid for value in values)}
                child=hw.runtime_context(bindings,hw.eval.evaluation_epoch+((region.uid,block),))
                if capacity:
                    prefixes = [l1_prefix.get(parent) for parent in parents[block]] if parents[block] else [entry_prefix]
                    child.local_read_window = LocalReadWindow.join_prefixes(capacity, prefixes)
                facts=_facts(evidence['details'])
                body=[Work(0.,inputs=tuple(value.uid for value in values),outputs=(uid,)) for uid,values in incoming.items()]
                body.extend(extract(child,SimpleNamespace(blocks={},operations=region.blocks[block]),facts,multiplier))
                if capacity:
                    child_window = getattr(child, 'local_read_window', None)
                    l1_prefix[block] = child_window.prefix if child_window is not None and not child_window.disabled else None
                incoming=[path_counts[parent] for parent in parents[block] if parent in path_counts]
                counts=Counter(facts['instructions'])
                for opcode in {key for row in incoming for key in row}:
                    counts[opcode]+=max(row.get(opcode,0.) for row in incoming)
                path_counts[block]=counts;block_facts.append(facts)
                blocks.append((block,body,tuple(parents[block])))
            exits=[block for block in ordered if not successors[block]]
            counts={opcode:max(path_counts[block].get(opcode,0.) for block in exits)
                    for opcode in {key for block in exits for key in path_counts[block]}}
            _merge_facts(evidence,block_facts,counts)
            hw.clear_read_history()
            evidence['conditional_controls'].append({'region':region.uid,'kind':'acyclic CFG',
                'contract':'feasible-path dependency/resource envelope; no branch probability'})
            return [Flow(tuple(blocks))]
        operations = [op for block in ordered for op in region.blocks[block]]
    else:
        operations = region.operations
    if getattr(hw, 'source_operand_frontiers', False):
        operations = order_integer_quotients(hw, operations)
        address_motion = getattr(hw, 'entry_address_motion', None)
        if address_motion is not None:
            ordered = []
            for _, block in groupby(operations, key=lambda op: op.block):
                # Each control successor has its own entry issue window.
                # Keep the gate and all cross-block dependences in place.
                local, addresses, reserved = retime_entry_addresses(hw, tuple(block), *address_motion)
                local, early = retime_entry_scalar_read(hw, local, *address_motion, reserved=reserved)
                if addresses:
                    evidence.setdefault('retimed_entry_address_lines', []).extend(addresses)
                if early:
                    evidence.setdefault('early_scalar_read_lines', []).extend(early)
                ordered.extend(local)
            operations = ordered
        operations, entries = retime_loop_entries(hw, operations)
        if entries:
            evidence.setdefault('loop_entry_layouts', []).extend(entries)
    for op in operations:
        if op.opcode == 'tt.return' and not op.operands:
            # Retirement already joins the issued work. A void return has
            # no additional timed instruction or SSA transfer in this graph.
            continue
        if op.opcode in ('scf.for', 'scf.while', 'scf.if'):
            window = getattr(hw, 'local_read_window', None)
            if window is not None:
                window.stop()
        if op.opcode == 'scf.while':
            nodes.extend(extract_while(hw, op, evidence, multiplier))
            continue
        if op.opcode == 'scf.for':
            envelope = getattr(hw, 'fixed_loop_envelope', None)
            site = None if envelope is None else envelope.get(op.uid)
            if site is not None:
                count, bounds = site
                proof = {'bounds': bounds, 'source': 'maximum reached count for this site across the fixed case'}
            else:
                count, proof = hw.eval.loop_count(op)
                if count is None:
                    count, proof = uniform_trip_count(hw.eval, op)
            if count is None:
                raise Unscorable('Loop trip count is not bound by the instance', 'unbound_loop_count', proof)
            hw.clear_read_history()
            body = op.regions[-1]
            terminal = next((term for term in reversed(body.operations) if term.opcode == 'scf.yield'), None)
            yielded = terminal.operands if terminal is not None else ()
            if len(op.loop_arguments) != len(op.results) or len(yielded) != len(op.loop_arguments):
                raise Unscorable('Incomplete loop carried SSA', 'unsupported_loop_transfer')
            carries = tuple((arg.uid, arg.initial.uid, value.uid, result.uid)
                            for arg, value, result in zip(op.loop_arguments,
                                yielded, op.results))
            if count == 0:
                nodes.append(Loop([], 0, carries, op.source_line, control_site=op.uid if site is not None else None))
                continue
            iteration_body, latch_conversions = (layout_prefetch_body(hw, op, body, terminal)
                                                  if count > 1 else (body, ()))
            runtime_control = retained_for_control(hw, op, count, iteration_body, replay_work)
            issue_boundary = runtime_control is None and synchronous_tensor_recurrence(hw, op, count, iteration_body)
            if runtime_control is not None:
                nodes.extend(runtime_control.entry)
            binding_recipe = prepare_loop_bindings(hw.p, op, hw.eval, int(count), proof)
            steps = binding_recipe.steps
            if any(step is None for step in steps.values()) and count != 1:
                binding_recipe.bind()  # Preserve the original symbolic probe for unknown carries.
            groups=None
            if site is None and all(step is not None for uid,step in steps.items()
                                          if any(v.uid==uid and (v.typ.pointer or v.typ.element.startswith('i')) for v in op.loop_arguments)):
                try:
                    classes=iteration_classes(hw,op,proof['bounds'],int(count),{uid:step for uid,step in steps.items() if step is not None})
                    if len(classes)<=64:
                        groups=[]
                        for _,items in groupby(classes,key=lambda row:tuple(row['interval'])):
                            sequence=list(items);lo,hi=sequence[0]['interval'];period=sequence[0]['step']
                            q,r=divmod(hi-lo,period)
                            if q:groups.append((list(range(lo,lo+period)),q))
                            if r:groups.append((list(range(lo,lo+r)),1))
                except DomainError:pass
            resolved = None
            if groups is None and any(step is None for step in steps.values()) and any(
                    child_op.opcode in ('scf.for', 'scf.while') for child_op in _region_operations(body)):
                resolved = fixed_integer_loop(hw.eval, op, count, proof)
                if resolved is not None:
                    groups = [(list(range(count)), 1)]
            groups=groups if groups is not None else [([None],int(count))]
            control_site = (op.uid if site is not None and groups == [([None], int(count))]
                            and runtime_control is None and not latch_conversions else None)
            previous=False
            recurrence_pairs = loop_pairs(op, terminal)
            for indices,repetitions in groups:
                cycle=[]
                token = repeat_token(op, indices[0])
                parent_frame = getattr(hw, 'private_read_frame', None)
                for position,index in enumerate(indices):
                    if resolved is not None:
                        current,bounds=resolved.states[index],dict(binding_recipe.bounds)
                    else:
                        current,bounds,_=binding_recipe.bind(index)
                    child=hw.runtime_context(current,hw.eval.evaluation_epoch+((op.uid,index),))
                    child.eval.symbol_bounds=bounds
                    child.private_read_frame = (parent_frame.loop(op, proof.get('bounds'), index,
                                                                 len(indices), repetitions, token)
                                                if parent_frame is not None else None)
                    if position:
                        cycle.extend(Work(0.,inputs=(value.uid,),outputs=(arg.uid,)) for arg,value in zip(op.loop_arguments,yielded))
                    cycle.extend(extract(child, iteration_body, evidence, multiplier * repetitions,
                                         packed_recurrences=recurrence_pairs))
                    if runtime_control is not None:
                        cycle.extend(runtime_control.latch)
                    elif issue_boundary:
                        cycle.append(Work(0., source=op.source_line, loop_issue_boundary=True))
                bindings_ready=tuple((arg,result if previous else initial,yielded,result) for arg,initial,yielded,result in carries)
                nodes.append(Loop(cycle, repetitions, bindings_ready, op.source_line,
                                  token if parent_frame is not None else None, control_site));previous=True
            evidence['loops'].append({'line': op.source_line, 'count': count, 'latch_layout_lines':latch_conversions,
                                      'retained_wave_pc': runtime_control is not None,
                                      'synchronous_issue_boundary': issue_boundary,
                                      'geometry': 'proved affine/residue classes' if groups[0][0][0] is not None else 'common affine iteration with bounded unknown carries',
                                      'geometry_classes':sum(len(indices) for indices,_ in groups),
                                      **({'pipeline_stage_hint': op.attrs['tt.num_stages']}
                                         if 'tt.num_stages' in op.attrs else {})})
            continue
        if op.opcode == 'scf.if':
            predicate = condition(op.operands[0],hw.eval)
            if predicate is None:
                # The successor must await the predicate and branch issue,
                # even when its arithmetic does not consume the loaded value.
                guard=replace(op,opcode='cf.cond_br',results=[],regions=[])
                nodes.extend(extract(hw,SimpleNamespace(blocks={},operations=[guard]),evidence,multiplier))
                predicate = getattr(hw, 'fixed_branch_outcomes', {}).get(op.uid)
                if predicate is not None:
                    evidence['conditional_controls'].append({'line': op.source_line, 'kind': 'scf.if',
                        'taken_arm': 0 if predicate else 1,
                        'contract': 'same arm at every reachable visit of the fixed case'})
            if predicate is None:
                branches=[];facts=[]
                for index in range(2):
                    child=hw.runtime_context({},hw.eval.evaluation_epoch+((op.uid,'branch',index),))
                    branch_facts=_facts(evidence['details'])
                    body=extract(child,op.regions[index],branch_facts,multiplier) if index<len(op.regions) else []
                    terminal=next((term for term in reversed(op.regions[index].operations) if term.opcode=='scf.yield'),None) if index<len(op.regions) else None
                    if terminal:
                        body.extend(Work(0.,inputs=(value.uid,),outputs=(result.uid,)) for value,result in zip(terminal.operands,op.results))
                    branches.append((index,body,()))
                    facts.append(branch_facts)
                _merge_facts(evidence,facts)
                hw.clear_read_history()
                evidence['conditional_controls'].append({'line':op.source_line,'kind':'scf.if',
                    'contract':'feasible-path dependency/resource envelope; no branch probability'})
                nodes.append(Flow(tuple(branches)))
                continue
            index = 0 if predicate else 1
            if index < len(op.regions):
                child = op.regions[index]
                nodes.extend(extract(hw, child, evidence,multiplier))
                terminal = next((term for term in reversed(child.operations) if term.opcode == 'scf.yield'), None)
                if terminal:
                    for source, result in zip(terminal.operands, op.results):
                        nodes.append(Work(0., inputs=(source.uid,), outputs=(result.uid,)))
            continue
        operand_frontiers = getattr(hw, 'source_operand_frontiers', False)
        key = widening_source(hw, op) if operand_frontiers and op.opcode == 'arith.extf' else None
        if key is not None:
            value, = op.results
            if key in widened:
                original = widened[key]
                nodes.append(Work(0., inputs=(original,), outputs=(value.uid,),
                                  source=op.source_line, source_operation=op.uid))
                evidence.setdefault('reused_widening', []).append(op.source_line)
                continue
            layout = hw.layout(value.typ)
            groups = hw.demand.register_groups(value, layout, hw.p.warps)
            if all(count == layout.unique_extent('register') for count in groups):
                widened[key] = value.uid
        plan = hw.bound_plan(op)
        paired = operand_frontiers and op.opcode == 'arith.addf' and paired_widen_add(op)
        if operand_frontiers and op.opcode in ('arith.addf', 'arith.mulf'):
            plan = packed_arithmetic(hw, op, plan, packed_loads, packed_values, packed_recurrences)
        elif (operand_frontiers and op.opcode == 'hcug.buffer_load' and plan.issue_packets
              and op.results[0].typ.element == 'bf16'):
            packed_loads[op.uid] = plan
        scalar_controls = getattr(hw, 'scalar_controls', None)
        if scalar_controls is not None:
            plan = scalar_controls.plan(hw, op, plan)
        if getattr(hw, 'integer_packets', None) is not None:
            plan = hw.integer_packets.plan(op, plan)
        missing = {key: value for key, value in plan.unknown.items() if value}
        if missing:
            raise Unscorable('Unpriced lowered work', 'missing_primitive', {'line': op.source_line, 'unknown_work': missing})
        inputs = tuple(value.uid for value in op.operands)
        outputs = tuple(value.uid for value in op.results)
        if plan.integer_alias is not None:
            inputs = (plan.integer_alias,)
        if plan.integer_quotient is not None:
            inputs = (*inputs, plan.integer_quotient)
        if getattr(hw, 'pressure_recipe', None) is not None and scalar_narrow_load(op,plan):
            hw.scalar_pressure_loads.add(op.results[0].uid)
        keep_wave_proof = bool(plan.wave_steps) or (hw.p.warps > hw.cal.contract.simd_per_cu and
                          (op.opcode in ('tt.reduce', 'tt.scan', 'ttg.convert_layout') or plan.fixed_wave_math))
        square = (op.opcode == 'arith.mulf' and len(inputs) == 2 and inputs[0] == inputs[1]
                  and op.operands[0].typ.element == 'f32')
        weighted = operand_frontiers and op.opcode == 'arith.mulf' and scaled_weight_product(op) is not None
        packet_store = (operand_frontiers and op.opcode == 'hcug.buffer_store' and
                        register_group_budget(plan.issue_packets) and packet_proof(plan) is not None)
        repack = (hw.p.warps == 1 and op.opcode == 'tt.reshape' and len(inputs) == 1
                  and op.operands[0].typ.element == 'f32')
        # A collective's internal publication phase must not retroactively
        # block its stores or implicitly drain unrelated global memory.
        parts = plan.ordered_phases or [plan]
        fixed_scratch = (getattr(hw,'reused_scratch_base',False) or
                         large_conversion_at_zero(op,plan,getattr(hw,'plain_explicit_lds_ceiling',None)))
        scratch = scratch_last_phase(op,parts,plan) if fixed_scratch else None
        for index, part in enumerate(parts):
            incoming = inputs if index == 0 else (('source-phase', op.uid, index - 1),)
            outgoing = outputs if index + 1 == len(parts) else (('source-phase', op.uid, index),)
            work = replay_work(hw, op, part, incoming, outgoing)
            if work.wave_memory_release is not None:
                key = 'wave_raw_stores_bound' if work.writes else 'wave_raw_loads_bound'
                evidence[key] = evidence.get(key, 0) + 1
                if work.reads:
                    cold = sum(part.wire is not None and part.wire.cold_delivery_ticks is not None
                               for part in work.wave_memory_release.parts)
                    if cold:
                        evidence['cold_delivery_waves_bound'] = evidence.get('cold_delivery_waves_bound', 0) + cold
                    oob = sum(p.oob_buffer_report for p in work.wave_memory_release.parts)
                    if oob:
                        evidence['local_oob_waves_bound'] = evidence.get('local_oob_waves_bound', 0) + oob
            if scratch is not None:
                work.scratch_begin = index == 0
                work.scratch_end = index == scratch
            if index == 0 and (plan.lds_packet_stream is not None or
                               operand_frontiers and
                               (work.device_expansion or op.opcode in ('tt.dot', 'arith.extf') or square or repack or
                                keep_wave_proof or paired or weighted or packet_store or
                                op.opcode in POINTWISE_REGISTERS or op.opcode in PACKET_POINTWISE
                                or plan.register_reduce_suffix is not None)):
                work.source_lowering = (op, plan)
            if op.opcode == 'ttg.convert_layout' and part.lds_packet_stream is not None and index + 1 == len(parts):
                work.source_lowering = (op, part)
            if (part.scalar_reduction_broadcast or part.layout_scratch_wave_read) and work.scratch_end:
                work.source_lowering = (op, part)
            if part.layout_scratch_wave_store and work.scratch_begin:
                work.source_lowering = (op, part)
            nodes.append(work)
        if summarize:
            for row in plan.lookups:
                evidence['instructions'][row['primitive']]+=multiplier*row.get('inferred_instructions_per_wave',0.)*row.get('issued_waves',1.)
                evidence['primitives'].add(row['primitive'])
            for row in plan.geometry:
                if 'buffer_cohort_fill' in row:
                    evidence.setdefault('buffer_cohort_fills', []).append(dict(row['buffer_cohort_fill'], line=op.source_line))
                if 'read_line_burst' in row:
                    evidence.setdefault('read_line_bursts', []).append(dict(row['read_line_burst'], line=op.source_line))
                if 'local_read_return' in row:
                    evidence.setdefault('local_read_returns', []).append(dict(row['local_read_return'], line=op.source_line))
                if 'width' in row:evidence['widths'].add((row.get('kind',''),row['width']))
                bank=row.get('bank_conflict', row.get('lds_phase', {}))
                if 'factor' in bank:evidence['banks'].add(bank['factor'])
        if evidence['details']:
            services = local_services(hw, plan, hw.service_waves, False)
            evidence['operations'].append({'line': op.source_line, 'opcode': op.opcode,
                'latency': plan.latency, 'services': services, 'lookups': plan.lookups, 'geometry': plan.geometry})
        if 'approximation_kinds' in evidence:
            for row in plan.geometry:
                evidence['approximation_kinds'].update(item['kind'] for item in row.get('domain_analysis_approximations', ())
                                                       if 'kind' in item)
                for name in ('analysis_approximation', 'runtime_mask_bound', 'runtime_address_estimate'):
                    if name in row:
                        evidence['approximation_kinds'].add(row[name].get('kind', name))
                if row.get('memory_service_contract', {}).get('opcode_condition_matched') is False:
                    evidence['approximation_kinds'].add('shared channel service reference')
            evidence['price_evidence'].update(row['price']['evidence'] for row in plan.lookups
                                              if row.get('price', {}).get('evidence'))
    return nodes


def score_stage(model, record, instance, grid, *, program=None, control=_UNCHECKED_CONTROL, device_event_budget=None, packed_residency=False):
    from ..execution import evidence_enabled, selection_only, shadow_enabled
    if grid is None:
        raise Unscorable('Graph replay needs a bound launch grid', 'unbound_grid')
    if program is None:
        program = model.program(record)
    target = {'arch': program.target, 'source': 'default' if program.target_defaulted else 'module'}
    if math.prod(grid) == 0:
        row = {'target_proof': target, 'score': 0., 'zero_grid': True, 'artifact_hashes': program.hashes,
               'selected_artifact': program.selected_path}
        if shadow_enabled():
            row['comparison_evidence'] = {'clocks': {'local': 0., 'device': 0.}, 'grid': grid, 'zero_grid': True}
        return row
    physical = model.cal.contract
    threads = program.warps * program.wave_size
    if threads > physical.max_threads_per_workgroup or threads > physical.max_threads_per_cu:
        raise Unscorable('Launch exceeds gfx936 workgroup thread capacity', 'resource_capacity_exceeded',
                         {'workgroup_threads': threads, 'max_threads_per_workgroup': physical.max_threads_per_workgroup,
                          'max_threads_per_cu': physical.max_threads_per_cu})
    program, kernel = model.kernel(record, instance, program=program)
    estimate = kernel.resources
    if estimate['resource_estimate_details']['largest_explicit_allocation'] > physical.workgroup_lds_ceiling:
        raise Unscorable('An explicit LDS allocation exceeds the workgroup capacity',
                         'resource_capacity_exceeded', estimate)
    unpacked, packed = physical.estimated_resident_ctas(estimate)
    launch_blocks = math.prod(grid)
    units = model.cal.device['compute_units']
    blocks = math.ceil(launch_blocks / units)
    changes_admission = min(blocks, max(1, unpacked)) != min(blocks, max(1, packed))
    use_packed = packed_residency and changes_admission
    resident = packed if use_packed else unpacked
    residency = ('packed_vgpr_scenario' if use_packed else 'estimated_occupancy') if resident else 'single_cta_scenario'
    if resident == 0:
        # A typed SSA peak can exceed physical residency even for lowered
        # programs: splitting/rematerialization, RA spilling, and HCU scratch
        # decomposition happen after TTGIR. Do not certify an allocation or
        # price hypothetical spill traffic; use the single-resident scenario.
        estimate['residency_evidence'] = 'single CTA scenario; pre-allocation pressure exceeds capacity'
        resident = 1
    active_cus = min(units, launch_blocks)
    effective_waves = program.warps * min(resident, launch_blocks / active_cus)
    from ..models.primitive_tables import scalar_issue_quantum
    placement = WavePlacement(physical.simd_per_cu, program.warps,
                              physical.issue_capacity('VALU', effective_waves),
                              scalar_issue_quantum(model.cal) if program.target == 'hip:gfx936' else 0.,
                              max_ctas_per_cu=physical.max_blocks_per_cu,
                              shared_scalar_issue=program.target == 'hip:gfx936')
    shadow = shadow_enabled()
    feed_domain = {} if shadow else None
    strided_feed = (rectangle_for_launch(model.cal, program, instance, tuple(grid), diagnostics=feed_domain)
                    if launch_blocks > resident * units else None)
    if shadow and not feed_domain:
        feed_domain['status'] = 'single resident window'
    window = AccessWindow(program, instance, grid)
    windows = window.prove()
    resident_reads = windows and sum(windows.values()) <= resident_capacity(model.cal)
    scene_scopes = {}
    private_frame = None
    reused_scratch_base = program.warps > 1 and only_transient_lds(program)
    explicit_ceiling = (plain_explicit_lds_ceiling(program)
                        if program.target=='hip:gfx936' and program.warps>1 and not reused_scratch_base else None)
    tle_membar = program.target == 'hip:gfx936' and any(op.opcode.startswith('tle.') for op in program.operations)
    combined = []
    reports, domains = [], []
    # Each representative has fresh SSA bindings and memory history. Its
    # register/layout lowering and translation-certified packet templates
    # belong to the same launch, including across different trip counts.
    mechanism_templates = {}
    pressure = False
    certificate = control if instance.get('constant_arguments') else None
    if certificate is _UNCHECKED_CONTROL:
        certificate = check_control(program, instance, grid)
    grid_gaps = {} if shadow else None
    scenes = domain_scenes(tuple(grid), program, instance, diagnostics=grid_gaps)
    use_envelope = certificate is not None and bool(certificate.loops) and scenes == (None,)
    if certificate is not None and not use_envelope and scenes == (None,):
        scenes = domain_scenes(tuple(grid), program, instance, finite_fallback=True, diagnostics=grid_gaps)
    for scene in scenes:
        point, weight, fixed = ((scene.point, scene.cardinality / launch_blocks, scene.fixed_control)
                                if scene is not None else (None, 1., ()))
        if fixed not in scene_scopes:
            scene_scopes[fixed] = immutable_load_scopes(program, instance, control_pids=fixed, grid=grid)
        read_scopes = scene_scopes[fixed]
        needs_private = (program.target == 'hip:gfx936' and
                         any(scope & ReadScope.CTA for scope in read_scopes.values()))
        if needs_private and private_frame is None:
            private_frame = PrivateReadFrame(window)
        hw = Inference(program, model.cal, instance, coordinates(point, grid), grid)
        hw.mechanism_facts = mechanism_templates
        if use_envelope:
            # Keep the unresolved address geometry symbolic. The bounds are
            # derived from all launch points and all nested scalar states;
            # this does not pick the first CTA or guess a runtime trip count.
            hw.fixed_loop_envelope = certificate.loops
            hw.fixed_branch_outcomes = certificate.branches
        hw.pressure_recipe = kernel.pressure_recipe
        hw.service_waves=effective_waves
        hw.immutable_read_scopes = read_scopes
        hw.private_read_frame = private_frame if needs_private else None
        hw.reused_scratch_base = reused_scratch_base and program.target == 'hip:gfx936'
        hw.plain_explicit_lds_ceiling = explicit_ceiling
        hw.tle_membar = tle_membar
        hw.streaming_packet_view = launch_blocks > resident * units
        hw.strided_feed = strided_feed
        hw.source_operand_frontiers = program.target == 'hip:gfx936' and program.wave_size == 64
        hw.source_wave_dispatch = bool(placement.wave_dispatch_quantum)
        hw.single_cta_issue_detail = launch_blocks == 1
        hw.entry_address_motion = ((estimate, min(resident, blocks))
                                   if hw.source_operand_frontiers and not kernel.pressure_recipe else None)
        hw.scalar_controls = prove_scalar_controls(hw) if hw.source_operand_frontiers else None
        hw.integer_packets = prove_integer_packets(hw) if hw.source_operand_frontiers else None
        plateaus = getattr(model.cal, 'cache_knees', {}).get('platform_ends', ())
        if hw.source_operand_frontiers and launch_blocks <= units and plateaus:
            hw.local_read_window = LocalReadWindow(plateaus[0])
            if resident_reads:
                hw.buffer_cohort_capacity = plateaus[0]
        if hw.source_operand_frontiers:
            if resident_reads and kernel.pressure_recipe is None:
                hw.causal_read_window = CausalReadWindow()
            if hw.streaming_packet_view:
                if getattr(model.cal, 'vmem_store_reload_window', 0):
                    hw.prime_stores = set()
                hw.paired_reads = program.warps == 1 and getattr(model.cal, 'vmem_line_burst', False)
        hw.scalar_pressure_loads = set()
        hw.eval.tensor_shapes = instance.get('tensor_shapes', {})
        evidence = _facts(evidence_enabled())
        nodes, projected = materialization_pressure(hw, extract(hw, program.root, evidence), evidence)
        if projected is not None:
            pressure = True
            evidence['projected_pressure'] = projected
        refine_ready = hw.source_operand_frontiers and projected is None
        if refine_ready:
            slot_bound = 1 if launch_blocks == 1 else resident
            nodes = schedule_store_preparation(hw, nodes, estimate, slot_bound, evidence)
        if refine_ready:
            nodes = combine_entry_smem(hw, nodes, evidence, replay_work)
        if refine_ready:
            nodes = share_lds_read_bases(hw, nodes, evidence.setdefault('lds_immediate_reads', []), replay_work)
            nodes = expose_register_reductions(hw, nodes, evidence.setdefault('register_reduction_frontiers', []), replay_work, local_services)
            operand_evidence = None if selection_only() else evidence.setdefault('operand_frontiers', [])
            nodes = expose_frontiers(hw, nodes, operand_evidence, replay_work, local_services)
            nodes = expose_register_views(hw, nodes, evidence.setdefault('register_view_frontiers', []), local_services)
            nodes = expose_register_pointwise(hw, nodes, evidence.setdefault('register_pointwise_frontiers', []),
                                               replay_work, local_services)
        if program.warps > 1:
            nodes, sites = local_barriers(nodes, lambda: model.cal.barrier(program.warps).latency)
            evidence['implicit_lds_publication'] = sites
        if refine_ready:
            nodes = pack_scalar_lds_reads(hw, nodes, evidence.setdefault('lds_scalar_read_packets', []), replay_work)
            wave_packets = []
            nodes = expose_wave_frontiers(hw, nodes, wave_packets, physical.simd_per_cu)
            nodes = expose_store_packets(hw, nodes, evidence.setdefault('store_packet_frontiers', []),
                                         replay_work, local_services)
            if wave_packets:
                evidence['wave_local_packets'] = len(wave_packets)
                evidence['wave_local_edges'] = sum(chained for _, _, chained in wave_packets)
        domains.append((nodes, weight))
        if not selection_only():
            evidence['cache_bytes'] = work_totals(nodes, measure=backing_bytes)
            reports.append(dict(evidence,primitives=sorted(evidence['primitives']),widths=sorted(evidence['widths']),banks=sorted(evidence['banks']),
                                domain_point=point, cardinality=round(weight * math.prod(grid))))
        else:
            reports.append(evidence)
    domains, cost, replay_proof, memory_proof = price_launch(
        model.cal, domains, grid, units, resident, None if pressure else windows,
        allow_feed=strided_feed is not None and not pressure, placement=placement,
        fair_hbm_ingress=program.target == 'hip:gfx936',
        fixed_case_visits=certificate.visits if use_envelope else None,
        fixed_case_paths=certificate.paths if use_envelope else None,
        device_event_budget=device_event_budget)
    memory_proof['replay_choice']['residency'] = {
        'used_ctas_per_cu': resident, 'unpacked_ctas_per_cu': unpacked, 'packed_ctas_per_cu': packed,
        'changes_launch_admission': changes_admission, 'scenario': 'packed' if use_packed else 'unpacked',
    }
    access_spans = (tuple((storage, mode, low, high) for (storage, mode), (low, high) in sorted(window.spans.items()))
                    if window.complete else None)
    control_contract = ('fixed-case correlated loop counts and symbolic address envelope'
                        if replay_proof.get('fixed_control_paths') else
                        'fixed-case per-loop maximum and symbolic address envelope' if use_envelope else
                        'feasible-path upper envelope' if any(row['conditional_controls'] for row in reports) else
                        'statically bound control')
    if selection_only():
        row = {'score': cost, 'target_proof': target, 'residency_contract': residency,
               'replay_choice': memory_proof['replay_choice'], 'artifact_hashes': program.hashes,
               'selected_artifact': program.selected_path, 'control_cost_contract': control_contract,
               'abi_access_spans': access_spans}
        if shadow:
            row['comparison_evidence'] = {
                'grid': grid, 'proved_classes': None if scenes == (None,) else len(scenes),
                'grid_proof_gaps': grid_gaps, 'clocks': memory_proof['shadow_clocks'],
                'grid_memory_service_ticks': memory_proof['grid_memory_service_ticks'],
                'resident_ctas': resident, 'warps': program.warps, 'vgpr_pressure_scenario': (estimate['vgpr_lower'], estimate['vgpr_upper']),
                'resident_ctas_by_vgpr_pressure': (unpacked, packed),
                'lds_bytes_estimate': estimate['shared_bytes'], 'native_allocation': estimate['native_allocation'],
                'strided_feed': dict(feed_domain, applied='strided_read_feed' in memory_proof),
                'approximations': sorted({item for report in reports for item in report['approximation_kinds']}),
                'price_evidence': sorted({item for report in reports for item in report['price_evidence']}),
            }
        return row
    replay_proof['wave_placement'] = 'balanced resident SIMD slots; refills inherit freed slots'
    for nodes, weight in domains:
        for index, row in enumerate(phases(nodes)):
            while len(combined) <= index:
                combined.append({'tail': 0., 'services': {}})
            combined[index]['tail'] = max(combined[index]['tail'], row['tail'])
            for key, value in row['services'].items():
                combined[index]['services'][key] = combined[index]['services'].get(key, 0.) + weight * value
    result = {'score': cost, 'target_proof': target, 'residency_contract': residency, **memory_proof, 'artifact_hashes': program.hashes, 'selected_artifact': program.selected_path, 'resources': kernel.resources,
              'grid': list(grid), 'blocks_per_completion_CU': blocks, 'resident_blocks': resident,
              'abi_access_spans': access_spans,
              'phases': combined, 'calendar': replay_proof, 'loops': [loop for row in reports for loop in row['loops']]}
    for kind in ('wave_local_packets', 'wave_local_edges', 'entry_smem_removed_address_instructions', 'wave_raw_loads_bound', 'wave_raw_stores_bound', 'cold_delivery_waves_bound', 'local_oob_waves_bound'):
        if any(kind in row for row in reports):
            result[kind] = sum(row.get(kind, 0) for row in reports)
    result['physical_signature']={'waves':program.warps,'resident_blocks':resident,
        'widths':sorted({tuple(width) for row in reports for width in row['widths']}),
        'banks':sorted({bank for row in reports for bank in row['banks']}),
        'communication':sorted({primitive for row in reports for primitive in row['primitives']
                                if primitive.startswith('ds_') or 'dpp' in primitive or 'mmac' in primitive})}
    cache_totals={level:sum(row['cache_bytes'].get('MEMORY_' + level, 0.) * row['cardinality'] for row in reports) for level in ('L2','HBM')}
    result['cache_service_bytes']=cache_totals
    result['proved_cache_reuse_fraction']=cache_totals['L2']/sum(cache_totals.values()) if sum(cache_totals.values()) else 0.
    instructions=Counter()
    for row in reports:
        for opcode,count in row['instructions'].items():instructions[opcode]+=count*row['cardinality']/math.prod(grid)
    result['inferred_dynamic_instructions_per_CTA']=dict(instructions)
    result['conditional_controls']=[item for row in reports for item in row['conditional_controls']]
    for kind in ('register_reduction_frontiers', 'operand_frontiers', 'register_view_frontiers', 'store_packet_frontiers', 'entry_smem_packets',
                 'read_line_bursts', 'buffer_cohort_fills', 'local_read_returns', 'loop_entry_layouts', 'lds_immediate_reads', 'lds_scalar_read_packets'):
        proofs = [dict(site, domain_point=row['domain_point']) for row in reports for site in row.get(kind, ())]
        if proofs:
            result[kind] = proofs
    result['implicit_lds_publication']=[dict(site, domain_point=row['domain_point'])
        for row in reports for site in row.get('implicit_lds_publication', ())]
    result['projected_pressure']=[row['projected_pressure'] for row in reports if 'projected_pressure' in row]
    result['control_cost_contract'] = control_contract
    if use_envelope:
        result['fixed_loop_envelope'] = [dict(line=op.source_line, max_count=certificate.loops[op.uid][0])
                                         for op in program.operations if op.uid in certificate.loops]
    if evidence_enabled():
        result['facts'] = reports
    return result
