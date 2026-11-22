"""Small source-only proofs about scalar load lowering."""
from .memory_access import default_cache

# These operations commute with projection onto the low 32 bits. Shifts,
# comparisons, divisions, wide address users and region transfers do not.
_LOW_WORD_CLOSED = frozenset(('arith.addi', 'arith.subi', 'arith.muli',
                              'arith.andi', 'arith.ori', 'arith.xori'))


def plain_load(op):
    return (op.opcode == 'tt.load' and len(op.operands) == len(op.results) == 1
            and '{' not in op.text and default_cache(op)
            and not op.results[0].typ.shape)


def load_form(hw, op, typ):
    """Source-use facts that can change primitive selection on a cache hit."""
    if not getattr(hw.cal, 'packet_geometry', False) or not plain_load(op):
        return None
    if typ.bytes == 4 and op.operands[0].typ.address_space == 1:
        if not hasattr(hw, 'entry_smem_sites'):
            hw.entry_smem_sites = entry_scalar_loads(hw.p, hw.scalar_uniform)
        if op.uid in hw.entry_smem_sites:
            return 'entry_smem'
    if typ.bytes == 8 and low_word_load(op, hw.demand.users):
        return 'low_word'
    return None


def low_word_load(op, users):
    """All use chains consume only the low word of a plain i64 load.

    This is a lowering estimate (legal little-endian DCE/narrowing), not an
    assertion about an emitted opcode. Keep the source pointer's byte stride.
    """
    if not plain_load(op):
        return False
    result, = op.results
    if result.typ.element != 'i64':
        return False
    visiting = [result.uid]
    seen = set()
    found_truncation = False
    while visiting:
        uid = visiting.pop()
        if uid in seen:
            continue
        seen.add(uid)
        for use, _ in users.get(uid, ()):
            if len(use.results) != 1 or use.results[0].typ.shape:
                return False
            typ = use.results[0].typ
            if use.opcode == 'arith.trunci' and typ.element.startswith('i') and typ.bytes <= 4:
                found_truncation = True
            elif use.opcode in _LOW_WORD_CLOSED and typ.element == 'i64':
                visiting.append(use.results[0].uid)
            else:
                return False
    return found_truncation


_READ_ONLY_PREFIX_OPS = frozenset(('tt.get_program_id', 'tt.get_num_programs', 'tt.make_range', 'tt.splat',
    'tt.addptr', 'tt.broadcast', 'tt.expand_dims', 'tt.trans', 'tt.reshape', 'tt.bitcast',
    'tt.load', 'hcug.buffer_load', 'ttg.convert_layout'))


def entry_scalar_loads(program, uniform):
    """Sufficient source conditions for gfx936's uniform dword load pattern.

    Follow LLVM's pinned AMDGPUAnnotateUniformValues / isUniformLoad
    requirements: a simple, aligned scalar load, uniform global pointer and
    no preceding clobber. Stop at any unknown effect or control. Do not
    extrapolate register merging, aliased buffers, or cache residency.
    """
    if len(program.root.blocks) > 1:
        return frozenset()
    def uniform_pointer(value):
        while value.typ.pointer and not value.typ.shape:
            if value.argument:
                return True
            producer = value.producer
            if (producer is None or producer.opcode != 'tt.addptr' or len(producer.operands) != 2
                    or not uniform(producer.operands[1])):
                return False
            value = producer.operands[0]
        return False

    selected = set()
    for op in program.root.operations:
        if op.regions or (op.opcode not in _READ_ONLY_PREFIX_OPS and not op.opcode.startswith(('arith.', 'math.'))):
            break
        if plain_load(op) and op.results[0].typ.element in ('f32', 'i32') and uniform_pointer(op.operands[0]):
            selected.add(op.uid)
    return frozenset(selected)
