"""SSA value-path obligations for typed memory predicates.

A load issue needs its address and predicate; `other` is a masked-off result
path, not a prerequisite for issuing the memory request. Only the compile-
symbolic evaluator can eliminate an arm. Runtime tensor values are never used.
The fixed HCU source's omitted-other default is zero; this module models the
SSA join, not an additional unmeasured machine-instruction cost.
"""
from .ttgir_ir import known
from .predicate_estimates import compile_literal

LOADS = frozenset(('tt.load', 'hcug.buffer_load'))


def coordinate_operands(hw, op, coordinate, phase='issue'):
    if op.opcode == 'arith.select' and op.operands:
        selected = compile_literal(hw.symbolic,op.operands[0],coordinate)
        if selected is not None:
            return [] if phase == 'fallback' else [op.operands[1 if selected else 2]]
    if op.opcode in LOADS:
        index = 1 if op.opcode == 'tt.load' else 2
        mask = op.operands[index] if len(op.operands) > index else None
        selected = compile_literal(hw.symbolic,mask,coordinate) if mask is not None else 1
        if phase == 'fallback':
            return [] if selected == 1 else op.operands[index+1:index+2]
        if selected == 0:
            return [mask]
        return op.operands[:index]+([mask] if mask is not None else [])
    return [] if phase == 'fallback' else op.operands


def load_contract(hw, op):
    """Whole-operation support union for coarse/effect/SCF schedulers."""
    if op.opcode not in LOADS:
        return op.operands, [], True
    cache = getattr(hw, 'compile_load_value_paths', None)
    if cache is None:
        cache = {}; hw.compile_load_value_paths = cache
    if op.uid in cache:
        return cache[op.uid]
    index = 1 if op.opcode == 'tt.load' else 2
    mask = op.operands[index] if len(op.operands) > index else None
    support = {1}
    if mask is not None:
        support = set(); typ = op.results[0].typ
        if not typ.shape:
            support.add(compile_literal(hw.symbolic,mask))
        else:
            layout = hw.layout(typ)
            for reg in range(layout.extent('register')):
                for wave in range(hw.p.warps):
                    for lane in range(hw.p.wave_size):
                        coord = layout.apply(reg, lane, wave)
                        if all(c < n for c, n in zip(coord, typ.shape)):
                            support.add(compile_literal(hw.symbolic,mask,coord))
                        if None in support or 0 in support and 1 in support:
                            break
                    if None in support or 0 in support and 1 in support:
                        break
                if None in support or 0 in support and 1 in support:
                    break
    can_read = 1 in support or None in support
    can_fallback = 0 in support or None in support
    issue = (op.operands[:index] if can_read else [])+([mask] if mask is not None else [])
    fallback = op.operands[index+1:index+2] if can_fallback else []
    cache[op.uid] = (issue, fallback, can_read)
    return cache[op.uid]
