"""Share LDS address materialization for literal scalar read offsets."""
from collections import Counter
from dataclasses import replace

from ..models.ttgir.predicate_estimates import compile_literal
from ..models.ttgir.scalar_memory import plain_load
from .algebra import Flow, Loop, Work


def literal_lds_read_address(hw, op):
    if op.opcode != 'tle.local_pointers' or len(op.operands) != 2 or len(op.results) != 1:
        return None
    value, = op.results
    desc, index = op.operands
    if (value.typ.shape or value.typ.address_space != 3 or value.typ.pointee not in ('i32', 'f32')
            or index.typ.shape or desc.producer is None or desc.producer.opcode != 'ttg.local_alloc'
            or len(desc.typ.shape) != 1 or desc.typ.alloc_shape not in ((), desc.typ.shape)):
        return None
    layout = hw.p.layouts.raw(desc.typ.layout)
    fields = hw.p.layouts.fields(desc.typ.layout)
    if ('swizzled_shared' not in layout or fields.get('order') != [0]
            or fields.get('maxPhase') != 1 or desc.typ.bytes != 4):
        return None
    users = hw.demand.users.get(value.uid, ())
    if not users or any(operand != 0 or not plain_load(load) for load, operand in users):
        return None
    element = compile_literal(hw.symbolic, index)
    # LocalPointersOpToLLVM uses the inverse shared layout then a byte GEP.
    # This rank-one, unpadded layout maps element i directly to byte 4*i.
    # SelectDS1Addr1Offset can encode it in the DS instruction's u16 offset.
    if type(element) is int and 0 <= element < desc.typ.shape[0] and 4 * element < (1 << 16):
        return desc.uid, 4 * element
    return None


def share_lds_read_bases(hw, nodes, evidence, replay_work):
    """Bind a single VGPR base per allocation in each straight-line scope.

    A literal pointer contributes no per-use add when each consumer has an
    encodable DS offset. Keep one calibrated base materialization, the same
    pointer SSA inputs (and therefore all allocation effects), and the exact
    LDS events. No claim about merging reads or dropping a wait is made.
    """
    addresses = {}
    for op in hw.p.operations:
        address = literal_lds_read_address(hw, op)
        if address is not None:
            addresses[op.uid] = op, address
    if not addresses:
        return nodes

    def straight(body):
        sites = []
        for node in body:
            fact = addresses.get(node.source_operation)
            if (fact is not None and node.outputs == tuple(value.uid for value in fact[0].results)
                    and not (node.gate or node.barrier or node.waits or node.request or node.device_expansion
                             or node.reads or node.writes or node.memory or node.backing_charges)):
                sites.append((node, fact))
        used = Counter(base for _, (_, (base, _)) in sites)
        qualified = {id(node): fact for node, fact in sites if used[fact[1][0]] > 1}
        if not qualified:
            return body
        bases = {}
        out = []
        for node in body:
            site = qualified.get(id(node))
            if site is None:
                out.append(node)
                continue
            op, (base, offset) = site
            if base not in bases:
                plan = hw.primitive('v_mov_b32', 'valu', 1, notes='One shared base VGPR for DS u16 immediate offsets.')
                if plan.unknown:
                    out.append(node)
                    continue
                token = ('lds-immediate-base', base, op.uid)
                out.append(replay_work(hw, op, plan, (base,), (token,)))
                bases[base] = token
            out.append(Work(0., inputs=(*node.inputs, bases[base]), outputs=node.outputs,
                            source=node.source, source_operation=op.uid))
            evidence.append({'line': node.source, 'allocation': base, 'offset_bytes': offset})
        return out

    def scope(body):
        pending, out = [], []
        for node in body:
            if isinstance(node, (Loop, Flow)) or node.gate or node.in_order:
                out.extend(straight(pending))
                pending.clear()
                if isinstance(node, Loop):
                    node = replace(node, body=scope(node.body))
                elif isinstance(node, Flow):
                    node = replace(node, blocks=tuple((name, scope(block), parents)
                                                      for name, block, parents in node.blocks))
                out.append(node)
            else:
                pending.append(node)
        out.extend(straight(pending))
        return out

    return scope(nodes)
