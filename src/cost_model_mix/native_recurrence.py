"""Conservative per-backedge completeness proofs for independent ISA scoring.

Prices and scheduling remain in models.native, unchanged. Unrelated eliminated
source loops and non-CFG backward branches do not invalidate a proven physical
self-loop. Runtime-data and multi-block recurrences remain explicitly unknown.
"""
from dataclasses import replace
from pathlib import Path
import re


class RecurrenceNotProven(ValueError):
    pass


def _operands(inst):
    return [s.strip() for s in inst.operands.split(',')]


def _integer(token):
    try:
        return int(token, 0)
    except ValueError:
        return None


def _source_count(kernel, cfg, loop):
    instructions = cfg.blocks[loop['latch']].instructions
    loc = instructions[-1].source_location
    if not loc:
        return None
    matches = [row for row in kernel.loops if row.get('source_location') and
               (Path(row['source_location'][0]).name, row['source_location'][1]) ==
               (Path(loc[0]).name, loc[1])]
    # Exactly the existing debug-location matching contract. Ambiguous source
    # locations, even if one possible row happens to have a count, are not proof.
    if len(matches) != 1 or matches[0].get('trip_count') is None:
        return None
    count = matches[0]['trip_count']
    weights = {inst.loop_weight for inst in instructions}
    return count if weights == {count} else None


def _incoming_constant(cfg, header, register):
    """Last dominating definition along an unambiguous non-recurrent path."""
    current = header
    seen = {header}
    while True:
        parents = [p for p in cfg.blocks[current].predecessors if p != current]
        if len(parents) != 1 or parents[0] in seen:
            return None
        current = parents[0]
        seen.add(current)
        for inst in reversed(cfg.blocks[current].instructions):
            if register in inst.defs:
                parts = _operands(inst)
                if inst.opcode == 's_mov_b32' and len(parts) == 2 and parts[0] == register:
                    return _integer(parts[1])
                return None
        if not cfg.blocks[current].predecessors:
            return None


def _native_count(cfg, loop):
    body = cfg.blocks[loop['header']].instructions
    branch = body[-1]
    if branch.opcode not in ('s_cbranch_scc0', 's_cbranch_scc1'):
        return None
    # The copied extractor intentionally models only a subset of implicit
    # SCC definitions. For a NEW bound proof, unknown SALU instructions must
    # conservatively clobber SCC; never trust that incomplete defs list.
    def may_write_scc(inst):
        preserving = {'s_mov_b32', 's_mov_b64', 's_nop', 's_barrier'}
        return ('scc' in inst.defs or inst.opcode.startswith('s_') and
                inst.opcode not in preserving and not inst.opcode.startswith('s_waitcnt'))
    producer = next((i for i in reversed(body[:-1]) if may_write_scc(i)), None)
    if producer is None or not re.fullmatch(r's_cmp_(eq|lg|lt|le|gt|ge)_[iu]32', producer.opcode):
        return None
    args = _operands(producer)
    if len(args) != 2:
        return None
    updates = []
    for index, arg in enumerate(args):
        if not re.fullmatch(r's\d+', arg):
            continue
        writes = [i for i in body if arg in i.defs]
        if len(writes) != 1:
            continue
        update = writes[0]
        p = _operands(update)
        if update.opcode not in ('s_add_i32', 's_add_u32', 's_sub_i32', 's_sub_u32') or len(p) != 3 or p[:2] != [arg, arg]:
            continue
        step = _integer(p[2])
        initial = _incoming_constant(cfg, loop['header'], arg)
        if step is None or step == 0 or initial is None or update.index >= producer.index:
            continue
        if update.opcode.startswith('s_sub'):
            step = -step
        other = args[1 - index]
        bound = _integer(other)
        if bound is None and re.fullmatch(r's\d+', other) and not any(other in i.defs for i in body):
            bound = _incoming_constant(cfg, loop['header'], other)
        if bound is not None:
            updates.append((index, initial, step, bound))
    if len(updates) != 1:
        return None
    index, value, step, bound = updates[0]
    relation, signedness = re.fullmatch(r's_cmp_(eq|lg|lt|le|gt|ge)_([iu])32', producer.opcode).groups()
    for count in range(1, 4097):
        value += step
        # Reject wraparound instead of inventing an unbounded arithmetic model.
        lo, hi = (-(1 << 31), (1 << 31) - 1) if signedness == 'i' else (0, (1 << 32) - 1)
        if not lo <= value <= hi or not lo <= bound <= hi:
            return None
        a, b = (value, bound) if index == 0 else (bound, value)
        condition = {'eq': a == b, 'lg': a != b, 'lt': a < b, 'le': a <= b, 'gt': a > b, 'ge': a >= b}[relation]
        repeat = condition if branch.opcode == 's_cbranch_scc1' else not condition
        if not repeat:
            return count
    return None


def prove_native_recurrences(kernel, cfg):
    """Return a copied kernel with proved self-loop weights, and audit records."""
    if cfg.warnings:
        raise RecurrenceNotProven('unsupported native CFG: ' + '; '.join(cfg.warnings))
    if len(cfg.loop_carried) != len(cfg.backedges):
        raise RecurrenceNotProven('native backedge lacks a complete natural-loop scope')
    replacements = {}
    proofs = []
    for loop in cfg.loop_carried:
        if loop['header'] != loop['latch'] or len(loop['blocks']) != 1:
            raise RecurrenceNotProven('multi-block native recurrence has no complete single-candidate schedule')
        count = _native_count(cfg, loop)
        physical=count is not None
        source = 'physical scalar induction, dominating immediate initialization and SCC exit'
        if count is None:
            count = _source_count(kernel, cfg, loop)
            source = 'existing unambiguous debug-location loop mapping'
        if count is None or not float(count).is_integer() or not 1 <= count <= 4096:
            raise RecurrenceNotProven('native self-loop has no proved exact repetition count in the existing scheduling domain')
        body = cfg.blocks[loop['header']].instructions
        weights = {i.loop_weight for i in body}
        if not physical and weights not in ({1.0}, {count}):
            raise RecurrenceNotProven('native self-loop conflicts with existing repetition weights')
        for inst in body:
            replacements[inst.index] = replace(inst, loop_weight=float(count))
        proofs.append({'header': loop['header'], 'latch': loop['latch'], 'repetitions': count,
                       'bound_source': source, 'prices_changed': False})
    if not replacements:
        return kernel, proofs
    return replace(kernel, instructions=[replacements.get(i.index, i) for i in kernel.instructions]), proofs
