"""Scope integer quotient reuse to one unbroken source arithmetic block."""
from .predicate_estimates import uniform_compile_literal
from .scalar_literals import integer_value
from .scalar_memory import plain_load


_INT_DIV = frozenset(('arith.divsi', 'arith.divui', 'arith.remsi', 'arith.remui'))


def quotient_groups(root):
    """Only identical typed operands, signedness and control region may share."""
    result = {}

    def scan(region):
        clusters = {}
        block = None
        for op in region.operations:
            if op.block != block or not op.opcode.startswith('arith.') or op.regions:
                clusters = {}
                block = op.block
            if op.opcode in _INT_DIV and len(op.operands) == 2 and len(op.results) == 1:
                key = (op.opcode[-2:], tuple(v.uid for v in op.operands), op.results[0].typ)
                group = clusters.setdefault(key, {'div':[], 'rem':[]})
                group['div' if op.opcode.startswith('arith.div') else 'rem'].append(op)
                result[op.uid] = group
            for child in op.regions:
                scan(child)
    scan(root)
    return result


def power_of_two_divisor(evaluator, op):
    if len(op.operands) != 2 or op.operands[1].typ.element not in ('i16', 'i32', 'i64'):
        return None
    uniform, literal = uniform_compile_literal(evaluator, op.operands[1])
    if not uniform or type(literal) is not int:
        return None
    divisor = integer_value(literal, op.operands[1].typ.bits, signed=op.opcode.endswith('si'))
    magnitude = abs(divisor)
    return divisor if magnitude and magnitude & (magnitude - 1) == 0 else None


def constant_power_of_two(hw, op, divisor, count, waves, scalar):
    """Native integer truncation toward zero, with a bias only when needed."""
    from .runtime_facts import interval
    from .ttgir_hardware import Plan
    from .ttgir_lowering import ScalarCircuit

    remainder = op.opcode.startswith('arith.rem')
    bits = op.results[0].typ.bits
    shift = abs(divisor).bit_length() - 1
    if shift == 0 and (remainder or divisor == 1):
        return Plan(reason='Integer remainder by ±1 is zero; division by one forwards the input.')
    wide = bits == 64
    circuit = ScalarCircuit(hw, count, waves, uses_fixed_wave_state=wide)

    def add(salu, valu, *parents):
        return circuit.add(salu if scalar else valu, *parents, kind='salu' if scalar else 'valu')

    def integer_arithmetic(stem, *parents):
        if not wide:
            return add(f's_{stem}_u32', f'v_{stem}_u32', *parents)
        first = add(f's_{stem}_u32', f'v_{stem}_co_u32', *parents)
        carry = 'addc' if stem == 'add' else 'subb'
        return add(f's_{carry}_u32', f'v_{carry}_co_u32', first, *parents)

    if shift == 0:
        last = integer_arithmetic('sub')  # 0 - x
    else:
        numerator = op.operands[0]
        facts = hw.symbolic.compile_facts
        if op.opcode.endswith('ui'):
            nonnegative = True
        elif facts.fact_axes(numerator):
            limits = interval(hw.symbolic, numerator)
            nonnegative = limits is not None and limits[0] >= 0
        else:
            lower = facts.get(numerator).lower
            nonnegative = lower is not None and lower >= 0
        if nonnegative:
            if remainder:
                # A contiguous low-bit mask needs at most one modified
                # dword on VALU; the other word is constant or unchanged.
                last = add('s_and_b64' if wide else 's_and_b32', 'v_and_b32')
            else:
                last = add('s_lshr_b64' if wide else 's_lshr_b32',
                           'v_lshrrev_b64' if wide else 'v_lshrrev_b32')
        else:
            # A small bias fits in the low word even for i64. In the
            # shift=1 case the high word's sign bit is already the bias.
            high_bias = wide and shift > 32
            sign = None if shift == 1 else add('s_ashr_i64' if high_bias else 's_ashr_i32',
                                              'v_ashrrev_i64' if high_bias else 'v_ashrrev_i32')
            bias = add('s_lshr_b64' if high_bias else 's_lshr_b32',
                       'v_lshrrev_b64' if high_bias else 'v_lshrrev_b32', sign)
            adjusted = integer_arithmetic('add', bias)
            if remainder:
                aligned = adjusted if wide and shift == 32 else add(
                    's_and_b64' if wide else 's_and_b32', 'v_and_b32', adjusted)
                last = integer_arithmetic('sub', aligned)
            else:
                last = add('s_ashr_i64' if wide else 's_ashr_i32',
                           'v_ashrrev_i64' if wide else 'v_ashrrev_i32', adjusted)
        if divisor < 0 and not remainder:
            last = integer_arithmetic('sub', last)
    return circuit.result(last, f'{op.opcode} by {divisor}: gfx936 constant integer lowering',
                          source='DTK 26.04 gfx936 lowering of power-of-two div/rem')



def scalar_operands(hw, op):
    """A plain scalar load from a uniform address supplies one wave value."""
    if any(v.typ.shape or v.typ.pointer for v in (*op.operands, *op.results)):
        return False
    for value in op.operands:
        if hw.scalar_uniform(value):
            continue
        producer = value.producer
        if (producer is None or not plain_load(producer)
                or producer.operands[0].typ.address_space != 1
                or not hw.scalar_uniform(producer.operands[0])):
            return False
    return True


def scalar_variable_division(hw, op, waves):
    """Price the reciprocal/correction route of a wave-uniform quotient.

    The integer arithmetic stays scalar while reciprocal and conversion
    use vector/SFU instructions. For two-word inputs include sign/limb
    handling and the width guard before the low-word reciprocal route.
    This is a nominal source-supported route, without a claim about the
    device compiler's wide fallback or a proof that runtime inputs fit.
    """
    from .ttgir_lowering import ScalarCircuit

    c = ScalarCircuit(hw, 1, waves, uses_fixed_wave_state=True)

    def scalar(opcode, *parents):
        return c.add(opcode, *parents, kind='salu')

    wide = op.results[0].typ.bits > 32
    signed = op.opcode.endswith('si')
    want_quotient = op.opcode.startswith('arith.div')

    def magnitude(value):
        uniform = None
        if not hw.scalar_uniform(value):
            # The already-proved plain load can still return through a
            # vector register. Price getting the value into scalar words
            # before the scalar arithmetic, including the high word.
            uniform = c.add('v_readfirstlane_b32')
            if wide:
                uniform = c.add('v_readfirstlane_b32', uniform)
        if not signed:
            return uniform, None
        sign = scalar('s_ashr_i64' if wide else 's_ashr_i32', uniform)
        added = scalar('s_add_u32', uniform, sign)
        if wide:
            added = scalar('s_addc_u32', added)
        absolute = scalar('s_xor_b64' if wide else 's_xor_b32', added, sign)
        return absolute, sign

    x, sx = magnitude(op.operands[0])
    y, sy = magnitude(op.operands[1])
    guard = None
    if wide:
        high = scalar('s_or_b32', x, y)
        check = scalar('s_cmp_eq_u32', high)
        guard = scalar('s_cbranch_scc0', check)
    as_float = c.add('v_cvt_f32_u32', y, guard, kind='conversion')
    reciprocal = c.add('v_rcp_iflag_f32', as_float, kind='sfu')
    scaled = c.add('v_mul_f32', reciprocal)
    estimate_vgpr = c.add('v_cvt_u32_f32', scaled, kind='conversion')
    estimate = c.add('v_readfirstlane_b32', estimate_vgpr)
    neg_y = scalar('s_sub_u32', y)
    product = scalar('s_mul_i32', neg_y, estimate)
    error = scalar('s_mul_hi_u32', estimate, product)
    estimate = scalar('s_add_u32', estimate, error)
    q = scalar('s_mul_hi_u32', x, estimate)
    product = scalar('s_mul_i32', q, y)
    r = scalar('s_sub_u32', x, product)
    for first in (True, False):
        comparison = scalar('s_cmp_ge_u32', r, y)
        if want_quotient:
            q = scalar('s_cselect_b32', comparison, q, scalar('s_add_u32', q))
        if first or not want_quotient:
            r = scalar('s_cselect_b32', comparison, r, scalar('s_sub_u32', r, y))
    answer = q if want_quotient else r
    if signed:
        sign = scalar('s_xor_b32', sx, sy) if want_quotient else sx
        answer = scalar('s_sub_u32', scalar('s_xor_b32', answer, sign), sign)
    if wide and signed:
        answer = scalar('s_ashr_i32', answer)
    return c.result(answer, 'wave-uniform integer division and correction',
                    source='llvm/lib/Target/AMDGPU/AMDGPUCodeGenPrepare.cpp:expandDivRem32',
                    commit='f6ded0be897e2878612dd903f7e8bb85448269e5')


def order_integer_quotients(hw, operations):
    """Move a shared quotient before the first remainder needing it.

    The first signed/unsigned remainder consumes just the original two
    operands. Its matching quotient therefore has all operands available
    at this position. The static group proof excludes crossing another
    region, block, memory effect or control operation.
    """
    groups = getattr(hw, 'integer_division_quotients', {})
    if not groups or not any(o.opcode in _INT_DIV for o in operations):
        return operations
    available = {o.uid for o in operations}
    seen, ordered = set(), []
    for op in operations:
        if op.uid in seen:
            continue
        group = groups.get(op.uid)
        if group and op.opcode.startswith('arith.rem') and group['div'] and not power_of_two_divisor(hw.symbolic, op):
            q = group['div'][0]
            if q.uid in available and q.uid not in seen:
                ordered.append(q)
                seen.add(q.uid)
        ordered.append(op)
        seen.add(op.uid)
    return ordered
