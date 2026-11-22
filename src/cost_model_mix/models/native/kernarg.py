"""Recognize a single-wave entry SMEM read from the emitted ABI descriptor."""
import re


def first_kernarg_read(assembly, entry, waves):
    if waves != 1:
        return None
    # AMDHSA User SGPR order. Reject missing/ambiguous descriptor fields;
    # registers redefined in the entry block no longer carry this ABI input.
    def field(key):
        values = re.findall(r'^\s*\.amdhsa_' + key + r'\s+(\d+)\s*$', assembly, re.M)
        return int(values[0]) if len(values) == 1 else None
    widths = (('private_segment_buffer', 4), ('dispatch_ptr', 2), ('queue_ptr', 2), ('kernarg_segment_ptr', 2))
    fields = [field('user_sgpr_' + name) for name, _ in widths]
    size = field('kernarg_size')
    if fields[-1] != 1 or any(v not in (0, 1) for v in fields) or not size:
        return None
    start = sum(v * width for v, (_, width) in zip(fields[:-1], widths))
    pair = f's[{start}:{start+1}]'
    live = {f's{start}', f's{start+1}'}
    for inst in entry:
        if inst.kind == 'smem_load':
            m = re.fullmatch(r'[^,]+,\s*' + re.escape(pair) + r',\s*(0[xX][\da-fA-F]+|\d+)\s*', inst.operands.split(';')[0])
            if m:
                offset = int(m[1], 16 if m[1].lower().startswith('0x') else 10)
                if offset % inst.width == 0 and offset + inst.width <= size:
                    return inst.index
            # An earlier address can alias the ABI area without being proved.
            return None
        if live.intersection(inst.defs):
            break
    return None
