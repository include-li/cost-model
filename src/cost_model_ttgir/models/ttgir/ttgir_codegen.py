"""Compile-visible register grouping for ordinary arithmetic lowering."""
from .linear_layout import projected_owner_pairs
from .ttgir_ir import parse_type


def wide_global_gep(hw, operation):
    """Infer the address chain for a lane-varying signed i32 GEP.

    LLVM sign-extends the element index before scaling it. A global request
    with an SGPR base accepts a zero-extended byte offset, so it cannot
    encode the general signed i32 case. Use static proofs only: a captured
    positive stride or an active mask does not narrow the GEP in the IR.
    """
    pointer = operation.results[0].typ
    if hw.p.target != 'hip:gfx936' or pointer.address_space != 1 or not pointer.shape:
        return ()
    base, offset = operation.operands
    if offset.typ.element != 'i32' or offset.typ.shape != pointer.shape:
        return ()
    if not hw.symbolic.compile_facts.no_coordinate_bounds(offset):
        return ()
    from .runtime_estimates import coordinate_axes
    axes = coordinate_axes(offset, hw.p)
    if not any(any(basis[axis] for axis in axes) for basis in hw.layout(pointer).bases[1]):
        return ()
    if coordinate_axes(base, hw.p):
        # A divergent base may already represent a wide address or admit a
        # different reassociation. Keep the existing generic address cost.
        return ()
    size = parse_type(pointer.pointee).bytes
    if size not in (1, 2, 4, 8, 16):
        return ()
    scale = ('v_lshlrev_b64',) if size > 1 else ()
    return ('v_ashrrev_i32', *scale, 'v_add_co_u32', 'v_addc_co_u32')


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
