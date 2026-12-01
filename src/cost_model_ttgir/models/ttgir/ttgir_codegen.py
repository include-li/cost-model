"""Compile-visible register grouping for ordinary arithmetic lowering."""
from .linear_layout import projected_owner_pairs


def predicate_components(hw,value):
    """One predicate per proved-equal contiguous register group.

    Use the same all-runtime integer/mask proof as memory vectorization. Equal
    observed booleans or payload priors are never a code generation proof.
    """
    layout=hw.layout(value.typ)
    vector=layout.contiguous_registers()
    if vector<=1:return None
    op=value.producer
    if not op or op.opcode!='arith.cmpi' or len(op.operands)!=2:return None
    from .expression_reuse import coordinate_constancy
    if not all(coordinate_constancy(hw,arg)[0] for arg in op.operands):return None
    key=(value.uid,'compile-predicate-register-groups')
    if key in hw.component_group_cache:return hw.component_group_cache[key]
    from .runtime_estimates import coordinate_axes
    axes=tuple(sorted(coordinate_axes(value,hw.p)))
    owners=tuple(projected_owner_pairs(layout,axes,hw.p.warps))
    registers=layout.extent('register')
    free=sum(1<<bit for bit in layout.free_bits('register'))
    while vector>1:
        valid=True
        for reg in range(0,registers,vector):
            if reg&free:continue
            for warp,lane in owners:
                coords=tuple(layout.apply(reg+j,lane,warp) for j in range(vector))
                if not hw.mask_constancy.same(value,coords):valid=False;break
            if not valid:break
        if valid:break
        vector//=2
    answer=layout.unique_extent('register')//vector
    hw.component_group_cache[key]=answer
    return answer


def contiguous_narrow_pair(hw,operation):
    """Narrow-to-F32 pairs must occupy adjacent per-lane register positions."""
    if not operation.results or operation.results[0].typ.element!='f32':return False
    if hw.layout(operation.results[0].typ).contiguous_registers()<2:return False
    for operand in operation.operands:
        producer=operand.producer
        if not producer or producer.opcode!='arith.extf' or not producer.operands:continue
        source=producer.operands[0]
        if source.typ.bits==16 and source.typ.shape and hw.layout(source.typ).contiguous_registers()>=2:
            return True
    return False
