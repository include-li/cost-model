"""Independent logical-wave dependencies on a time-shared SIMD."""

from collections import defaultdict
from dataclasses import replace
import math

from ..models.ttgir.scalar_memory import plain_load
from .algebra import Flow, Loop, Work, counter_limits, proved_expansion
from .source_atomic_packets import returning_atomic_waves
from .source_ticket_packets import expand_ticket_scatter
from .source_lds_address import literal_lds_read_address
from .source_view_frontier import view_registers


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


def _lds_wave_read(hw, op, work):
    """Prove which LDS returns can expose the destination's logical wave.

    Exact LDS packets still carry their allocation read effect. For a
    transient conversion the publication and reuse fences are already in
    the source graph; scratch_end marks its final read phase, not an alias
    claim for arbitrary hidden storage.
    """
    pointer = op.operands[0].producer if plain_load(op) else None
    full_outputs = work.outputs == tuple(v.uid for v in op.results)
    explicit = (work.reads and not work.writes and len(work.shared_allocations) == 1 and work.memory and (
        work.uniform_lds_packet
        or full_outputs and pointer is not None and literal_lds_read_address(hw, pointer) is not None
        or full_outputs and op.opcode == 'ttg.local_load' and getattr(work.memory, 'complete', False)))
    scratch = (work.scratch_end and not work.memory and not work.reads and not work.writes
               and full_outputs and op.opcode == 'ttg.convert_layout')
    return ((explicit or scratch) and work.request == 'lgkm' and work.lds_completion_tail is not None
            and set(work.services) == {'LGKM', 'LDS_MEMORY'}
            and work.completion is not None and 'LDS_MEMORY' in work.completion
            and work.issue is not None and 'LDS_MEMORY' in work.issue)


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
    # Strict division and software integer div/rem can use fixed wave
    # state over a multi-instruction recurrence. Their aggregate contract
    # supplies no boundary at which other wave-local work may enter it.
    if op.opcode in ('arith.divf', 'arith.remf', 'arith.divsi', 'arith.divui', 'arith.remsi', 'arith.remui'):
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


def expose_wave_frontiers(hw, nodes, evidence, simds, *, lds_evidence=None):
    """Bind wave-local SSA without weakening memory effect ordering.

    A CTA with more waves than SIMD slots time-shares those slots. Keeping
    each wave's production/consumption chain lets a ready wave issue while
    its sibling waits. Literal scalar LDS reads can also supply each wave
    separately, as can a proved same-word atomic return. Their bank work and
    complete LGKM join remain visible to publication, memory hazards and
    control. Collective issue phases are useful even for one wave: another
    resident CTA may use the other port.
    """
    waves = hw.p.warps
    time_shared = waves > simds
    operations = {op.uid: op for op in hw.p.operations}
    if not time_shared and not any(op.opcode in ('tt.scan', 'tt.reduce', 'tt.atomic_rmw', 'ttg.convert_layout', 'ttg.local_load') for op in operations.values()):
        return nodes
    # Whole completion can stand for identical per-wave requests at cnt(0).
    # A partial wait would require distinct outstanding queues, which this
    # source pass does not infer from TTGIR.
    partial_lgkm = bool(counter_limits(nodes).get('lgkm', 0))

    def scope(body):
        bound, atomic_results, lds_returns = set(), set(), set()
        out = []
        for work in body:
            if isinstance(work, Loop):
                out.append(replace(work, body=scope(work.body)))
                bound.clear()
                atomic_results.clear()
                lds_returns.clear()
                continue
            if isinstance(work, Flow):
                out.append(replace(work, blocks=tuple((name, scope(block), parents) for name, block, parents in work.blocks)))
                bound.clear()
                atomic_results.clear()
                lds_returns.clear()
                continue
            out.append(work)
            if work.barrier or work.gate or work.in_order or work.waits:
                bound.clear()
                atomic_results.clear()
                lds_returns.clear()
                continue
            previous = set(work.inputs) & bound
            follows_atomic = not atomic_results.isdisjoint(work.inputs)
            follows_lds = not lds_returns.isdisjoint(work.inputs)
            bound.difference_update(work.outputs)
            atomic_results.difference_update(work.outputs)
            lds_returns.difference_update(work.outputs)
            op = operations.get(work.source_operation)
            if (op is None or work.device_expansion is not None or work.lds_results
                    or work.request not in ('', 'lgkm') or (work.request == 'lgkm' and partial_lgkm)):
                continue
            if work.atomic_wave_release is not None:
                atomic = returning_atomic_waves(work, waves, previous)
                if atomic is not None:
                    out[-1] = atomic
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
            recipe = getattr(work.source_lowering[1], 'wave_steps', ()) if work.source_lowering else ()
            read = waves > 1 and _lds_wave_read(hw, op, work)
            if not time_shared and not recipe and not (follows_atomic or read or follows_lds):
                continue
            if not read and (work.memory or work.reads or work.writes or work.shared_allocations
                             or not _wave_local(hw, op, work)):
                continue
            shared = {'LDS_MEMORY'} if read else set()
            issue = _partition(work, waves, shared)
            if issue is None or not (issue or previous):
                continue
            per_wave = {key: val / waves for key, val in work.services.items()}
            wave_issue = issue if not read else dict(issue, LDS_MEMORY=work.issue['LDS_MEMORY'] / waves)
            completion = {'LDS_MEMORY': work.completion['LDS_MEMORY'] / waves} if read else None
            parts = []
            frontiers = set()
            stages = collective_steps(work, waves, issue, recipe) if recipe else None
            if not time_shared and not stages and not (follows_atomic or read or follows_lds):
                continue
            shuffle_tails = []
            last_shuffle = max((k for k, (_, port, _, _) in enumerate(stages or ()) if port == 'LGKM'), default=-1)
            ready_outputs = []
            for wave in range(waves):
                args = tuple(('wave-value', arg, wave) if arg in previous else arg for arg in work.inputs)
                frontiers.update(value for arg, value in zip(work.inputs, args) if arg in previous)
                outputs = tuple(('wave-value', value, wave) for value in work.outputs)
                ready_outputs.extend(outputs)
                if stages:
                    # Full same-wave round dependencies; no partial counter
                    # wait or component-level LLVM scheduling is inferred.
                    for k, (latency, port, amount, service) in enumerate(stages):
                        result = (('wave-collective-step', work.outputs[0], wave, k),) if k + 1 < len(stages) else outputs
                        parts.append(Work(latency, {port: service}, args, result, source=work.source,
                                          issue={port: amount}, logical_wave=wave,
                                          wave_services=((port, wave, amount),)))
                        if k == last_shuffle:
                            shuffle_tails.extend(result)
                        args = result
                else:
                    parts.append(replace(work, services=per_wave, inputs=args, issue=wave_issue, outputs=outputs,
                                         request='', completion=completion, source_lowering=None, logical_wave=wave,
                                         queued_lds_read=bool(read and (work.scratch_end or getattr(work.memory, 'complete', False))),
                                         wave_services=tuple((family, wave, amount) for family, amount in issue.items())))
            if work.request and shuffle_tails:
                # Publication waits for the actual final permutation in
                # each wave, not for the subsequent arithmetic writeback.
                parts.append(Work(0., inputs=tuple(shuffle_tails), source=work.source, request=work.request))
            parts.append(Work(0., inputs=tuple(ready_outputs), outputs=work.outputs,
                              source=work.source, request='' if shuffle_tails else work.request))
            expansion = proved_expansion(work, parts, 'wave_local', frontier_inputs=frontiers)
            if expansion is not None:
                out[-1] = replace(work, device_expansion=expansion)
                bound.update(work.outputs)
                if follows_atomic:
                    atomic_results.update(work.outputs)
                if read or follows_lds:
                    lds_returns.update(work.outputs)
                if read and lds_evidence is not None:
                    lds_evidence.append({'line': work.source, 'waves': waves,
                                         'op': op.opcode, 'transient_scratch': work.scratch_end})
                evidence.append((work.source, waves, bool(previous)))
        return out

    return scope(nodes)
