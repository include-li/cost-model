"""Independent logical-wave dependencies on a time-shared SIMD."""

from collections import defaultdict
from dataclasses import replace
import math

from .algebra import Flow, Loop, Work, counter_limits, proved_expansion
from .source_view_frontier import view_registers


def _wave_local(hw, op, work):
    if not op.results or work.outputs != tuple(v.uid for v in op.results):
        return False
    if op.opcode in ('tt.reshape', 'tt.split') and len(op.operands) == 1 and not work.services and not work.latency:
        origin = hw.layout(op.operands[0].typ)
        return all(view_registers(origin, hw.layout(v.typ), None if op.opcode == 'tt.reshape' else i) is not None
                   for i, v in enumerate(op.results))
    if len(op.results) != 1:
        return False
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
    if (not op.opcode.startswith(('arith.', 'math.')) and op.opcode not in
            ('tt.fp_to_fp', 'tt.clampf', 'tt.addptr', 'tt.make_range',
             'tt.get_program_id', 'tt.get_num_programs')):
        return False
    result = op.results[0].typ
    return all(not v.typ.shape or (v.typ.shape, v.typ.layout) == (result.shape, result.layout) for v in op.operands)


def _partition(work, waves):
    """Prove that one whole instruction's work was replicated in every wave."""
    ports = defaultdict(dict)
    for port, lane, amount in work.wave_services:
        if lane in ports[port]:
            return None
        ports[port][lane] = amount
    if ports.keys() != work.services.keys() or ports.keys() != (work.issue or {}).keys():
        return None
    if any(set(row) != set(range(waves)) or not all(math.isclose(amount, row[0], rel_tol=1e-9)
            for amount in row.values()) for row in ports.values()):
        return None
    return {family: rows[0] for family, rows in ports.items()}


def expose_wave_frontiers(hw, nodes, evidence, simds):
    """Bind wave-local SSA in each scope without splitting memory effects.

    A CTA with more waves than SIMD slots time-shares those slots. Keeping
    each wave's local production/consumption chain lets a ready wave issue
    while its sibling waits. Whole CTA synchronization, control, access
    chronology and values that may have crossed waves keep their join.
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
            if (op is None or work.device_expansion is not None or work.memory or work.reads or work.writes
                    or work.lds_results or work.shared_allocations or work.request not in ('', 'lgkm')
                    or (work.request == 'lgkm' and partial_lgkm) or not _wave_local(hw, op, work)):
                continue
            issue = _partition(work, waves)
            if issue is None or not (issue or previous):
                continue
            per_wave = {key: val / waves for key, val in work.services.items()}
            parts = []
            frontiers = set()
            for wave in range(waves):
                args = tuple(('wave-value', arg, wave) if arg in previous else arg for arg in work.inputs)
                frontiers.update(value for arg, value in zip(work.inputs, args) if arg in previous)
                parts.append(Work(work.latency, per_wave, args,
                                  tuple(('wave-value', value, wave) for value in work.outputs), source=work.source,
                                  issue=issue, logical_wave=wave, counter=work.counter,
                                  issue_scope=work.issue_scope,
                                  wave_services=tuple((family, wave, amount) for family, amount in issue.items())))
            parts.append(Work(0., inputs=tuple(value for part in parts for value in part.outputs),
                              outputs=work.outputs, source=work.source, request=work.request))
            expansion = proved_expansion(work, parts, 'wave_local', frontier_inputs=frontiers)
            if expansion is not None:
                out[-1] = replace(work, device_expansion=expansion)
                bound.update(work.outputs)
                evidence.append((work.source, waves, bool(previous)))
        return out

    return scope(nodes)
