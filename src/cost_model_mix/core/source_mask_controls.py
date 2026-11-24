"""Keep small tensor i1 comparisons in native Wave64 mask registers.

The compiler can narrow equality of two proven 0/1 values (in particular
zext i1) and combine the predicates. This is a logical-use proof, not an
assumption that a tensor of lane selectors is uniform at runtime. Prices
and logical wave ownership are copied from the original compare's layout.
"""

from functools import lru_cache
import math

from ..models.ttgir.predicate_estimates import uniform_compile_literal
from ..models.ttgir.ttgir_hardware import Plan
from ..models.ttgir.ttgir_issue_scope import assign_work


_MASK_VIEWS = frozenset(('tt.splat', 'tt.broadcast', 'tt.expand_dims', 'tt.reshape',
                        'tt.trans', 'ttg.convert_layout'))
_BINARY = object()
_MASK_TILE_LIMIT = 64


def same_tile(a, b):
    return a.shape == b.shape and a.layout == b.layout


def binary_values(hw):
    """A cheap structural KnownBits subset; do not evaluate tensor data."""

    @lru_cache(maxsize=None)
    def value(uid):
        v = hw.p.values[uid]
        producer = v.producer
        if producer is None or v.typ.element not in ('i32', 'i1'):
            return None
        code = producer.opcode
        args = producer.operands
        if code == 'arith.constant':
            uniform, literal = uniform_compile_literal(hw.symbolic, v)
            return int(literal) if uniform and isinstance(literal, (int,bool)) and literal in (0,1) else None
        if code == 'tt.make_range' and 0 <= producer.attrs.get('start',-1) < producer.attrs.get('end',3) <= 2:
            start, end = producer.attrs['start'], producer.attrs['end']
            return start if end-start == 1 else _BINARY
        if code == 'arith.extui' and len(args) == 1 and args[0].typ.element == 'i1':
            return _BINARY
        if len(args) == 1 and code in _MASK_VIEWS:
            return value(args[0].uid)
        if len(args) == 2 and code in ('arith.andi', 'arith.ori', 'arith.xori'):
            a, b = (value(operand.uid) for operand in args)
            if code == 'arith.andi' and any(x == 0 for x in (a,b)):
                return 0
            if code == 'arith.andi' and any(x == 1 for x in (a,b)):
                return _BINARY if a is None or b is None or _BINARY in (a,b) else a & b
            if a is None or b is None:
                return None
            if _BINARY in (a,b):
                return _BINARY
            return {'arith.andi':a & b, 'arith.ori':a | b, 'arith.xori':a ^ b}[code]
        return None

    return value


def _single_extension(hw, value, cmp):
    ext = value.producer
    users = hw.demand.users.get(value.uid, ())
    if (ext is None or ext.opcode != 'arith.extui' or len(ext.operands) != 1
            or ext.operands[0].typ.element != 'i1' or not same_tile(value.typ, ext.operands[0].typ)
            or len(users) != 1 or users[0][0] is not cmp):
        return None
    return ext


def _compare_price(hw, op, instructions):
    original = hw.plan(op)
    counted = original.lookups
    if (original.unknown or original.wave_unknown_peak or original.conditional_demand or len(counted) != 1
            or not counted[0]['primitive'].startswith('v_cmp_') or set(original.demand) != {'VALU'}):
        return None
    row = counted[0]
    owners = {wave: work for (family,wave),work in original.wave_demand.items() if family=='VALU' and work > 0.}
    if not owners or not math.isclose(math.fsum(owners.values()),original.demand['VALU'],rel_tol=1e-8):
        return None
    parts = []
    out = Plan(reason='Typed tensor equality narrows a single-use 0/1 extension to Wave64 mask logic.')
    for opcode,kind in instructions:
        piece = hw.primitive(opcode,kind,row['inferred_instructions_per_wave'],waves=row['issued_waves'])
        if piece.unknown:
            return None
        assign_work(piece,owners)
        out.add(piece)
        parts.append(piece)
    if len(parts)>1:
        out.ordered_phases=parts
    return out


def prove_tensor_mask_folds(hw):
    if getattr(hw.p,'target',None) != 'hip:gfx936' or getattr(hw.p,'wave_size',None) != 64:
        return {}
    binary=binary_values(hw)
    replacements={}
    for op in hw.p.operations:
        if (op.opcode!='arith.cmpi' or op.attrs.get('predicate') not in ('eq','ne') or len(op.operands)!=2
                or not op.results or op.results[0].typ.element!='i1'):
            continue
        lhs,rhs=op.operands
        if (not lhs.typ.shape or math.prod(lhs.typ.shape)>_MASK_TILE_LIMIT or lhs.typ.element!='i32'
                or rhs.typ.element!='i32' or not same_tile(lhs.typ,rhs.typ)
                or not same_tile(lhs.typ,op.results[0].typ)):
            continue
        ext, other=_single_extension(hw,lhs,op),rhs
        if ext is None:
            ext, other=_single_extension(hw,rhs,op),lhs
        if ext is None:
            continue
        binary_other=binary(other.uid)
        if binary_other is None:
            continue
        second=_single_extension(hw,other,op)
        equal = op.attrs['predicate']=='eq'
        if binary_other is _BINARY:
            bitop=(('s_xnor_b64' if equal else 's_xor_b64','salu'),)
            # The other numeric operand need not already be a predicate.
            # If it isn't, keep its whole integer producer and explicitly
            # materialize its nonzero mask before combining.
            instructions=bitop if second is not None else (('v_cmp_ne_u32','valu'),)+bitop
        else:
            instructions=(('s_not_b64','salu'),) if equal != bool(binary_other) else ()
        folded=_compare_price(hw,op,instructions)
        if folded is None:
            continue
        replacements[op.uid]=folded
        for before in (ext,second):
            if before is not None:
                replacements[before.uid]=Plan(reason='The single user consumes this tensor predicate without materializing i32.')
    return replacements
