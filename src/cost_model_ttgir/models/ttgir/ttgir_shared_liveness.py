"""Pre-allocation LDS lifetime facts, not a prediction of backend offsets.

HCU runs alias/liveness analysis and allocates *interfering* intervals, then
can rewrite large layout-conversion scratch before final allocation. A local
allocation without local_dealloc is not live until the end of the kernel.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
import math

from ...core.control import incoming_values
from .ttgir_ir import memdesc_index_stride


@dataclass(frozen=True)
class Descriptor:
    origins: frozenset
    alignment: int

    @property
    def base(self):
        if len(self.origins) == 1:
            root = next(iter(self.origins))
            if root is not None:
                return f'shared:{root}'
        return 'shared:?'


@dataclass(frozen=True)
class SharedAnalysis:
    bytes_by_op: dict
    largest: int
    descriptors: dict
    positions: dict
    intervals: tuple  # (allocation uid, first operation, last real alias use)

    def live_at(self, uid):
        position = self.positions.get(uid)
        if position is None:
            return None
        return frozenset(alloc for alloc, start, end in self.intervals if start <= position <= end)


def shared_analysis(program):
    """Preserve allocation identity/byte alignment through typed descriptors.

    Postorder includes uses in nested regions before their parent. Descriptor
    views, local pointer arithmetic and control-flow forwarding propagate
    allocation identity, not the payload last stored into the descriptor.
    The interval envelope does not predict fragmentation or allocator reuse
    offsets. A branch join can conservatively keep multiple aliases live.
    """
    saved = getattr(program, 'shared_analysis', None)
    if saved is not None:
        return saved
    order = []
    edges = defaultdict(set)
    allocations = {}
    desc_edges = defaultdict(set)
    desc_inputs = set()
    desc_seeds = {}

    def forward(dst, src, byte_stride=0):
        if dst.typ.storage == 'shared' or dst.typ.pointer:
            edges[src.uid].add(dst.uid)
        if dst.typ.storage == src.typ.storage == 'shared':
            desc_edges[src.uid].add((dst.uid, byte_stride))
            desc_inputs.add(dst.uid)

    def bind(destinations, sources):
        for dst, src in zip(destinations, sources):
            if src is not None:
                forward(dst, src)

    def walk(region):
        predecessors = [name for name, ops in region.blocks.items()
                        if ops and ops[-1].opcode in ('cf.br', 'cf.cond_br')]
        for block, arguments in region.block_arguments.items():
            if any(v.typ.storage == 'shared' or v.typ.pointer for v in arguments):
                for dst, sources in incoming_values(region, block, predecessors).items():
                    for source in sources:
                        forward(program.values[dst], source)
        for op in region.operations:
            for child in op.regions:
                walk(child)
            code = op.opcode
            if code == 'ttg.local_alloc':
                for v in op.results:
                    if v.typ.storage == 'shared':
                        allocations[v.uid] = (len(order), math.prod(v.typ.allocation_shape) * v.typ.bytes)
                        # SharedEncodingTrait's default and LocalAllocOp's
                        # explicit alignment take effect at allocation.
                        alignment = op.attrs.get('alignment', 16)
                        plain = 'swizzled_shared' in program.layouts.raw(v.typ.layout)
                        desc_seeds[v.uid] = Descriptor(frozenset((v.uid,)),
                                                       alignment if plain and alignment > 0 else 1)
            elif code == 'ttg.memdesc_index' and op.operands:
                src = op.operands[0]
                for dst in op.results:
                    forward(dst, src, memdesc_index_stride(program, src.typ, dst.typ))
            elif code.startswith('ttg.memdesc_') or code in (
                'tle.local_pointers', 'tt.addptr', 'tt.bitcast', 'tt.splat',
                'tt.broadcast', 'tt.reshape', 'tt.trans', 'tt.expand_dims',
                'ttg.convert_layout', 'arith.select', 'arith.bitcast',
            ):
                for dst in op.results:
                    candidates = op.operands[1:] if code == 'arith.select' else op.operands
                    for src in candidates:
                        # An unproved view can retain storage identity but
                        # not the allocation's full byte alignment.
                        forward(dst, src, None if code.startswith('ttg.memdesc_') else 0)
            elif code in ('scf.for', 'scf.while', 'scf.if'):
                for argument in op.loop_arguments:
                    if argument.initial is not None:
                        forward(argument, argument.initial)
                for child in op.regions:
                    bind(child.arguments, op.loop_arguments)
                    for term in child.operations:
                        if term.opcode == 'scf.yield':
                            bind(op.results, term.operands)
                            bind(op.loop_arguments, term.operands)
                        elif term.opcode == 'scf.condition':
                            bind(op.results, term.operands[1:])
                            if len(op.regions) == 2:
                                bind(op.regions[-1].arguments, term.operands[1:])
                bind(op.results, op.loop_arguments)
            order.append(op)

    walk(program.root)

    # Include unknown incoming parameter/producers explicitly; a join of a
    # known view and an opaque view does not prove they use the same buffer.
    shared_ids = {v.uid for v in program.values.values() if v.typ.storage == 'shared'}
    unknown = Descriptor(frozenset((None,)), 1)
    facts = {uid: unknown for uid in shared_ids - desc_inputs - set(desc_seeds)}
    facts.update(desc_seeds)

    def propagate(seeds):
        pending = deque(seeds)
        in_queue = set(seeds)
        while pending:
            uid = pending.popleft()
            in_queue.remove(uid)
            fact = facts[uid]
            for dest, stride in desc_edges[uid]:
                alignment = math.gcd(fact.alignment, stride) if stride is not None else 1
                before = facts.get(dest)
                after = (Descriptor(before.origins | fact.origins, math.gcd(before.alignment, alignment))
                         if before else Descriptor(fact.origins, alignment))
                if before != after:
                    facts[dest] = after
                    if dest not in in_queue:
                        pending.append(dest)
                        in_queue.add(dest)

    propagate(facts)
    unbound = shared_ids - set(facts)
    facts.update(dict.fromkeys(unbound, unknown))
    propagate(unbound)
    aliases = defaultdict(set, {uid: {uid} for uid in allocations})
    pending = deque(allocations)
    while pending:
        uid = pending.popleft()
        for target in edges[uid]:
            novel = aliases[uid] - aliases[target]
            if novel:
                aliases[target].update(novel)
                pending.append(target)

    last_use = {uid: pos for uid, (pos, _) in allocations.items()}
    for pos, op in enumerate(order):
        # Dealloc emits no memory access; all real aliases and effects still
        # extend liveness, even if the original SSA descriptor is no longer used.
        if op.opcode != 'ttg.local_dealloc':
            for value in op.operands:
                for base in aliases.get(value.uid, ()):
                    last_use[base] = max(last_use[base], pos)
    events = [0] * (len(order) + 1)
    for base, (start, size) in allocations.items():
        events[start] += size
        events[last_use[base] + 1] -= size
    live = 0
    at = {}
    for op, delta in zip(order, events):
        live += delta
        at[op.uid] = live
    result = SharedAnalysis(at, max((size for _, size in allocations.values()), default=0), facts,
                            {op.uid: pos for pos, op in enumerate(order)},
                            tuple((base, start, last_use[base]) for base, (start, _) in allocations.items()))
    program.shared_analysis = result
    return result


def live_shared(program):
    """Return explicit live bytes by operation and largest allocation."""
    facts = shared_analysis(program)
    return facts.bytes_by_op, facts.largest
