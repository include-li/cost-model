"""Wave-relative geometry from actual GFX9 address operands.

Only forms with a wave-uniform scalar base and an explicit byte offset are
accepted. In particular, neither buffer idxen nor a flat VGPR pointer implies
this address decomposition. An unknown base phase is never assumed aligned.
"""
import re

from .extract import registers
from .geometry import Access, Expr


def address_operands(inst):
    if inst.kind not in ('vmem_load', 'vmem_store'):
        return None
    operands = [p.strip() for p in inst.operands.split(';', 1)[0].split(',')]
    if inst.opcode.startswith('global_') and len(operands) == 3 and operands[2]:
        vector = operands[0 if inst.kind == 'vmem_store' else 1]
        scalar, *flags = operands[2].split()
        if re.fullmatch(r'v\d+', vector) and re.fullmatch(r's\[\d+:\d+\]', scalar) and len(registers(scalar)) == 2:
            return vector, registers(scalar), flags
    if inst.opcode.startswith('buffer_') and len(operands) == 4 and operands[3]:
        vector, descriptor = operands[1:3]
        soffset, *flags = operands[3].split()
        if not re.fullmatch(r's\[\d+:\d+\]', descriptor) or len(registers(descriptor)) != 4:
            return None
        if not re.fullmatch(r'v\d+|off', vector) or 'idxen' in flags or 'addr64' in flags:
            return None
        if vector != 'off' and 'offen' not in flags:
            return None
        if re.fullmatch(r's\d+|0', soffset):
            return vector, registers(descriptor) + registers(soffset), flags
    return None


def relative_geometry(inst, operands, integer_slice, state):
    vector, scalar, flags = operands
    enabled = integer_slice.enabled(state)
    active = [lane is not False for lane in enabled]
    values = integer_slice.get(state, vector if vector != 'off' else '0')
    if any(value is None for value, on in zip(values, active) if on):
        return None
    offset = 0
    for flag in flags:
        if flag.startswith('offset:'):
            match = re.fullmatch(r'offset:(-?(?:0x[0-9a-fA-F]+|\d+))', flag)
            if not match:
                return None
            offset = int(match[1], 0)
    is_global = inst.opcode.startswith('global_')
    offsets = []
    for lane, (value, on) in enumerate(zip(values, active)):
        if not on:
            offsets.append(None)
            continue
        # The positive 31-bit VGPR range does not depend on a target's
        # sign/zero-extension mode. Do not infer high-bit global offsets.
        if is_global and value >= (1 << 31):
            return None
        if not is_global and not (0 <= value + offset <= (1 << 32) - inst.width):
            return None
        # An SGPR base is common only within a wave. A unit coefficient
        # describes all 64 byte residues and prevents cross-wave reuse claims.
        offsets.append(Expr(value + offset, ((f'wave:{lane // 64}', 1),)))
    result = Access(inst.kind, inst.width, '', offsets, active, inst.block, '',
                    'native wave-relative address', unknown_control=any(x is None for x in enabled)).geometry()
    result.update(source='GFX9 scalar base plus proved native per-lane byte offset',
                  native_scalar_base_registers=scalar, native_relative_address=True)
    return result
