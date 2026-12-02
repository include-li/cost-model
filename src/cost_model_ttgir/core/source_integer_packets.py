"""Source-proved GFX9 integer packets after low-word demand propagation."""
from dataclasses import dataclass

from ..models.ttgir.predicate_estimates import compile_literal
from ..models.ttgir.ttgir_hardware import Plan
from ..models.ttgir.ttgir_issue_scope import assign_work
from .source_wave_frontier import _same_wave_view


# These operations commute with projection modulo 2**32. In particular
# signed/unsigned comparisons, right shifts, division and effects do not.
_LOW_WORD = frozenset(('arith.addi', 'arith.subi', 'arith.muli', 'arith.andi', 'arith.ori', 'arith.xori',
                       'arith.select', 'tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.trans',
                       'tt.reshape', 'tt.join', 'tt.split'))
_FUSE_VIEWS = frozenset(('tt.broadcast', 'tt.expand_dims', 'tt.trans'))
_VIEWS = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.trans', 'tt.reshape',
                    'ttg.convert_layout', 'arith.extui', 'arith.extsi', 'arith.trunci'))
_DIVERGENT_ARITH = frozenset(('arith.addi', 'arith.subi', 'arith.muli', 'arith.andi', 'arith.ori',
                              'arith.xori', 'arith.shli'))
_PATTERNS = {
    ('arith.addi', 'arith.addi'): 'v_add3_u32',
    ('arith.addi', 'arith.muli'): 'v_mad_u64_u32',
    ('arith.ori', 'arith.andi'): 'v_and_or_b32',
    ('arith.ori', 'arith.ori'): 'v_or3_b32',
    ('arith.addi', 'arith.xori'): 'v_xad_u32',
}


@dataclass(frozen=True, slots=True)
class IntegerPackets:
    selected: dict
    absorbed: frozenset
    low_words: frozenset

    def plan(self, op, original):
        # i64 lowers to a pair of registers. Selecting sub0 needs no
        # VALU/SALU add, and a dead high extension word is not issued.
        # Keep the value's producer edge even though this cast is free.
        if op.opcode in ('arith.trunci', 'arith.extsi', 'arith.extui') and len(op.operands) == len(op.results) == 1:
            source, result = op.operands[0], op.results[0]
            a, b = source.typ, result.typ
            if (a.shape, a.layout) == (b.shape, b.layout) and (
                    op.opcode == 'arith.trunci' and (a.element, b.element) == ('i64', 'i32')
                    or op.opcode != 'arith.trunci' and (a.element, b.element) == ('i32', 'i64')
                    and result.uid in self.low_words):
                return Plan(integer_alias=source.uid, reason='GFX9 integer subregister: only the low 32 bits are used.')
        if op.uid in self.absorbed:
            # Keep the original operand SSA edge through the zero-work
            # intermediate. It is not a literal or a dropped dependency.
            return Plan(reason='Single-use low-word value is absorbed by its consumer VOP3.')
        return self.selected.get(op.uid, original)


def low_word_users(program, users):
    """All uses must read the low word, through the typed source SSA only."""
    narrowed = set()
    def low_use(use):
        if use.opcode == 'arith.trunci':
            return len(use.results) == 1 and use.results[0].typ.element == 'i32'
        return bool(use.opcode in _LOW_WORD and use.results and all(
            value.uid in narrowed or not users.get(value.uid) for value in use.results))

    for op in reversed(program.operations):
        for value in op.results:
            if value.typ.element != 'i64':
                continue
            observed = users.get(value.uid, ())
            if observed and all(low_use(use) for use, _ in observed):
                narrowed.add(value.uid)
    return narrowed


def _operand_origin(hw, value, memo):
    """Return 'inline', 'lane', or conservative 'constant_bus'."""
    if value.uid in memo:
        return memo[value.uid]
    op = value.producer
    answer = 'constant_bus'
    if op is not None:
        if op.opcode == 'arith.constant':
            literal = compile_literal(hw.symbolic, value)
            if type(literal) is int and -16 <= literal <= 64:
                answer = 'inline'
        elif value.typ.shape:
            layout = hw.layout(value.typ)
            if layout.rank(('lane',)):
                if op.opcode in ('tt.make_range', 'tt.load', 'hcug.buffer_load'):
                    answer = 'lane'
                elif (op.opcode in _VIEWS or op.opcode in _DIVERGENT_ARITH) and any(
                        _operand_origin(hw, v, memo) == 'lane' for v in op.operands):
                    answer = 'lane'
        if (op.opcode in _VIEWS and not op.opcode.startswith('arith.')
                and len(op.operands) == 1 and answer != 'lane'):
            if _operand_origin(hw, op.operands[0], memo) == 'inline':
                answer = 'inline'
    memo[value.uid] = answer
    return answer


def _simple_vector(old):
    if (old.unknown or old.ordered_phases or old.conditional_demand or old.component_circuit or len(old.lookups) != 1
            or set(old.demand) != {'VALU'} or old.demand['VALU'] <= 0.):
        return None
    owners = {w: amount for (port, w), amount in old.wave_demand.items() if port == 'VALU' and amount > 0.}
    row = old.lookups[0]
    if not owners or len(owners) != row['issued_waves'] or len(set(owners.values())) != 1:
        return None  # no uneven-demand approximation for a fused packet
    return row['inferred_instructions_per_wave'], row['issued_waves'], owners



def _priced_inner(hw, outer, operand_index, users):
    """Strip no-instruction views without crossing a control/ownership edge."""
    value = outer.operands[operand_index]
    consumer, index, used_view = outer, operand_index, False
    while True:
        op = value.producer
        if (op is None or users.get(value.uid) != [(consumer, index)] or op.block != outer.block
                or hw.demand.operation_regions.get(op.uid) is not hw.demand.operation_regions.get(outer.uid)):
            return None
        if op.opcode not in _FUSE_VIEWS:
            return op, used_view
        if len(op.operands) != 1 or not _same_wave_view(hw, op):
            return None
        consumer, index, value, used_view = op, 0, op.operands[0], True


def prove_integer_packets(hw):
    """Match the pinned LLVM ThreeOp_i32 patterns, with at most one bus source.

    All source values must be observable only modulo 2**32, or natively
    i32. One inner SSA use and identical wave/register partition guarantee
    that removing the inner price does not drop work on other consumers.
    GFX9 VOP3 can take one non-inline scalar/literal source; unknown operand
    classes conservatively use that constant-bus budget. No runtime scalar
    bindings or emitted instruction sequences participate in this proof.
    """
    users = hw.demand.users
    low = low_word_users(hw.p, users)
    candidates = {op.uid for op in hw.p.operations if len(op.results) == 1 and op.results[0].typ.shape
                  and (op.results[0].typ.element == 'i32' or op.results[0].uid in low)}
    folded, selected, memo = set(), {}, {}
    for op in reversed(hw.p.operations):
        if op.uid not in candidates or op.uid in folded or len(op.operands) != 2:
            continue
        if op.opcode not in ('arith.addi', 'arith.ori'):
            continue
        for i, operand in enumerate(op.operands):
            path = _priced_inner(hw, op, i, users)
            if path is None:
                continue
            inner, viewed = path
            if inner.uid not in candidates or len(inner.operands) != 2:
                continue
            primitive = _PATTERNS.get((op.opcode, inner.opcode))
            if primitive is None:
                continue
            source = (*inner.operands, op.operands[1-i])
            typ, inner_type = op.results[0].typ, inner.results[0].typ
            type_key = lambda v: (v.shape, v.layout, v.element)
            if (type_key(operand.typ) != type_key(typ) or type_key(source[-1].typ) != type_key(typ)
                    or inner_type.element != typ.element
                    or any(type_key(v.typ) != type_key(inner_type) for v in source[:2])):
                continue
            kinds = [_operand_origin(hw, v, memo) for v in source]
            if 'lane' not in kinds or kinds.count('constant_bus') > 1:
                continue
            if primitive == 'v_mad_u64_u32' and kinds[2] == 'constant_bus':
                # Avoid counting a full SGPR pair as a single bus use. The
                # VGPR-low-word and inline-accumulator forms need no copy.
                continue
            old, previous = _simple_vector(hw.plan(op)), _simple_vector(hw.plan(inner))
            if (old is None or previous is None or old[:2] != previous[:2]
                    or old[2].keys() != previous[2].keys() or viewed and old[0] != 1):
                continue
            per_wave, waves, owners = old
            fused = hw.primitive(primitive, 'valu', per_wave, waves=waves,
                                 notes='LLVM GFX9 ThreeOp_i32: one consumer, matching wave partition and constant-bus proof.')
            if not fused.demand or fused.unknown or set(fused.demand) != {'VALU'}:
                continue
            assign_work(fused, owners)
            fused._issue_scope_ready = True
            fused.geometry.append({'integer_packet_fusion': {'inner_uid': inner.uid, 'width': 32,
                                                             'source_width': typ.element,
                                                             'primitive': primitive}})
            selected[op.uid] = fused
            folded.add(inner.uid)
            break
    return IntegerPackets(selected, frozenset(folded), frozenset(low))
