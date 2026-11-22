"""Independent logical-wave dependencies on a time-shared SIMD."""

from collections import defaultdict
from dataclasses import replace
import math

from ..models.ttgir.scalar_memory import plain_load
from .algebra import Flow, Loop, Work, counter_limits, proved_expansion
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


def _scalar_lds_read(hw, op, work):
    pointer = op.operands[0].producer if plain_load(op) else None
    address_proved = (work.uniform_lds_packet or
                      pointer is not None and work.outputs == tuple(v.uid for v in op.results)
                      and literal_lds_read_address(hw, pointer) is not None)
    return (address_proved and len(work.shared_allocations) == 1 and work.memory
            and work.reads and not work.writes and work.request == 'lgkm'
            and work.lds_completion_tail is not None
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


def scan_steps(work, waves, issue):
    """The source-known wave scan circuit keeps the primitive service sum."""
    if not work.source_lowering or work.source_lowering[0].opcode != 'tt.scan':
        return None
    steps = work.source_lowering[1].wave_steps
    demand = defaultdict(float)
    for _, port, amount in steps:
        demand[port] += amount
    if (demand.keys() != issue.keys() or not all(math.isclose(value, issue[port], rel_tol=1e-9)
                                                for port, value in demand.items())):
        return None
    return tuple((latency, port, amount, work.services[port] * amount / (demand[port] * waves))
                 for latency, port, amount in steps)


def expose_wave_frontiers(hw, nodes, evidence, simds):
    """Bind wave-local SSA in each scope without splitting memory effects.

    A CTA with more waves than SIMD slots time-shares those slots. Keeping
    each wave's production/consumption chain lets a ready wave issue while
    its sibling waits. Literal scalar LDS reads can also supply each wave
    separately. Their bank work and complete LGKM join remain visible to
    publication, memory hazards and control.
    """
    waves = hw.p.warps
    if waves <= simds:
        return nodes
    operations = {op.uid: op for op in hw.p.operations}
    # Whole completion can stand for identical per-wave requests at cnt(0).
    # A partial wait would require distinct outstanding queues, which this
    # source pass does not infer from TTGIR.
    partial_lgkm = bool(counter_limits(nodes).get('lgkm', 0))

    def scope(body):
        bound = set()
        out = []
        for work in body:
            if isinstance(work, Loop):
                out.append(replace(work, body=scope(work.body)))
                bound.clear()
                continue
            if isinstance(work, Flow):
                out.append(replace(work, blocks=tuple((name, scope(block), parents) for name, block, parents in work.blocks)))
                bound.clear()
                continue
            out.append(work)
            if work.barrier or work.gate or work.in_order or work.waits:
                bound.clear()
                continue
            previous = set(work.inputs) & bound
            bound.difference_update(work.outputs)
            op = operations.get(work.source_operation)
            if (op is None or work.device_expansion is not None or work.lds_results
                    or work.request not in ('', 'lgkm') or (work.request == 'lgkm' and partial_lgkm)):
                continue
            read = _scalar_lds_read(hw, op, work)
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
            stages = scan_steps(work, waves, issue)
            ready_outputs = []
            for wave in range(waves):
                args = tuple(('wave-value', arg, wave) if arg in previous else arg for arg in work.inputs)
                frontiers.update(value for arg, value in zip(work.inputs, args) if arg in previous)
                outputs = tuple(('wave-value', value, wave) for value in work.outputs)
                ready_outputs.extend(outputs)
                if stages:
                    # Same-wave data edges order shuffles, combiner and
                    # masks. Other waves can use the independent pipelines
                    # without waiting for this entire scan to return.
                    for k, (latency, port, amount, service) in enumerate(stages):
                        result = (('wave-scan-step', work.outputs[0], wave, k),) if k + 1 < len(stages) else outputs
                        parts.append(Work(latency, {port: service}, args, result, source=work.source,
                                          issue={port: amount}, logical_wave=wave,
                                          wave_services=((port, wave, amount),)))
                        args = result
                else:
                    parts.append(replace(work, services=per_wave, inputs=args, issue=wave_issue, outputs=outputs,
                                         request='', completion=completion, source_lowering=None, logical_wave=wave,
                                         wave_services=tuple((family, wave, amount) for family, amount in issue.items())))
            parts.append(Work(0., inputs=tuple(ready_outputs), outputs=work.outputs,
                              source=work.source, request=work.request))
            expansion = proved_expansion(work, parts, 'wave_local', frontier_inputs=frontiers)
            if expansion is not None:
                out[-1] = replace(work, device_expansion=expansion)
                bound.update(work.outputs)
                evidence.append((work.source, waves, bool(previous)))
        return out

    return scope(nodes)
