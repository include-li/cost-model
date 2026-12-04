"""Independent logical-wave dependencies on a time-shared SIMD."""

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cached_property
import math

from ..models.ttgir.scalar_memory import plain_load
from ..models.ttgir.memory_access import default_cache
from .algebra import Flow, Loop, Work, counter_limits, proved_expansion, walk
from .source_atomic_packets import nonreturn_atomic_waves, returning_atomic_waves
from .source_ticket_packets import expand_ticket_scatter
from .source_circuits import wave_local_circuit, wave_local_shuffle
from .source_lds_address import literal_lds_read_address
from .source_operand_frontier import _mode as matrix_mode
from .source_view_frontier import view_registers
from .source_epilogue import _pure as pure_epilogue_prep
from .source_register_pointwise import split_packet_pointwise


def _same_wave_view(hw, op):
    """Check projected coordinates for HCU's zero-instruction views."""
    if any(v.typ.storage != 'register' for v in (*op.operands, *op.results)):
        return False
    dst = hw.layout(op.results[0].typ)
    if op.opcode == 'tt.join':
        return len(op.operands) == 2 and all(view_registers(dst, hw.layout(v.typ), i) is not None
                                             for i, v in enumerate(op.operands))
    if len(op.operands) != 1:
        return False
    src = hw.layout(op.operands[0].typ)
    if op.opcode == 'tt.broadcast':
        if len(src.shape) != len(dst.shape) or any(a not in (1, b) for a, b in zip(src.shape, dst.shape)):
            return False
        project = lambda t: tuple(x if n > 1 else 0 for x, n in zip(t, src.shape))
    elif op.opcode == 'tt.expand_dims':
        axis = op.attrs.get('axis')
        if type(axis) is not int or not 0 <= axis < len(dst.shape) or dst.shape[axis] != 1:
            return False
        project = lambda t: t[:axis] + t[axis + 1:]
    elif op.opcode == 'tt.trans':
        order = tuple(op.attrs.get('order', ()))
        if sorted(order) != list(range(len(src.shape))):
            return False
        inverse = tuple(order.index(i) for i in range(len(order)))
        project = lambda t: tuple(t[i] for i in inverse)
    else:
        project = tuple
    if project(dst.shape) != src.shape and op.opcode != 'tt.broadcast':
        return False
    # A zero basis can be omitted by a layout without changing hardware
    # ownership. Nonzero lane/wave/block bases must still identify the same
    # producer owners as the lowered view.
    zero = (0,) * len(src.shape)
    for source, target in zip(src.bases[1:], dst.bases[1:]):
        n = max(len(source), len(target))
        for i in range(n):
            a = source[i] if i < len(source) else zero
            b = project(target[i]) if i < len(target) else zero
            if a != b:
                return False
    return True


def _explicit_lds_read(work):
    return (len(work.shared_allocations) == 1 and work.memory
            and work.reads and not work.writes and work.request == 'lgkm'
            and work.lds_completion_tail is not None
            and set(work.services) == {'LGKM', 'LDS_MEMORY'}
            and work.completion is not None and 'LDS_MEMORY' in work.completion
            and work.issue is not None and 'LDS_MEMORY' in work.issue)


def _scalar_lds_read(hw, op, work):
    pointer = op.operands[0].producer if plain_load(op) else None
    return _explicit_lds_read(work) and (
        work.uniform_lds_packet or
        pointer is not None and work.outputs == tuple(v.uid for v in op.results)
        and literal_lds_read_address(hw, pointer) is not None)


def _implicit_scratch_packet(work):
    return (not (work.memory or work.shared_allocations or work.writes or work.reads)
            and work.request == 'lgkm' and work.lds_completion_tail is not None
            and set(work.services) == {'LGKM', 'LDS_MEMORY'}
            and work.completion is not None and 'LDS_MEMORY' in work.completion
            and work.issue is not None and 'LDS_MEMORY' in work.issue)


def _scratch_fence(fence):
    return (isinstance(fence, Work) and fence.barrier
            and fence.barrier_scope == 'lds_publication' and ('lgkm', 0) in fence.waits)


def _published_scratch_store(op, work, body, position, operations):
    """Prove phase zero writes registers from the issuing wave, not from peers."""
    if (work.source_lowering is None or op.opcode != 'ttg.convert_layout'
            or not getattr(work.source_lowering[1], 'layout_scratch_wave_store', False)
            or work.inputs != tuple(v.uid for v in op.operands)
            or work.outputs != (('source-phase', op.uid, 0),)
            or not _implicit_scratch_packet(work)):
        return False
    # Previously proved epilogue preparation can occupy the space
    # between the store and its publication. It neither consumes this
    # synthetic phase nor brings another memory/control operation across.
    for i in range(position + 1, len(body)):
        member = body[i]
        if _scratch_fence(member):
            return member.inputs == work.outputs
        if (not isinstance(member, Work) or not pure_epilogue_prep(member, operations.get(member.source_operation))
                or work.outputs[0] in member.inputs):
            return False
    return False


def _published_scratch_read(op, work, fence):
    """Final measured LDS read whose destination result belongs to its wave."""
    if work.source_lowering is None:
        return False
    plan = work.source_lowering[1]
    if op.opcode == 'tt.reduce':
        proved = getattr(plan, 'scalar_reduction_broadcast', False)
    elif op.opcode == 'ttg.convert_layout':
        proved = (getattr(plan, 'layout_scratch_wave_read', False)
                  and _scratch_fence(fence) and fence.outputs == work.inputs)
    else:
        return False
    return (proved and work.scratch_end and work.outputs == tuple(v.uid for v in op.results)
            and len(work.inputs) == 1 and isinstance(work.inputs[0], tuple)
            and work.inputs[0][:2] == ('source-phase', op.uid) and _implicit_scratch_packet(work))


def _wave_local(hw, op, work):
    if not op.results or work.outputs != tuple(v.uid for v in op.results):
        return False
    if op.opcode in ('tt.reshape', 'tt.split') and len(op.operands) == 1 and not work.services and not work.latency:
        origin = hw.layout(op.operands[0].typ)
        return all(view_registers(origin, hw.layout(v.typ), None if op.opcode == 'tt.reshape' else i) is not None
                   for i, v in enumerate(op.results))
    if len(op.results) != 1:
        return False
    if op.opcode in ('tt.broadcast', 'tt.expand_dims', 'tt.trans', 'tt.join', 'tt.bitcast'):
        return not work.services and not work.latency and _same_wave_view(hw, op)
    if op.opcode == 'ttg.convert_layout':
        # The HCU lowering may use workgroup scratch even for mathematically
        # wave-reachable ownership. Only its actual register/wave plan can
        # carry a wave token across the conversion.
        if work.source_lowering is None:
            return False
        rows = work.source_lowering[1].geometry
        return any(row.get('ownership_conversion', {}).get('kind') in ('register', 'wave') for row in rows)
    if op.opcode == 'tt.splat':
        return len(op.operands) == 1 and not op.operands[0].typ.shape and not work.services and not work.latency
    if op.opcode == 'tle.local_pointers' and len(op.operands) == 2:
        # The descriptor is one shared allocation, not a distributed SSA
        # value. With an unchanged lane layout the pointer follows its index.
        descriptor, index = (v.typ for v in op.operands)
        result = op.results[0].typ
        return (descriptor.storage == 'shared' and result.address_space == 3 and bool(index.shape)
                and (index.shape, index.layout) == (result.shape, result.layout))
    if op.opcode == 'tt.reduce' and work.source_lowering:
        # This suffix never accesses scratch or returns a value from a
        # different wave. Preserve the whole LGKM event separately below.
        plan = work.source_lowering[1]
        reductions = [r for r in plan.geometry if 'cross_wave_extent' in r]
        return (len(reductions) == 1 and reductions[0]['cross_wave_extent'] == 1
                and not plan.scratch_bytes and not plan.ordered_phases)
    # Source-proved strict FP division owns VCC/MODE only *within* a wave.
    # Keep each wave's entire bundle (including each component) indivisible;
    # neither rename VCC nor pace one wave by a sibling's register result.
    # Unqualified division/rem recipes keep their existing aggregate.
    if op.opcode in ('arith.divf', 'arith.remf', 'arith.divsi', 'arith.divui', 'arith.remsi', 'arith.remui'):
        if not work.source_lowering or not work.source_lowering[1].fixed_wave_math:
            return False
    if op.opcode == 'tt.scan' and work.source_lowering:
        return bool(work.source_lowering[1].wave_steps)
    if (not op.opcode.startswith(('arith.', 'math.')) and op.opcode not in
            ('tt.fp_to_fp', 'tt.clampf', 'tt.addptr', 'tt.make_range',
             'tt.get_program_id', 'tt.get_num_programs')):
        return False
    result = op.results[0].typ
    return all(not v.typ.shape or (v.typ.shape, v.typ.layout) == (result.shape, result.layout) for v in op.operands)


def _partition(work, waves, shared):
    """Prove that one whole instruction's work was replicated in every wave."""
    ports = defaultdict(dict)
    for port, lane, amount in work.wave_services:
        if lane in ports[port]:
            return None
        ports[port][lane] = amount
    if ports.keys() != work.services.keys() - shared or ports.keys() != (work.issue or {}).keys() - shared:
        return None
    if any(set(row) != set(range(waves)) or not all(math.isclose(amount, row[0], rel_tol=1e-9)
            for amount in row.values()) for row in ports.values()):
        return None
    return {family: rows[0] for family, rows in ports.items()}


def owner_store(hw, op, work, previous):
    """A replicated raw-buffer output reads only the physical storing wave.

    HCU predicates stores with the redundant-thread mask. This lowers neither
    the work of the other waves nor the lifetime of the CTA. It only takes an
    input edge from the same physical wave when that producer already has a
    wave-local SSA frontier. Keep the original bytes, alias effects, issue
    reservations, and completion latency.
    """
    if (op.opcode != 'hcug.buffer_store' or not previous or len(op.operands) < 3
            or work.inputs != tuple(v.uid for v in op.operands)
            or not default_cache(op) or work.reads or not work.writes or work.outputs
            or not work.wire or not getattr(work.memory, 'complete', False)
            or not work.memory.storage.startswith('global:') or work.shared_allocations):
        return None
    ty = op.operands[0].typ
    if not ty.shape or any(v.typ.shape and (v.typ.shape, v.typ.layout) != (ty.shape, ty.layout)
                           for v in op.operands):
        return None
    layout = hw.layout(ty)
    # Multiple distinct warp coordinates need a vector of store clocks,
    # not a single-wave replacement. Zero warp bases give a canonical owner
    # even when the runtime predicate does not enable all output elements.
    if any(any(basis) for basis in layout.bases[2]):
        return None
    declared = {family for family, _, amount in work.wave_services if amount > 0.}
    native = {family for family, amount in work.services.items() if amount > 0. and not family.startswith('MEMORY_')}
    if ('VMEM' not in declared or native != declared
            or any(wave != 0 for _, wave, amount in work.wave_services if amount > 0.)):
        return None
    inputs = tuple(('wave-value', uid, 0) if uid in previous else uid for uid in work.inputs)
    frontier = tuple(value for value in inputs if value not in work.inputs)
    store = replace(work, inputs=inputs, logical_wave=0)
    return proved_expansion(work, (store,), 'wave_local', frontier_inputs=frontier)


def collective_steps(work, waves, issue, steps):
    """Validate service conservation for a source-proved collective chain."""
    demand = defaultdict(float)
    for _, port, amount in steps:
        demand[port] += amount
    if (demand.keys() != issue.keys() or not all(math.isclose(value, issue[port], rel_tol=1e-9)
                                                for port, value in demand.items())):
        return None
    return tuple((latency, port, amount, work.services[port] * amount / (demand[port] * waves))
                 for latency, port, amount in steps)


@dataclass(frozen=True)
class WaveExpansion:
    """A certified wave product; no per-wave Work until a calendar needs it."""
    work: Work
    waves: int
    previous: frozenset
    services: dict
    issue: dict
    wave_issue: dict
    completion: dict | None
    stages: tuple | None
    read: bool
    shuffle: int
    transient_read: bool = False
    transient_store: bool = False
    fixed_state: bool = False
    state_release_step: int | None = None
    fallback: object = None

    kind = 'wave_local'
    lds_results = ()

    def args(self, wave):
        return tuple(('wave-value', arg, wave) if arg in self.previous else arg for arg in self.work.inputs)

    def result(self, wave):
        return tuple(('wave-value', value, wave) for value in self.work.outputs)

    @cached_property
    def inputs(self):
        return tuple(dict.fromkeys(arg for wave in range(self.waves) for arg in self.args(wave)))

    @cached_property
    def outputs(self):
        # Collective step temporaries are private to this expansion. Later
        # rewrites can only name a whole SSA result or its wave-value token.
        return self.work.outputs + tuple(v for wave in range(self.waves) for v in self.result(wave))

    @property
    def packet_count(self):
        return self.waves * (len(self.stages) if self.stages else 1) + 1 + bool(self.work.request and self.shuffle >= 0)

    def wave(self, wave):
        work = self.work
        args, outputs = self.args(wave), self.result(wave)
        if self.stages:
            release = len(self.stages) - 1 if self.state_release_step is None else self.state_release_step
            for k, (latency, port, amount, service) in enumerate(self.stages):
                result = (('wave-collective-step', work.outputs[0], wave, k),) if k + 1 < len(self.stages) else outputs
                yield Work(latency, {port: service}, args, result, source=work.source,
                           issue={port: amount}, logical_wave=wave, wave_services=((port, wave, amount),),
                           wave_state_release=self.fixed_state and k == release)
                args = result
        else:
            yield replace(work, services=self.services, inputs=args, issue=self.wave_issue, outputs=outputs,
                          request='', completion=self.completion, source_lowering=None, device_expansion=None,
                          logical_wave=wave,
                          queued_lds_read=self.transient_read or bool(self.read and getattr(work.memory, 'complete', False)),
                          queued_lds_store=self.transient_store or work.queued_lds_store,
                          scratch_begin=False if self.transient_store else work.scratch_begin,
                          scratch_end=False if self.transient_read else work.scratch_end,
                          wave_services=tuple((family, wave, amount) for family, amount in self.issue.items()))

    @cached_property
    def nodes(self):
        parts, ready, shuffles = [], [], []
        for wave in range(self.waves):
            group = tuple(self.wave(wave))
            parts.extend(group)
            ready.extend(group[-1].outputs)
            if self.shuffle >= 0:
                shuffles.extend(group[self.shuffle].outputs)
        if self.work.request and shuffles:
            parts.append(Work(0., inputs=tuple(shuffles), source=self.work.source, request=self.work.request))
        parts.append(Work(0., inputs=tuple(ready), outputs=self.work.outputs, source=self.work.source,
                          request='' if shuffles else self.work.request, scratch_end=self.transient_read))
        return tuple(parts)

    def admissions(self, placement, count):
        # The only lane-labelled inputs to reserve() select one logical wave.
        # Changing that wave rotates the occupied SIMD; it cannot change the
        # number of reserved ports. Both suffix joins are clock-only.
        return self.waves * sum(count(part, placement) for part in self.wave(0))

    def certified(self):
        work = self.work
        # Fresh namespaces discharge the dependency/effect checks from
        # proved_expansion without constructing the Cartesian wave product.
        # Less regular inputs still use the original general proof.
        if (self.waves < 1 or any(type(v) is not int for v in (*work.inputs, *work.outputs)) or
                len(set(work.outputs)) != len(work.outputs) or work.backing_charges or
                self.stages and (work.reads or work.writes)):
            return False
        service = {}
        one_wave = tuple((port, amount) for _, port, _, amount in self.stages) if self.stages else tuple(self.services.items())
        # Keep the legacy summation and its exact admission tolerance.
        for _ in range(self.waves):
            for port, amount in one_wave:
                service[port] = service.get(port, 0.) + amount
        return all(math.isclose(amount, other.get(key, 0.), rel_tol=1e-9, abs_tol=1e-9)
                   for mapping, other in ((service, work.services), (work.services, service))
                   for key, amount in mapping.items())


def expose_wave_frontiers(hw, nodes, evidence, simds):
    """Bind wave-local SSA without weakening memory effect ordering.

    A CTA with more waves than SIMD slots time-shares those slots. Keeping
    each wave's production/consumption chain lets a ready wave issue while
    its sibling waits. Homogeneous local loads, literal scalar LDS reads,
    published reductions and proved same-word atomics can supply waves separately.
    Their bank work and complete LGKM join remain visible to publication,
    memory hazards and control. Collective issue phases are useful even for one wave: another
    resident CTA may use the other port.
    """
    waves = hw.p.warps
    time_shared = waves > simds
    operations = {op.uid: op for op in hw.p.operations}
    if (not time_shared and not any(op.opcode in ('tt.scan', 'tt.reduce', 'tt.atomic_rmw') or
                                    (waves > 1 and op.opcode == 'tt.dot') for op in operations.values())
            and not any(w.wave_memory_release is not None or
                        (w.source_lowering is not None and (
                            w.scratch_end and getattr(w.source_lowering[1], 'layout_scratch_wave_read', False)
                            or waves > 1 and getattr(w.source_lowering[1], 'local_load_wave_read', False)))
                        for w in walk(nodes))):
        return nodes
    # Whole completion can stand for identical per-wave requests at cnt(0).
    # A partial wait would require distinct outstanding queues, which this
    # source pass does not infer from TTGIR.
    partial_lgkm = bool(counter_limits(nodes).get('lgkm', 0))
    capture_rmw = (not partial_lgkm and any(op.opcode=='tt.atomic_rmw' for op in operations.values())
                   and any(w.atomic_wave_release is not None and not w.atomic_wave_release.returned for w in walk(nodes)))

    def scope(body, captured=()):
        bound, atomic_results, reduction_results, load_results = set(), set(), set(), set()
        register_ready = {}
        captured=set(captured)
        scratch_inputs = {value for work in body if isinstance(work, Work) and work.scratch_begin
                          and work.source_lowering is not None
                          and work.source_lowering[1].layout_scratch_wave_store for value in work.inputs}
        out = []
        for position, work in enumerate(body):
            if isinstance(work, Loop):
                # A genuinely outer SSA value remains available by wave in
                # every iteration. A carried/redefined value does not: we
                # have no proof of token identity across the latch. Use
                # captures only for nonreturn admissions, not for exporting
                # loop results or arbitrary whole-SSA consumers.
                incoming=()
                if capture_rmw and (captured or bound):
                    carry={uid for binding in work.carried for uid in binding}
                    incoming=(captured|bound)-carry
                    if incoming:
                        incoming.difference_update(v for member in walk(work.body) for v in member.outputs)
                out.append(replace(work, body=scope(work.body,incoming)))
                bound.clear()
                register_ready.clear()
                atomic_results.clear()
                reduction_results.clear()
                load_results.clear()
                captured.clear()
                continue
            if isinstance(work, Flow):
                out.append(replace(work, blocks=tuple((name, scope(block), parents) for name, block, parents in work.blocks)))
                bound.clear()
                register_ready.clear()
                atomic_results.clear()
                reduction_results.clear()
                load_results.clear()
                captured.clear()
                continue
            out.append(work)
            if work.barrier or work.gate or work.in_order or work.waits:
                register_ready.clear()
                if _scratch_fence(work):
                    # A full CTA rendezvous changes the control clock,
                    # not the owner of an already defined SSA register.
                    # Each later wave still joins this fence and its own
                    # ready token; no younger LGKM event crosses it.
                    bound.difference_update(work.outputs)
                else:
                    bound.clear()
                atomic_results.clear()
                reduction_results.clear()
                load_results.clear()
                captured.clear()
                continue
            previous = set(work.inputs) & bound
            follows_atomic = not atomic_results.isdisjoint(work.inputs)
            follows_reduction = not reduction_results.isdisjoint(work.inputs)
            follows_load = not load_results.isdisjoint(work.inputs)
            bound.difference_update(work.outputs)
            atomic_results.difference_update(work.outputs)
            reduction_results.difference_update(work.outputs)
            load_results.difference_update(work.outputs)
            for value in work.outputs:
                register_ready.pop(value, None)
            op = operations.get(work.source_operation)
            if work.wave_memory_release is not None and op is not None:
                expansion = work.wave_memory_release.admit(work, previous)
                if expansion is not None:
                    out[-1] = replace(work, device_expansion=expansion)
                    bound.update(work.outputs)
                    load_results.update(work.outputs)
                    if work.wave_memory_release.register_halves:
                        register_ready[work.outputs[0]] = work.wave_memory_release.register_halves
                    evidence.append((work.source, waves, bool(previous)))
                    continue
            if register_ready and op is not None:
                split = split_packet_pointwise(hw, work, op, register_ready, previous)
                if split is not None:
                    expansion, ready = split
                    out[-1] = replace(work, device_expansion=expansion)
                    bound.update(work.outputs)
                    if follows_load:
                        load_results.update(work.outputs)
                    register_ready[work.outputs[0]] = ready
                    evidence.append((work.source, waves, bool(previous)))
                    continue
            staged = None
            compact_circuit = None
            if (op is not None and work.device_expansion is not None and work.source_lowering
                    and not work.lds_results and not work.memory and (time_shared or previous)
                    and work.device_expansion.kind in ('component_circuit', 'shuffle_byte_index')
                    and _wave_local(hw, op, work)):
                kind = work.device_expansion.kind
                if kind == 'component_circuit' and not work.request:
                    circuit = work.source_lowering[1].component_circuit
                    staged = wave_local_circuit(work, op.uid, circuit, waves, previous)
                    if staged is None and work.services.keys() == {'VALU'}:
                        # A large component graph can still bind independent
                        # waves. Keep its intra-wave tail and the full issue
                        # bill instead of reconstructing every component.
                        compact_circuit = work.device_expansion
                elif kind == 'shuffle_byte_index' and not partial_lgkm:
                    staged = wave_local_shuffle(work, op.uid, waves, previous)
            if staged is not None:
                out[-1] = replace(work, device_expansion=staged)
                bound.update(work.outputs)
                if follows_atomic:
                    atomic_results.update(work.outputs)
                if follows_reduction:
                    reduction_results.update(work.outputs)
                if follows_load:
                    load_results.update(work.outputs)
                evidence.append((work.source, waves, bool(previous)))
                continue
            if (op is None or (work.device_expansion is not None and compact_circuit is None) or work.lds_results
                    or work.request not in ('', 'lgkm') or (work.request == 'lgkm' and partial_lgkm)):
                continue
            if work.atomic_wave_release is not None:
                returns=work.atomic_wave_release.returned
                if returns:
                    atomic=returning_atomic_waves(work,waves,previous)
                else:
                    previous|=captured.intersection(work.inputs)
                    atomic=nonreturn_atomic_waves(work,waves,previous)
                if atomic is not None:
                    out[-1] = atomic
                    if returns:
                        bound.update(work.outputs)
                        atomic_results.update(work.outputs)
                    evidence.append((work.source, waves, bool(previous)))
                continue
            if work.lds_ticket_packets and follows_atomic:
                scatter = expand_ticket_scatter(work, previous)
                if scatter is not None:
                    out[-1] = replace(work, device_expansion=scatter)
                    evidence.append((work.source, waves, True))
                continue
            if work.writes and previous and op.opcode == 'hcug.buffer_store':
                store = owner_store(hw, op, work, previous)
                if store is not None:
                    out[-1] = replace(work, device_expansion=store)
                    evidence.append((work.source, 1, True))
                continue
            plan = work.source_lowering[1] if work.source_lowering else None
            recipe = getattr(plan, 'wave_steps', ())
            fixed_state = bool(recipe and getattr(plan, 'fixed_wave_math', False))
            if fixed_state and not getattr(hw, 'source_wave_dispatch', False):
                recipe = ()
            published = _published_scratch_read(op, work, out[-2] if len(out) > 1 else None)
            local_load = (waves > 1 and op.opcode == 'ttg.local_load'
                          and getattr(plan, 'local_load_wave_read', False) and _explicit_lds_read(work))
            scratch_store = bool(previous and work.scratch_begin
                                 and _published_scratch_store(op, work, body, position, operations))
            matrix = (waves > 1 and op.opcode == 'tt.dot' and plan is not None
                      and (time_shared or previous or not scratch_inputs.isdisjoint(work.outputs))
                      and matrix_mode(hw, work) is not None)
            if not (time_shared or recipe or follows_atomic or published or local_load or scratch_store
                    or follows_reduction or follows_load or matrix):
                continue
            read = published or local_load or _scalar_lds_read(hw, op, work)
            lds_payload = read or scratch_store
            if not lds_payload and (work.memory or work.reads or work.writes or work.shared_allocations
                                    or not (matrix or _wave_local(hw, op, work))):
                continue
            shared = {'LDS_MEMORY'} if lds_payload else set()
            issue = _partition(work, waves, shared)
            if issue is None or not (issue or previous):
                continue
            per_wave = {key: val / waves for key, val in work.services.items()}
            wave_issue = dict(issue, LDS_MEMORY=work.issue['LDS_MEMORY'] / waves) if lds_payload else issue
            completion = {'LDS_MEMORY': work.completion['LDS_MEMORY'] / waves} if lds_payload else None
            stages = collective_steps(work, waves, issue, recipe) if recipe else None
            if not (time_shared or stages or follows_atomic or published or local_load or scratch_store
                    or follows_reduction or follows_load or matrix):
                continue
            last_shuffle = max((k for k, (_, port, _, _) in enumerate(stages or ()) if port == 'LGKM'), default=-1)
            recipe = WaveExpansion(work, waves, frozenset(previous), per_wave, issue, wave_issue,
                                   completion, stages, read, last_shuffle, transient_read=published,
                                   transient_store=scratch_store, fixed_state=fixed_state and bool(stages),
                                   state_release_step=getattr(plan, 'wave_state_release_step', None),
                                   fallback=compact_circuit)
            expansion = None
            if (not work.services and not work.latency and len(work.inputs) == len(work.outputs) == 1
                    and not (work.memory or work.reads or work.writes or work.request or work.counter
                             or work.issue_results or work.wave_state_release or work.loop_issue_boundary
                             or work.scratch_begin or work.scratch_end)
                    and work.inputs[0] in previous):
                # The view is one zero-instruction clock transfer. Rebinding
                # the SSA names does not need a scheduled event per wave.
                pairs = tuple((recipe.args(w)[0], recipe.result(w)[0]) for w in range(waves))
                ins, outs = zip(*pairs)
                transfer = Work(0., inputs=ins, outputs=(*outs, *work.outputs), source=work.source,
                                clock_transfers=tuple(((src,), dst, None) for src, dst in pairs))
                expansion = proved_expansion(work, (transfer,), 'wave_local', frontier_inputs=ins)
            if fixed_state and stages and getattr(hw, 'single_cta_issue_detail', False):
                expansion = wave_local_circuit(work, op.uid, getattr(plan, 'wave_private_circuit', None),
                                               waves, previous, fixed_state=True)
            if expansion is None and recipe.certified():
                expansion = recipe
            elif expansion is None:
                frontiers = (('wave-value', value, wave) for wave in range(waves) for value in previous)
                expansion = proved_expansion(work, recipe.nodes, 'wave_local', frontier_inputs=frontiers)
            if expansion is not None:
                out[-1] = replace(work, device_expansion=expansion)
                bound.update(work.outputs)
                if follows_atomic:
                    atomic_results.update(work.outputs)
                if published or follows_reduction:
                    reduction_results.update(work.outputs)
                if local_load or follows_load:
                    load_results.update(work.outputs)
                evidence.append((work.source, waves, bool(previous)))
        return out

    return scope(nodes)
