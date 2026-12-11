"""Replay proved loop trip counts using the symbolic address schedule."""
from dataclasses import dataclass, replace
from itertools import groupby
from types import SimpleNamespace

from ..models.static_memory import pointer_roots, written_bases
from ..models.ttgir.runtime_estimates import runtime_dependent
from ..models.ttgir.ttgir_integer_loops import scalar_integer
from ..storage import identity
from .algebra import Flow, Loop, Work


# Single-CTA replay evaluates the longest path. Bound the number of compact
# transfers it builds even when the input proof can enumerate many CTAs.
MAX_REPLAY_PATHS = 8


@dataclass(frozen=True)
class LoopVisits:
    operation: int
    segments: tuple  # (repetitions, child loop visits for one cycle)


class _UnshareableControl(Exception):
    pass


def control_shape(program, *, load_bases=None):
    """Identify the structured scalar slice used by the fixed-case walker.

    A layout-dependent value, opaque producer, or CFG edge declines sharing.
    Region order matters, including regions whose bodies contain no controls.
    Each value gets a local SSA number so equal expressions cannot erase an
    edge or confuse two independent loop carries.
    """
    regions, controls, loop_slots = [], [], {}
    arguments = {value.uid: index for index, value in enumerate(program.arguments)}
    values, expressions = {}, []

    def index(region):
        if len(region.blocks) > 1:
            raise _UnshareableControl
        regions.append(region)
        structure = []
        for op in region.operations:
            if load_bases is not None and op.opcode.startswith('hcug.buffer_atomic'):
                raise _UnshareableControl
            if op.opcode in ('scf.for', 'scf.if'):
                slot = len(controls)
                controls.append(op)
                if op.opcode == 'scf.for':
                    if op.induction is None or len(op.bounds) != 3:
                        raise _UnshareableControl
                    loop_slots[op.induction.uid] = slot, 'index', 0
                    for position, carry in enumerate(op.loop_arguments):
                        loop_slots[carry.uid] = slot, 'carry', position
                structure.append((op.opcode, slot, op.attrs.get('unsignedCmp', False),
                                  tuple(index(child) for child in op.regions)))
            elif op.opcode.startswith(('scf.', 'cf.')) and op.opcode != 'scf.yield':
                raise _UnshareableControl
            elif op.regions:
                structure.append((op.opcode, tuple(index(child) for child in op.regions)))
        return tuple(structure)

    def expression(value):
        if value is None or value.typ.shape or value.typ.storage != 'register':
            raise _UnshareableControl
        prior = values.get(value.uid)
        if prior is not None:
            return prior
        ordinal = values[value.uid] = len(expressions)
        expressions.append(None)
        op = value.producer
        if value.uid in arguments:
            form = 'argument', arguments[value.uid], value.name, value.alignment
        elif value.uid in loop_slots:
            form = loop_slots[value.uid]
        elif op is None:
            raise _UnshareableControl
        elif op.opcode in ('scf.for', 'scf.if'):
            form = 'result', control_indices[op.uid], value.result_index
        elif op.opcode.startswith('arith.') or op.opcode in (
                'tt.get_program_id', 'tt.get_num_programs', 'tt.addptr', 'tt.load', 'hcug.buffer_load'):
            if load_bases is not None and op.opcode in ('tt.load', 'hcug.buffer_load'):
                if not op.operands:
                    raise _UnshareableControl
                load_bases.update(pointer_roots(program, op.operands[0]))
            form = op.opcode, op.attrs, value.result_index, tuple(expression(v) for v in op.operands)
        else:
            raise _UnshareableControl
        expressions[ordinal] = value.typ.element, form, runtime_dependent(value) if load_bases is not None else None
        return ordinal

    try:
        structure = index(program.root)
        control_indices = {op.uid: slot for slot, op in enumerate(controls)}
        control_edges = []
        for op in controls:
            if op.opcode == 'scf.for':
                # Exact integer transfer eligibility is itself part of the
                # proof. Tensor carries do not enter the scalar evaluator.
                integer_carries = bool(op.loop_arguments) and all(map(scalar_integer, op.loop_arguments))
                slots = tuple(expression(v.initial) if not v.typ.shape else None for v in op.loop_arguments)
                control_edges.append((tuple(map(expression, op.bounds)), slots, integer_carries))
            else:
                control_edges.append(tuple(map(expression, op.operands)))
            for child in op.regions:
                terminal = child.operations[-1] if child.operations else None
                if terminal is None or terminal.opcode != 'scf.yield':
                    raise _UnshareableControl
                control_edges.append(tuple(expression(v) if not v.typ.shape else None for v in terminal.operands))
    except (_UnshareableControl, RecursionError):
        return None
    signature = identity((program.target, program.wave_size, getattr(program, 'analysis_policy', {}),
                          structure, control_edges, expressions))
    return signature, tuple(op.uid for op in controls), tuple(regions)


def unbound_control_shape(program, instance):
    """Share a scalar failure only when the controlling loads have disjoint writes."""
    reads = set()
    form = control_shape(program, load_bases=reads)
    if form is None or not reads or '*' in reads:
        return None
    try:
        writes = written_bases(program)
    except RecursionError:
        return None
    if '*' in writes:
        return None
    if writes:
        provenance = instance.get('provenance')
        bindings = provenance.get('compiler_buffer_bindings') if isinstance(provenance, dict) else None
        if not isinstance(bindings, dict):
            return None
        storage = {}
        for base in reads | writes:
            binding = bindings.get(base)
            name = binding.get('storage') if isinstance(binding, dict) else None
            if not isinstance(name, str) or not name:
                return None
            storage[base] = name
        if {storage[base] for base in reads} & {storage[base] for base in writes}:
            return None
    signature, sites, _ = form
    return (signature, tuple(sorted(writes))), sites


def _rebind_paths(paths, sites):
    def visits(nodes):
        return tuple(LoopVisits(sites[node.operation], tuple(
            (count, tuple(visits(iteration) for iteration in cycle))
            for count, cycle in node.segments)) for node in nodes)

    return {visits(path): count for path, count in paths.items()}


def freeze_control(certificate, sites, regions):
    slots = {uid: slot for slot, uid in enumerate(sites)}
    return (tuple((slots[uid], value) for uid, value in certificate.loops.items()),
            tuple((slots[uid], value) for uid, value in certificate.branches.items()),
            tuple(certificate.visits.get(region.operations[0].uid, 0) if region.operations else 0
                  for region in regions),
            _rebind_paths(certificate.paths, slots))


def rebind_control(proof, sites, regions):
    loops, branches, region_visits, paths = proof
    return SimpleNamespace(loops={sites[slot]: value for slot, value in loops},
                           branches={sites[slot]: value for slot, value in branches},
                           visits={op.uid: count for region, count in zip(regions, region_visits, strict=True)
                                   for op in region.operations},
                           paths=_rebind_paths(paths, sites))


def _period(sequence):
    border = [0] * len(sequence)
    for index in range(1, len(sequence)):
        length = border[index - 1]
        while length and sequence[index] != sequence[length]:
            length = border[length - 1]
        border[index] = length + (sequence[index] == sequence[length])
    return len(sequence) - border[-1]


def loop_segments(iterations):
    """Keep the entry and exit and fold an exactly repeating middle."""
    sequence = tuple(iterations)
    count = len(sequence)
    groups = tuple((sum(1 for _ in same), (iteration,)) for iteration, same in groupby(sequence))
    work = len(groups) * 2
    for start, stop in ((0, count), (1, count), (0, count - 1), (1, count - 1)):
        if stop - start < 2:
            continue
        period = _period(sequence[start:stop])
        copies = (stop - start) // period
        if copies < 2:
            continue
        end = start + copies * period
        head, tail = sequence[:start], sequence[end:]
        size = period + 1 + len(head) + bool(head) + len(tail) + bool(tail)
        if size < work:
            groups = tuple((repeat, cycle) for repeat, cycle in
                           ((1, head), (copies, sequence[start:start + period]), (1, tail)) if cycle)
            work = size
    return groups


class _IncompatibleLoopTemplate(Exception):
    pass


def specialize_control_paths(nodes, paths):
    """Bind proved counts while reusing the same per-iteration work.

    One cycle of child visits shares a max-plus transfer. Keep the original
    outer scope around the segments and pass its carried clocks from the
    entry through each segment to the result.
    """
    cache = {}

    def bind(body, visits):
        key = id(body), visits
        if key in cache:
            return cache[key]
        pending = iter(visits)
        result = []
        for node in body:
            if isinstance(node, Flow):
                raise _IncompatibleLoopTemplate
            if not isinstance(node, Loop):
                result.append(node)
                continue
            visit = next(pending, None)
            if (visit is None or visit.operation != node.control_site
                    or sum(count * len(cycle) for count, cycle in visit.segments) > node.count):
                raise _IncompatibleLoopTemplate
            if not visit.segments:
                result.append(replace(node, body=[], count=0))
            elif len(visit.segments) == 1:
                repeat, cycle = visit.segments[0]
                result.append(bind_cycle(node, repeat, cycle, node.carried))
            else:
                chunks = []
                for index, (repeat, cycle) in enumerate(visit.segments):
                    carried = tuple((arg, arg if index == 0 else out, step, out)
                                    for arg, _, step, out in node.carried)
                    chunks.append(bind_cycle(node, repeat, cycle, carried))
                carried = tuple((arg, initial, out, out) for arg, initial, _, out in node.carried)
                result.append(replace(node, body=chunks, count=1, carried=carried))
        if next(pending, None) is not None:
            raise _IncompatibleLoopTemplate
        cache[key] = result
        return result

    def bind_cycle(node, repeat, cycle, carried):
        if len(cycle) == 1:
            return replace(node, body=bind(node.body, cycle[0]), count=repeat, carried=carried)
        steps = []
        backedge = tuple(((step,), arg, None) for arg, _, step, _ in carried)
        for index, children in enumerate(cycle):
            if index and backedge:
                steps.append(Work(0., inputs=tuple(values[0] for values, _, _ in backedge),
                                  outputs=tuple(arg for _, arg, _ in backedge), clock_transfers=backedge))
            steps.extend(bind(node.body, children))
        return replace(node, body=steps, count=repeat, carried=carried)

    try:
        total = sum(paths.values())
        return [(bind(nodes, visits), count / total) for visits, count in paths.items()]
    except _IncompatibleLoopTemplate:
        return None
