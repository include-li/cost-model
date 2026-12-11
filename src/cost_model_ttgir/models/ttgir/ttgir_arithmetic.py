"""Typed gfx936 pointwise instruction routes shared by elements and combiners."""

import math

from .ttgir_lowering import bf16_arithmetic, wide_integer


FLOAT_KEYS = {
    'arith.addf': 'add', 'arith.subf': 'sub', 'arith.mulf': 'mul',
    'arith.maxnumf': 'max', 'arith.minnumf': 'min',
}


def typed_pointwise(hw, op, count, waves=None, *, scalar_integer=False, depth=1):
    from .ttgir_hardware import Plan

    if len(op.results) != 1:
        return None
    typ = op.results[0].typ
    code = op.opcode
    waves = hw.p.warps if waves is None else waves
    out = Plan()

    def primitive(key, kind, amount, *, waves, notes=''):
        if depth > 1:
            notes = (notes + ' Ordered serial recurrence within each output.').strip()
        return hw.primitive(key, kind, amount, waves=waves, serial_depth=depth, notes=notes)

    floating = FLOAT_KEYS.get(code)
    if op.attrs.get('fastmath') and {'nnan', 'fast'}.intersection(op.attrs['fastmath']):
        floating = {'arith.maximumf': 'max', 'arith.minimumf': 'min'}.get(code, floating)
    if floating is not None and len(op.operands) == 2 and all(v.typ.element == typ.element for v in op.operands):
        if typ.element == 'bf16' and hw.p.target == 'hip:gfx936':
            part = bf16_arithmetic(hw, floating, count, waves, op.operands[0].uid == op.operands[1].uid)
            part.latency = max(part.latency, depth * part.geometry[0]['one_component_dependency_tail'])
            return part
        if typ.element in ('f16', 'f32', 'f64'):
            # The f64 subtraction uses a negated source modifier on the native add.
            key = 'v_add_f64' if typ.element == 'f64' and floating == 'sub' else f'v_{floating}_{typ.element}'
            notes = ('Native min/max for quiet operands; separate NaN canonicalization may precede it.'
                     if floating in ('min', 'max') else '')
            out = primitive(key, 'valu', count, waves=waves, notes=notes)
            if depth == 1:
                retain_packing_scenario(hw, op, out, typ, floating, count, waves)
            return out

    if code == 'arith.cmpi' and len(op.operands) == 2 and op.operands[0].typ.bits in (16, 32, 64):
        predicate = op.attrs.get('predicate', '')
        bits = op.operands[0].typ.bits
        relation = {'eq':'eq', 'ne':'lg' if scalar_integer else 'ne', 'slt':'lt', 'sle':'le',
                    'sgt':'gt', 'sge':'ge', 'ult':'lt', 'ule':'le', 'ugt':'gt', 'uge':'ge'}.get(predicate)
        if relation is not None:
            scalar_compare = scalar_integer and (bits <= 32 or relation in ('eq', 'lg'))
            form = 's' if scalar_compare else 'v'
            if form == 'v' and relation == 'lg':
                relation = 'ne'
            signedness = 'i' if predicate.startswith('s') else 'u'
            width = max(bits, 32) if scalar_compare else bits
            return primitive(f'{form}_cmp_{relation}_{signedness}{width}',
                                  'salu' if scalar_compare else 'valu', count, waves=waves)
    if code == 'arith.cmpf' and len(op.operands) == 2 and op.operands[0].typ.element in ('bf16', 'f16', 'f32'):
        relation = {'oeq': 'eq', 'ogt': 'gt', 'oge': 'ge', 'olt': 'lt', 'ole': 'le', 'one': 'lg',
                    'ord': 'o', 'ueq': 'nlg', 'ugt': 'nle', 'uge': 'nlt', 'ult': 'nge',
                    'ule': 'ngt', 'une': 'neq', 'uno': 'u'}.get(op.attrs.get('predicate'))
        if relation is not None:
            element = op.operands[0].typ.element
            if element == 'bf16':
                operands = len({value.uid for value in op.operands})
                out.add(primitive('v_lshlrev_b32', 'valu', count * operands, waves=waves,
                                       notes='Pre-CDNA4 BF16 comparison widens each distinct source.'))
                element = 'f32'
            return out.add(primitive(f'v_cmp_{relation}_{element}', 'valu', count, waves=waves))
    if code == 'arith.select' and typ.bits in (16, 32, 64) and not typ.pointer:
        if scalar_integer:
            return primitive(f's_cselect_b{max(typ.bits, 32)}', 'salu', count, waves=waves)
        return primitive('v_cndmask_b32', 'valu', count * math.ceil(typ.bits / 32), waves=waves)
    if code in ('arith.andi','arith.ori','arith.xori') and typ.element=='i1':
        key={'arith.andi':'s_and_b','arith.ori':'s_or_b','arith.xori':'s_xor_b'}[code]+str(hw.p.wave_size)
        return primitive(key,'salu',count,waves=waves,
                              notes='Predicate i1 lane-mask boolean arithmetic in scalar wave-mask registers; not a vector integer add. Source: LLVM SILowerI1Copies at pinned llvm-hash.')

    integer = {
        'arith.addi': ('add_u32', 'add_u32'), 'arith.subi': ('sub_u32', 'sub_u32'),
        'arith.muli': ('mul_i32', 'mul_lo_u32'), 'arith.andi': ('and_b32', 'and_b32'),
        'arith.ori': ('or_b32', 'or_b32'), 'arith.xori': ('xor_b32', 'xor_b32'),
        'arith.shli': ('lshl_b32', 'lshlrev_b32'), 'arith.shrui': ('lshr_b32', 'lshrrev_b32'),
        'arith.shrsi': ('ashr_i32', 'ashrrev_i32'), 'arith.maxsi': ('max_i32', 'max_i32'),
        'arith.minsi': ('min_i32', 'min_i32'), 'arith.maxui': ('max_u32', 'max_u32'),
        'arith.minui': ('min_u32', 'min_u32'),
    }.get(code)
    if integer and typ.element in ('i16', 'i32'):
        return primitive('s_' + integer[0] if scalar_integer else 'v_' + integer[1],
                              'salu' if scalar_integer else 'valu', count, waves=waves)
    if typ.element == 'i64' and integer:
        plan = wide_integer(hw, op, count, waves, scalar_integer, depth=depth)
        if plan is not None:
            return plan


def retain_packing_scenario(hw, op, point, typ, operation, count, waves):
    from .ttgir_codegen import contiguous_narrow_pair

    if operation not in ('add', 'mul', 'sub') or not typ.shape or count < 2 or point.unknown:
        return
    if typ.element == 'f32':
        paired = contiguous_narrow_pair(hw, op)
    elif typ.element == 'f16' and operation in ('add', 'mul'):
        paired = (count % 2 == 0 and hw.layout(typ).contiguous_registers() >= 2
                  and all(arg.typ == typ for arg in op.operands))
    else:
        return
    if not paired:
        return
    pairs = math.ceil(count / 2)
    alternate = hw.primitive(f"v_pk_{'mul' if operation == 'mul' else 'add'}_{typ.element}",
                             'valu', pairs, waves=waves)
    saved = point.demand.get('VALU', 0.) - alternate.demand.get('VALU', 0.)
    if not alternate.unknown and saved > 0:
        point.eliminable_demand['VALU'] = saved
        point.geometry.append({'backend_choice': {'kind': 'contiguous_narrow_pair_packing',
                               'eligible_steps': pairs, 'unfused_resource_work_retained': True,
                               'actual_backend_packing_observed': False,
                               'eliminable_resource_work': {'VALU': saved}}})
