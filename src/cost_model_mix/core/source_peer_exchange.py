"""Recognize a two-lane XOR all-reduce used only as a peer exchange."""

from ..models.ttgir.ttgir_hardware import Plan
from ..models.ttgir.ttgir_issue_scope import assign_work


_MOVES = {'v_mov_b32_dpp': 0, 'ds_swizzle_b32': 4, 'ds_bpermute_b32': 4}


def _only_user(hw, value, op):
    uses=hw.demand.users.get(value.uid, ())
    return len(uses)==1 and uses[0][0] is op


def _xor_region(reduce):
    if len(reduce.regions)!=1:
        return False
    body=reduce.regions[0]
    if len(body.operations)!=2 or len(body.arguments)!=2:
        return False
    xor,ret=body.operations
    return (xor.opcode=='arith.xori' and len(xor.operands)==2 and len(xor.results)==1
            and set(a.uid for a in xor.operands)==set(a.uid for a in body.arguments)
            and ret.opcode=='tt.reduce.return' and tuple(v.uid for v in ret.operands)==(xor.results[0].uid,))


def _shape(tensor):
    return tensor.typ.element, tensor.typ.shape, tensor.typ.layout


def _pair(hw, x, edge, outer):
    broadcast=edge.producer
    if (broadcast is None or broadcast.opcode!='tt.broadcast' or len(broadcast.operands)!=1
            or _shape(edge)!=_shape(x) or not _only_user(hw,edge,outer)):
        return None
    expanded=broadcast.operands[0]
    reshape=expanded.producer
    if (reshape is None or reshape.opcode!='tt.expand_dims' or len(reshape.operands)!=1
            or not _only_user(hw,expanded,broadcast)):
        return None
    result=reshape.operands[0]
    reduce=result.producer
    if (reduce is None or reduce.opcode!='tt.reduce' or len(reduce.operands)!=1 or len(reduce.results)!=1
            or reduce.operands[0].uid!=x.uid or not _only_user(hw,result,reshape) or not _xor_region(reduce)):
        return None
    axis=reduce.attrs.get('axis',-1)
    dims=x.typ.shape
    if (not 0<=axis<len(dims) or dims[axis]!=2 or reshape.attrs.get('axis')!=axis
            or expanded.typ.shape!=dims[:axis]+(1,)+dims[axis+1:]
            or result.typ.shape!=dims[:axis]+dims[axis+1:] or result.typ.element!='i32'):
        return None
    layout=hw.layout(x.typ)
    unit=tuple(int(i==axis) for i in range(len(dims)))
    contributors=[(dim,b) for dim,bases in enumerate(layout.bases) for b in bases if b[axis]]
    # Each pair consists of two coordinates in one wave, toggling one
    # ordinary lane bit and nothing else. Do not fold a scratch operation,
    # a second logical slice, or offset-by-affine reduction.
    if contributors!=[(1,unit)]:
        return None
    return reduce


def prove_peer_exchanges(hw):
    if getattr(hw.p,'target',None)!='hip:gfx936' or getattr(hw.p,'wave_size',None)!=64:
        return {}
    replacements={}
    for op in hw.p.operations:
        if op.opcode!='arith.xori' or len(op.operands)!=2 or len(op.results)!=1:
            continue
        a,b=op.operands
        if not a.typ.shape or a.typ.element!='i32' or _shape(a)!=_shape(b) or _shape(a)!=_shape(op.results[0]):
            continue
        reduce=_pair(hw,a,b,op)
        if reduce is None:
            reduce=_pair(hw,b,a,op)
        if reduce is None:
            continue
        original=hw.plan(reduce)
        moves=[row for row in original.lookups if row['primitive'] in _MOVES and row['kind']=='shuffle']
        if (len(moves)!=1 or original.unknown or original.scratch_bytes or original.barriers
                or original.ordered_phases or original.conditional_demand):
            continue
        row=moves[0]; opcode=row['primitive'];count=row['inferred_instructions_per_wave']; waves=row['issued_waves']
        if waves!=hw.p.warps or not count:
            continue
        peer=hw.primitive(opcode,'shuffle',count,_MOVES[opcode],waves=waves,
            notes='Source-pinned subgroup shuffle; x XOR (x XOR peer) removes the two combines.')
        if peer.unknown:
            continue
        assign_work(peer,{w:1. for w in range(hw.p.warps)})
        # The only observer of the reduction is the inverse outer XOR
        # through these views. Charge the actual motion at the reduction
        # site, so its LGKM request (when required) is still in order.
        replacements[reduce.uid]=peer
        replacements[op.uid]=Plan(reason='Single-consumer xor-all-reduce path is a plain peer exchange.')
    return replacements
