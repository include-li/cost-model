"""Exact bounded native CFG expansion for independent scores, no new prices.

Only disjoint, single-entry, single-latch loops with a proved physical scalar
exit and no early exits are covered. Virtual control edges are not emitted
instructions, receive no price, and are never added to resource demand. The
unchanged original scheduler reissues the actual instructions on the expanded
DAG; original forward-path max and memory-counter semantics are preserved.
"""
from dataclasses import replace
import re
from types import SimpleNamespace

from .models.native.calibration import Price
from .models.native.cfg import build_cfg, schedule_paths
from .models.native.extract import Instruction
from .native_recurrence import RecurrenceNotProven, _native_count, _source_count, induction_instruction


class _ProofBlocks:
    """Only materialize predecessor-filtered blocks visited by a bound proof."""
    def __init__(self,cfg,header,body,predecessors):
        self.cfg=cfg
        self.cache={header:replace(cfg.blocks[header],instructions=body,predecessors=predecessors)}

    def __getitem__(self,index):
        if index not in self.cache:
            block=self.cfg.blocks[index]
            self.cache[index]=replace(block,predecessors=[p for p in block.predecessors if p in self.cfg.immediate_dominators])
        return self.cache[index]


def regular_loop(cfg, loop):
    """Single entry and sole latch exit; not an iteration-count proof."""
    nodes = set(loop['blocks']); header = loop['header']; latch = loop['latch']
    exits = [(node, target) for node in nodes for target in cfg.blocks[node].successors if target not in nodes]
    if len(exits) != 1 or exits[0][0] != latch:
        return False
    if any(node != header and any(p not in nodes and p in cfg.immediate_dominators for p in cfg.blocks[node].predecessors) for node in nodes):
        return False
    return True


def physical_multiblock_count(cfg, loop):
    nodes=set(loop['blocks']);header=loop['header'];latch=loop['latch']
    if not regular_loop(cfg,loop):return None
    body = [induction_instruction(inst) for inst in cfg.blocks[latch].instructions]
    branch = body[-1]
    if branch.opcode not in ('s_cbranch_scc0', 's_cbranch_scc1') or header not in cfg.blocks[latch].successors:
        return None
    # A mutable operand of the exit predicate must be updated in the latch;
    # conditional updates on a body alternative are not one update/iteration.
    compares = [i for i in body[:-1] if re.fullmatch(r's_cmp_(eq|lg|lt|le|gt|ge)_[iu]32', i.opcode)]
    if not compares:
        return None
    operands = [s.strip() for s in compares[-1].operands.split(',')]
    for register in operands:
        if any(register in inst.defs for n in nodes-{latch} for inst in cfg.blocks[n].instructions):
            return None
    target = re.search(r'\.LBB[\w_]+', branch.operands)
    taken_is_recurrence = target is not None and cfg.labels.get(target.group(0)) == header
    effective = branch.opcode if taken_is_recurrence else ('s_cbranch_scc1' if branch.opcode == 's_cbranch_scc0' else 's_cbranch_scc0')
    # Reuse the already-tested exact scalar arithmetic proof. This temporary
    # view is for the bound proof ONLY, not a fictitious serial cost schedule.
    instructions = [i for n in sorted(nodes-{latch}) for i in cfg.blocks[n].instructions] + body[:-1] + [replace(branch, opcode=effective)]
    blocks = _ProofBlocks(cfg,header,instructions,
        [p for p in cfg.blocks[header].predecessors if p not in nodes and p in cfg.immediate_dominators])
    return _native_count(SimpleNamespace(blocks=blocks), dict(loop, header=header))


def prepare_expansion(kernel, cfg):
    if cfg.warnings or len(cfg.loop_carried) != len(cfg.backedges):
        raise RecurrenceNotProven('native CFG lacks a complete natural-loop decomposition')
    loops = cfg.loop_carried
    scopes = [set(loop['blocks']) for loop in loops]
    if any(a & b for index, a in enumerate(scopes) for b in scopes[index+1:]):
        raise RecurrenceNotProven('nested or overlapping native loops need a separate exact expansion proof')
    repetitions = {}; proofs = []; weights = {}
    for loop in loops:
        if loop['header'] == loop['latch'] and len(loop['blocks']) == 1:
            count = _native_count(cfg, loop)
            source = 'physical scalar induction'
            if count is None:
                count = _source_count(kernel, cfg, loop)
                source = 'existing unambiguous source/debug repetition mapping'
        else:
            count = physical_multiblock_count(cfg, loop)
            source = 'physical scalar induction with sole latch exit; no early/nested exits'
        if count is None or not float(count).is_integer() or not 1 <= count <= 4096:
            raise RecurrenceNotProven('native recurrence lacks a proved exact repetition count in existing scheduling domain')
        count = int(count); repetitions[loop['header']] = count
        for node in loop['blocks']:
            for inst in cfg.blocks[node].instructions:
                weights[inst.index] = float(count)
        proofs.append(dict(header=loop['header'], latch=loop['latch'], blocks=loop['blocks'],
            repetitions=count, bound_source=source, schedule='original scheduler on an exact virtual expansion', prices_changed=False))
    priced_kernel = replace(kernel, instructions=[replace(inst, loop_weight=weights.get(inst.index, inst.loop_weight)) for inst in kernel.instructions])
    return priced_kernel, repetitions, proofs


def expanded_schedule(kernel, cfg, repetitions, regions):
    if len(regions) != 1:
        raise RecurrenceNotProven('original native joined-region evidence is required')
    region = regions[0]
    if any(value!=0 for value in region.unknown.values()):
        raise RecurrenceNotProven('unpriced native work cannot certify an expanded full schedule')
    # The unchanged model appends exactly one lookup per priced instruction in
    # physical order. Reject incomplete correspondence instead of guessing a
    # price for any missing/zero-active instruction or a control edge.
    if len(region.lookups) != len(kernel.instructions):
        raise RecurrenceNotProven('native lookup/instruction identity is not complete')
    prices = {}; issued = {}; requested = {}
    for inst, lookup in zip(kernel.instructions, region.lookups):
        if lookup['opcode'] != inst.opcode or lookup['count_per_wave'] != inst.loop_weight:
            raise RecurrenceNotProven('native lookup provenance no longer matches physical instructions')
        prices[inst.index] = (lookup['price'] if isinstance(lookup['price'],Price) else Price(**lookup['price']))
        issued[inst.index] = lookup['issued_waves']; requested[inst.index] = lookup['active_waves']
    loops = {loop['header']: loop for loop in cfg.loop_carried}
    membership = {node: loop['header'] for loop in cfg.loop_carried for node in loop['blocks']}
    instances = []
    for block in cfg.blocks:
        if block.id not in cfg.immediate_dominators:
            continue
        if block.id in membership:
            head = membership[block.id]
            instances += [(block.id, iteration) for iteration in range(repetitions[head])]
        else:
            instances.append((block.id, None))
    def label(key):
        return '.LBBcmm_'+str(key[0])+'_'+('outside' if key[1] is None else str(key[1]))
    def successor(block, iteration, target):
        head = membership.get(block)
        if head is None:
            return (target, 0 if target in membership else None)
        loop = loops[head]
        if block == loop['latch']:
            if iteration+1 < repetitions[head]: return (head, iteration+1)
            exits = [n for n in cfg.blocks[block].successors if n not in loop['blocks']]
            return (exits[0], 0 if exits[0] in membership else None)
        return (target, iteration if target in loop['blocks'] else None)
    # Put the genuine entry instance first. All other edges are explicit, so
    # assembly textual order is never mistaken for execution/dependence order.
    instances.sort(key=lambda key: (key != (0, 0 if 0 in membership else None), key[0], -1 if key[1] is None else key[1]))
    instructions = []; virtual_prices = {}; virtual_issued = {}; virtual_requests = {}; origin = {}
    def append(inst, key, original=None):
        inst = replace(inst, index=len(instructions), block=label(key), deps=(), loop_weight=1.)
        instructions.append(inst)
        if original is not None:
            virtual_prices[inst.index] = prices[original]
            virtual_issued[inst.index] = issued[original]; virtual_requests[inst.index] = requested[original]
            origin[inst.index] = original
        else:
            virtual_prices[inst.index] = Price(0.,0.,'CONTROL','virtual CFG edge',
                                              evidence='structural, no emitted instruction')
    def jump(key, target):
        append(Instruction(0,'s_branch',label(target),label(key),kind='control'), key)
    for key in instances:
        block, iteration = key; body = cfg.blocks[block].instructions; last = body[-1]
        is_latch = block in membership and loops[membership[block]]['latch'] == block
        for inst in body[:-1]: append(inst, key, inst.index)
        if is_latch:
            target = successor(block, iteration, None)
            append(replace(last, opcode='s_branch', operands=label(target)), key, last.index)
        elif last.opcode.startswith('s_cbranch'):
            match = re.search(r'\.LBB[\w_]+', last.operands)
            taken = cfg.labels.get(match.group(0)) if match else None
            if taken is None: raise RecurrenceNotProven('conditional native target is unresolved')
            append(replace(last, operands=label(successor(block, iteration, taken))), key, last.index)
            fall = next((n for n in cfg.blocks[block].successors if n != taken), None)
            if fall is not None: jump((block, str(iteration)+'_fall'), successor(block, iteration, fall))
        elif last.opcode == 's_branch':
            append(replace(last, operands=label(successor(block, iteration, cfg.blocks[block].successors[0]))), key, last.index)
        else:
            append(last, key, last.index)
            if cfg.blocks[block].successors:
                jump(key, successor(block, iteration, cfg.blocks[block].successors[0]))
    virtual = build_cfg(instructions)
    if virtual.backedges or virtual.warnings:
        raise RecurrenceNotProven('virtual expanded schedule did not form a proved DAG')
    from .models.native.scheduling import run,StateBudget
    try:states,trace=run(virtual,virtual_prices,virtual_issued,virtual_requests)
    except StateBudget as exc:raise RecurrenceNotProven(str(exc)) from exc
    if not states:raise RecurrenceNotProven('Expanded native CFG has no terminal state')
    critical=max(state.critical for state in states)
    return replace(region, critical_latency=critical), {
        'method':'coherent CFG state transfer, original prices; exact virtual control expansion',
        'emitted_native_instructions': len(kernel.instructions), 'virtual_schedule_instructions': len(instructions),
        'virtual_control_edges_are_unpriced_and_not_resource_work': True,
        'virtual_to_native_instruction': origin, 'critical_schedule_trace': trace}
