"""Pre-allocation LDS lifetime facts, not a prediction of backend offsets.

HCU runs alias/liveness analysis and allocates *interfering* intervals, then
can rewrite large layout-conversion scratch before final allocation. A local
allocation without local_dealloc is not live until the end of the kernel.
"""
from collections import defaultdict, deque

from ...core.control import incoming_values


def live_shared(program):
    """Return explicit live bytes at each operation and the largest allocation.

    Postorder includes uses in nested regions before their parent. Descriptor
    views, local pointer arithmetic and control-flow forwarding propagate
    allocation identity, not the payload last stored into the descriptor.
    The interval envelope does not predict fragmentation or allocator reuse
    offsets. A branch join can conservatively keep multiple aliases live.
    """
    order = []
    edges = defaultdict(set)
    allocations = {}

    def forward(dst, src):
        if dst.typ.storage == 'shared' or dst.typ.pointer:
            edges[src.uid].add(dst.uid)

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
                        allocations[v.uid] = (len(order), v.typ.size * v.typ.bytes)
            elif code.startswith('ttg.memdesc_') or code in (
                'tle.local_pointers', 'tt.addptr', 'tt.bitcast', 'tt.splat',
                'tt.broadcast', 'tt.reshape', 'tt.trans', 'tt.expand_dims',
                'ttg.convert_layout', 'arith.select', 'arith.bitcast',
            ):
                for dst in op.results:
                    for src in op.operands:
                        forward(dst, src)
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
    if not allocations:
        return {}, 0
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
    return at, max(size for _, size in allocations.values())
