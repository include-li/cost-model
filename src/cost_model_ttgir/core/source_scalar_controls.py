"""Scalar mask and select lowering proved from integer TTGIR use chains."""
from dataclasses import dataclass, field
from functools import lru_cache

from ..models.ttgir.predicate_estimates import compile_literal
from ..models.ttgir.scalar_memory import plain_load
from ..models.ttgir.ttgir_hardware import Plan
from .source_lds_address import literal_lds_read_address
from .source_mask_controls import prove_tensor_mask_folds
from .source_peer_exchange import prove_peer_exchanges


_BOOL_USERS = frozenset(('eq', 'ne'))
_UNIFORM_OPS = frozenset(('arith.extui', 'arith.extsi', 'arith.addi', 'arith.subi', 'arith.cmpi',
                          'arith.andi', 'arith.ori', 'arith.xori', 'arith.select'))


def scalar(value, element=None):
    return (not value.typ.shape and value.typ.element in ('i1', 'i32')
            and (element is None or value.typ.element == element))


def literal(hw, value):
    if scalar(value) and value.producer is not None and value.producer.opcode == 'arith.constant':
        return compile_literal(hw.symbolic, value)
    return None


def boolean_consumers(hw, value, carriers):
    """Only users that can consume a 0/1 integer directly as a mask."""
    for op, index in hw.demand.users.get(value, ()):
        if op.opcode == 'arith.select' and index in (1, 2) and op.results[0].uid in carriers:
            continue
        if (op.opcode == 'arith.cmpi' and len(op.operands) == 2 and scalar(op.results[0], 'i1')
                and op.attrs.get('predicate') in _BOOL_USERS
                and literal(hw, op.operands[1 - index]) in (0, 1)):
            continue
        return False
    return True


def boolean_masks(hw):
    """Keep numerical widening if any user actually needs an i32 value.

    LLVM InstCombine reduces zext(i1), selects over 0/1, and eq/ne of those
    values to Boolean SSA. Then the pinned AMDGPU I1 lowering can keep the
    chain in wave masks. A fixpoint prevents dropping an extension through
    a later select whose result escapes the Boolean representation.
    """
    carriers = {}
    for op in hw.p.operations:
        if len(op.results) != 1 or not scalar(op.results[0], 'i32'):
            continue
        if (op.opcode == 'arith.extui' and len(op.operands) == 1 and scalar(op.operands[0], 'i1')
                and not hw.scalar_uniform(op.operands[0])):
            carriers[op.results[0].uid] = op, (), ''
        elif (op.opcode == 'arith.select' and len(op.operands) == 3 and scalar(op.operands[0], 'i1')
              and not hw.scalar_uniform(op.operands[0])):
            _, yes, no = op.operands
            a, b = literal(hw, yes), literal(hw, no)
            if a in (0, 1) and b in (0, 1):
                opcode = 's_not_b64' if a == 0 and b == 1 else ''
                carriers[op.results[0].uid] = op, (), opcode
            elif a in (0, 1) and no.uid in carriers:
                carriers[op.results[0].uid] = op, (no.uid,), 's_or_b64' if a else 's_andn2_b64'
            elif b in (0, 1) and yes.uid in carriers:
                carriers[op.results[0].uid] = op, (yes.uid,), 's_orn2_b64' if b else 's_and_b64'
    while True:
        rejected = [uid for uid, (_, parents, _) in carriers.items()
                    if any(parent not in carriers for parent in parents) or not boolean_consumers(hw, uid, carriers)]
        if not rejected:
            break
        for uid in rejected:
            del carriers[uid]
    result = {op.uid: opcode for op, _, opcode in carriers.values()}
    for uid in carriers:
        for op, index in hw.demand.users.get(uid, ()):
            if op.opcode != 'arith.cmpi':
                continue
            bit = literal(hw, op.operands[1 - index])
            inverted = (op.attrs['predicate'] == 'eq') != bool(bit)
            result[op.uid] = 's_not_b64' if inverted else ''
    return result


@dataclass(frozen=True)
class ScalarControls:
    masks: dict
    selects: dict
    tensor_masks: dict = field(default_factory=dict)

    def plan(self, hw, op, original):
        if op.uid in self.tensor_masks:
            return self.tensor_masks[op.uid]
        if op.uid in self.masks:
            key = self.masks[op.uid]
            return (hw.primitive(key, 'salu', notes='LLVM Boolean carrier retained as a Wave64 mask.') if key
                    else Plan(reason='All uses of this 0/1 value preserve its predicate representation.'))
        if op.uid not in self.selects or not original.demand.get('VALU'):
            return original
        plan = Plan().add(hw.primitive('s_and_b64', 'salu', notes='Transfer uniform VCC & EXEC truth to SCC.'))
        plan.add(hw.primitive('s_cselect_b32', 'salu', notes='Scalar select with two established SGPR/immediate data arms.'))
        if self.selects[op.uid]:
            copy = hw.primitive('v_mov_b32', 'valu', notes='Allow materialization at the boundary of the scalar select chain.')
            combined = Plan().add(plan).add(copy)
            combined.ordered_phases = [plan, copy]
            plan = combined
        return original if plan.unknown else plan


def prove_scalar_controls(hw):
    masks = boolean_masks(hw)
    arguments = {v.uid for v in hw.p.arguments if scalar(v)}

    @lru_cache(maxsize=None)
    def uniform(uid):
        value = hw.p.values[uid]
        op = value.producer
        if not scalar(value):
            return None
        if uid in arguments or op is not None and op.opcode in ('arith.constant', 'tt.get_program_id', 'tt.get_num_programs'):
            return False  # uniform, independent of LDS data
        if op is None:
            return None  # a phi or loop carry, with no register-class proof
        if op.opcode in _UNIFORM_OPS:
            inputs = [uniform(v.uid) for v in op.operands]
            return any(inputs) if None not in inputs else None
        if plain_load(op):
            pointer = op.operands[0].producer
            if pointer is not None and literal_lds_read_address(hw, pointer) is not None:
                return True  # same exact address, all active lanes in this wave
        return None

    sgpr = set(arguments)
    selected = {}
    for op in hw.p.operations:
        if len(op.results) != 1 or not scalar(op.results[0], 'i32'):
            continue
        uid = op.results[0].uid
        if op.opcode in ('arith.constant', 'tt.get_program_id', 'tt.get_num_programs'):
            sgpr.add(uid)
        elif (op.opcode == 'arith.select' and op.uid not in masks and len(op.operands) == 3
              and all(v.uid in sgpr for v in op.operands[1:]) and uniform(op.operands[0].uid) is True):
            # The data arms never need readfirstlane; only the condition
            # crosses from a wave mask to the scalar predicate.
            selected[op.uid] = uid
            sgpr.add(uid)
    selects = {op: any(use.uid not in selected for use, _ in hw.demand.users.get(uid, ()))
               for op, uid in selected.items()}
    return ScalarControls(masks, selects, {**prove_tensor_mask_folds(hw), **prove_peer_exchanges(hw)})
