"""Emitted ISA facts feeding the same dependency/resource algebra as TTGIR."""
from dataclasses import replace
import math
from pathlib import Path
import re
from collections import Counter
from ..models.native.model import NativeModel
from ..models.native.extract import extract_kernel
from ..models.native.cfg import build_cfg
from ..models.native.memory_alignment import MemoryGeometryIndex
from ..models.native.native_lds import native_address_geometry
from ..models.native.kernarg import first_kernarg_read
from ..native_recurrence import _native_count, _source_count
from ..native_expansion import physical_multiblock_count, regular_loop
from .algebra import COUNTER_MAX
from ..plan_inputs import Unscorable
from . import VERSION
from .hardware import Hardware, CacheReuse, memory_identity, residency
from .algebra import Work, Loop, Flow, phases, walk
from .calendar import replay
from .grid_memory import account_memory
from .memory import from_geometry, Region, private_geometry
from ..models.memory_service import full_width_packets, packet_factors


class MachineModel(NativeModel):
    VERSION = VERSION

    def __init__(self, calibration):
        super().__init__(calibration)
        self.cal = Hardware(calibration, 'isa')
        self.analysis_policy = {}
        self.partial_ttgir_geometry = True

    def cache_scene(self, *args):
        return 'HBM', {'reason': 'No proved cache reuse at this instruction'}


def cache_address(instruction,versions):
    """Same native address registers + EXEC, possibly a different byte slice.

    This is valid for every CTA independently; it does not use a union of
    sampled launch addresses as a per-CTA proof. No base alignment is assumed.
    """
    if instruction.kind!='vmem_load' or instruction.width<=0:return None
    operands=instruction.operands.split(',',1)[-1]
    if re.search(r'\b(?:slc|dlc)\b',operands):return None
    match=re.search(r'\boffset:(-?(?:0x[0-9a-fA-F]+|\d+))\b',operands)
    if 'offset:' in operands and match is None:return None
    offset=int(match[1],16 if '0x' in match[1].lower() else 10) if match else 0
    if match:operands=operands[:match.start()]+operands[match.end():]
    address=('buffer' if instruction.opcode.startswith('buffer') else 'global',
             ' '.join(operands.split()),tuple((reg,versions.get(reg,0)) for reg in instruction.uses))
    region=Region('native:'+repr(address),(((),offset,offset+instruction.width),),True)
    return region,None,(),1


def native_waits(inst):
    """An ISA rendezvous has no counter threshold; explicit waits do."""
    if inst.kind != 'wait':
        return ()
    if inst.operands.split(';', 1)[0].strip() in ('0', '0x0'):
        return (('vmem', 0), ('lgkm', 0))
    waits = []
    for family, token in (('vmem', 'vmcnt'), ('lgkm', 'lgkmcnt')):
        match = re.search(r'\b' + token + r'\((\d+)\)', inst.operands.split(';', 1)[0])
        if match:
            waits.append((family, min(COUNTER_MAX[family], int(match[1]))))
    return tuple(waits)


def instruction_memory(inst,geometry,bank_geometry,instance):
    """Byte hazards use actual address spaces, not wait-counter families."""
    if inst.kind.startswith('scratch'):
        offset=re.search(r'\boffset:(\d+)',inst.operands)
        return Region('private:frame',(((),int(offset[1]),int(offset[1])+inst.width),),True) if geometry is not None and offset else Region('private:frame')
    if inst.kind.startswith('lds'):
        if bank_geometry:
            addresses=bank_geometry.get('lds_segments',[bank_geometry])
        else:
            # LLVM offsets relative to the emitted LDS arena are comparable
            # with the native integer slice. Other unresolved bases may alias
            # that arena but do not establish absolute byte offsets in it.
            addresses=geometry if geometry and geometry.get('base')=='@global_smem' else None
        return from_geometry('shared:native_LDS',addresses,instance,shared=True)
    if inst.kind not in ('vmem_load','vmem_store','atomic'):
        # ds_bpermute shares LGKM counters, not global/LDS memory addresses.
        return ''
    base=geometry.get('base','?') if geometry else '?'
    dtype=instance.get('tensor_shapes',{}).get(base.lstrip('%'),{}).get('dtype','i8')
    width=re.search(r'\d+',dtype);element_bytes=max(1,int(width.group())//8) if width else 1
    return from_geometry(base,geometry,instance,element_bytes=element_bytes)


def live_registers(cfg):
    """Physical register liveness, including native backedges and exit uses."""
    defined, exposed = {}, {}
    for block in cfg.topological:
        defs, uses = set(), set()
        for inst in cfg.blocks[block].instructions:
            uses.update(set(inst.uses) - defs)
            defs.update(inst.defs)
        defined[block], exposed[block] = defs, uses
    live = {block: set() for block in cfg.topological}
    while True:
        changed = False
        for block in reversed(cfg.topological):
            successors = cfg.blocks[block].successors
            needed = exposed[block] | (set().union(*(live.get(child, ()) for child in successors)) - defined[block])
            if needed != live[block]:
                live[block] = needed
                changed = True
        if not changed:
            return live


def linear_fragments(rows, boundary_blocks=frozenset()):
    """Expose straight work and proved cuts, retaining all other CFG edges."""
    if all(parents == ((rows[index - 1][0],) if index else ())
           for index, (_, _, parents) in enumerate(rows)):
        return [node for _, nodes, _ in rows for node in nodes]
    fragments = []
    pending = []
    def flush():
        if pending:
            ids = {block for block, _, _ in pending}
            fragments.append(Flow(tuple((block, body, tuple(p for p in parents if p in ids))
                                        for block, body, parents in pending)))
            pending.clear()
    for block, body, parents in rows:
        if block in boundary_blocks:
            flush()
            fragments.extend(body)
        else:
            pending.append((block, body, parents))
    flush()
    return fragments


def native_flow(cfg, loops, block_work, *, boundary_blocks=frozenset()):
    """Compact a laminar natural-loop tree into the shared Loop/Flow algebra."""
    scopes = {header: set(loop['blocks']) for header, (loop, _) in loops.items()}
    live = live_registers(cfg) if loops else {}

    def region(members, owner=None):
        rows, consumed = [], set()
        for block in cfg.topological:
            if block not in members or block in consumed:
                continue
            parents = tuple(parent for parent in cfg.block_dependencies.get(block, ()) if parent in members)
            if block in loops and block != owner:
                scope = scopes[block]
                if not scope <= members:
                    raise Unscorable('Non-laminar native control scope', 'unsupported_native_loop')
                body = region(scope, block)
                defined = {value for work in walk(body) for value in work.outputs}
                live_exits = set().union(*(live.get(child, ()) for node in scope
                                           for child in cfg.blocks[node].successors if child not in scope))
                carried = tuple((value, value, value, value) for value in sorted(defined & (live[block] | live_exits)))
                rows.append((block, [Loop(body, loops[block][1], carried, block)],
                             tuple(parent for parent in parents if parent not in scope)))
                # Every outgoing edge from the collapsed loop observes the
                # loop's completed transfer, including nested exit blocks.
                rows.extend((index, [], (block,)) for index in cfg.topological if index in scope and index != block)
                consumed.update(scope)
            else:
                rows.append((block, block_work(block), parents))
        return linear_fragments(rows, boundary_blocks if owner is None else frozenset())

    return region(set(cfg.topological))


def native_cache_key(inst, versions, memory, geometry, attribution, repeated):
    if inst.kind != 'vmem_load' or re.search(r'\b(?:slc|dlc)\b', inst.operands):
        return None
    if (not repeated and geometry and not geometry.get('unknown_control')
            and attribution and attribution['method'] == 'compiler_source_location_kind_width'
            and memory.complete and memory.spans and not memory.storage.endswith(':?')):
        # Within the same acyclic block: exact support, not an envelope or a
        # first-iteration address. No unproved cache-line alignment.
        return memory, None, (), 1
    if geometry and geometry.get('native_relative_address') and not geometry.get('unknown_control'):
        # The scalar base and soffset versions name a wave-relative address, not
        # a distinct allocation. Keep that identity only for completed reuse,
        # never use it to prove different native bases do not alias.
        base = tuple((reg, versions.get(reg, 0)) for reg in geometry['native_scalar_base_registers'])
        path = 'buffer' if inst.opcode.startswith('buffer_') else 'global'
        region = from_geometry('?', geometry, {})
        identity = Region('native:' + repr((path, base)), region.spans, region.complete)
        # With a buffer descriptor of unknown bounds, only equal widths and
        # equal request support prove equal OOB behavior. No spatial widening.
        if path == 'buffer':
            return identity, (inst.width, identity.spans), (), 1
        return identity, None, (), 1
    return cache_address(inst, versions)


def wave_transactions(hardware, inst, waves, issued, cache):
    """Per-wave measured/derived issue quanta, not a lookup at mean geometry."""
    store = inst.kind.endswith('store')
    path = 'buffer' if inst.opcode.startswith('buffer') else 'global'
    if waves is None:
        wave_size = hardware.device['wave_size']
        waves = [{'active_lanes': wave_size, 'lines': wave_size}] * issued
    factors = list(packet_factors(hardware, width=inst.width, store=store, waves=waves, cache=cache, path=path).values())
    oob_waves = max(0, issued - len(factors))
    # OOB instructions use frontend issue but no bytes retire through HBM.
    return sum(factors) + oob_waves, max(factors + [int(oob_waves > 0)]), 64 * sum(wave['lines'] for wave in waves)


def memory_packet_work(hardware, inst, waves, issued, cache, context, geometry):
    """Sum physical service of proved launch classes, not of a mean wave."""
    scenes = geometry.get('packet_domains') if geometry else None
    if scenes is None:
        scenes = [(1., waves, issued, False)]
    wave_size = hardware.device['wave_size']
    total = peak = raw_work = volume = 0.
    services = {}
    completion_port = {}
    conditions = set()
    for weight, members, active_waves, unknown in scenes:
        demand, longest, size = wave_transactions(hardware, inst, members, active_waves, cache)
        total += weight * demand
        raw_work = max(raw_work, demand)
        peak = max(peak, longest)
        volume += weight * size
        bandwidth = hardware.memory_service_contract.bound(
            size, 'store' if inst.kind.endswith('store') else 'load', cache,
            1, inst.opcode,
            full_packets=not unknown and full_width_packets(members, wave_size, inst.width, active_waves))
        if bandwidth:
            family, amount, proof = bandwidth
            conditions.add(proof['channel_condition'])
            services[family] = services.get(family, 0.) + weight * amount
            completion_port[family] = max(completion_port.get(family, 0.), amount)
    return total, peak, raw_work, volume, services, completion_port, conditions


def score_stage(model, record, instance, grid):
    from ..execution import evidence_enabled
    if grid is None:
        raise Unscorable('Graph replay needs a bound launch grid', 'unbound_grid')
    kernel = extract_kernel(record, instance,grid)
    if not math.prod(grid):
        return {'score': 0., 'zero_grid': True, 'artifact_hashes': kernel.hashes}
    if not kernel.instructions:
        raise Unscorable('Missing emitted instructions', 'missing_native_body')
    # HCU gfx9's textual direct-to-LDS store spelling is not accepted by the
    # device assembler.  Never price it as a second DMA engine if a malformed
    # or intermediate artifact reaches native scoring.
    if any(inst.opcode.startswith(('global_store', 'buffer_store')) and
           re.search(r'\blds\b', inst.operands, re.I) for inst in kernel.instructions):
        raise Unscorable('Unsupported direct-to-LDS store pseudo-instruction',
                         'unsupported_direct_to_lds')
    if any(inst.opcode in ('s_swappc_b64', 's_call_b64', 's_setpc_b64') for inst in kernel.instructions):
        raise Unscorable('Native call graph is not expanded', 'unsupported_native_callgraph')
    resident = residency(model.cal.device, kernel.resources)
    if resident < 1:
        raise Unscorable('Native resource use exceeds target capacity', 'resource_capacity_exceeded')
    context = model.context(kernel, instance, grid)
    cfg = build_cfg(kernel.instructions)
    if cfg.warnings:
        raise Unscorable('Native CFG is incomplete', 'unsupported_native_cfg', {'warnings': cfg.warnings})
    # A dominating synchronization cannot be optimized out by a source-domain
    # mask. Detect a definite price gap before expensive address analysis.
    exits=[block.id for block in cfg.blocks if not block.successors]
    dominators=[]
    for block in exits:
        chain=set()
        while block not in chain:
            chain.add(block)
            parent=cfg.immediate_dominators.get(block)
            if parent is None or parent==block:break
            block=parent
        dominators.append(chain)
    mandatory=set.intersection(*dominators) if dominators else set()
    if any(inst.kind=='barrier' for block in mandatory for inst in cfg.blocks[block].instructions):
        try:model.cal.barrier(context.waves)
        except ValueError as error:raise Unscorable(str(error),'missing_primitive',{'opcode':'s_barrier','preflight':'dominating native instruction'}) from error
    loops = {}
    for loop in cfg.loop_carried:
        members = set(loop['blocks'])
        if loop['header'] in loops:
            raise Unscorable('Native loop has shared headers or multiple latches','unsupported_native_loop')
        for previous,_ in loops.values():
            other=set(previous['blocks'])
            if members&other and not (members<other or other<members):
                raise Unscorable('Non-laminar native loop scopes', 'unsupported_native_loop')
        count = (_native_count(cfg, loop) or _source_count(kernel, cfg, loop)) if len(members) == 1 else physical_multiblock_count(cfg, loop)
        if count is None and len(members)>1 and regular_loop(cfg,loop):
            count=_source_count(kernel,cfg,loop)
        if count is None:
            raise Unscorable('Native loop count has no physical/source proof', 'unproved_native_iteration_count')
        # A source runtime branch was already rejected in TTGIR. Native
        # reconvergence still needs an explicit finite control summary.
        body_edges = [(a, b) for a in members for b in cfg.blocks[a].successors
                      if b in members and (a, b) not in cfg.backedges]
        loops[loop['header']] = (loop, int(count))
    kernel.proved_loop_counts=[{'source_location':cfg.blocks[loop['latch']].instructions[-1].source_location,
        'count':count,'instructions':frozenset(inst.index for block in loop['blocks'] for inst in cfg.blocks[block].instructions)}
        for loop,count in loops.values()]
    geometries = model.memory_geometry(kernel, instance, context)
    geometry = MemoryGeometryIndex(geometries)
    assembly = Path(record['amdgcn']).read_text()
    entry_kernarg = first_kernarg_read(assembly, cfg.blocks[0].instructions, context.waves)
    banks, native_addresses, bank_proof = native_address_geometry(
        assembly, kernel.instructions, context.waves,
        kernel.resources['wavefront_size'], cfg=cfg)
    repeated = set().union(*(row['instructions'] for row in kernel.proved_loop_counts))
    explanations = []
    memory_attributions = Counter()
    channel_conditions = Counter()
    traffic = Counter()
    smem = Counter()
    smem_completion = Counter()
    reuse = CacheReuse(model.cal)
    versions = {}

    def instruction(inst):
        geom, attribution = geometry.match(inst) if inst.kind in ('vmem_load', 'vmem_store', 'lds_load', 'lds_store', 'atomic', 'lds_atomic') else (None, None)
        if inst.kind.startswith('scratch'):
            geom=private_geometry(inst,context.waves,kernel.resources['wavefront_size'])
        native_address = native_addresses.get(inst.index)
        if native_address is not None and (geom is None or geom.get('attribution_bound')):
            if geom is None or sum(w['lines'] for w in native_address['waves']) < sum(w['lines'] for w in geom['waves']):
                geom = native_address
                attribution = {'method': 'native_scalar_base_relative_offset', 'prior_attribution': attribution}
        waves = geom.get('waves') if geom else None
        if waves is not None:
            active_waves = sum(wave['active_lanes'] > 0 for wave in waves)
            issued = max(active_waves, geom.get('issued_waves', active_waves))
        else:
            scope = geometry.match_execution(inst)
            issued = scope['issued_waves'] if scope is not None else context.waves
        conflict = 1.
        bank_geometry=banks.get(inst.index)
        if inst.kind in ('lds_load', 'lds_store'):
            conflict = model.cal.phase_conflict(inst.opcode, bank_geometry or geom)['factor']
        memory = instruction_memory(inst, geom, bank_geometry, instance)
        reuse_key = native_cache_key(inst, versions, memory, geom, attribution, inst.index in repeated)
        cache = reuse.scene(reuse_key) if inst.kind == 'vmem_load' else 'HBM'
        try:
            priced = replace(inst, smem_scene='kernarg_first_touch') if inst.index == entry_kernarg else inst
            price = model.cal.barrier(context.waves) if inst.kind == 'barrier' else model.cal.price(priced, cache=cache, conflict=conflict)
        except (ValueError, KeyError) as error:
            raise Unscorable(str(error), 'missing_primitive', {'opcode': inst.opcode}) from error
        if price is None:
            raise Unscorable('Missing independent opcode price: ' + inst.opcode, 'missing_primitive')
        is_vmem = inst.kind.startswith(('vmem', 'scratch'))
        services, issue = {}, {}
        total = local_total = issued
        peak, byte_count = int(issued > 0), 0
        if is_vmem and issued:
            total, peak, local_total, byte_count, services, issue, conditions = memory_packet_work(
                model.cal, inst, waves, issued, cache, context, geom)
            channel_conditions.update(conditions)
            traffic['requested_line_bytes'] += byte_count
            traffic['completed_reuse_line_request_bytes' if cache == 'L2' else 'unresolved_backing_line_request_bytes'] += byte_count
        if inst.kind == 'smem_load':
            smem['wave_requests'] += issued
            smem['payload_bytes'] += issued * inst.width
            smem_completion[price.evidence] += 1
        if inst.kind != 'barrier':
            # Wait arrival is a queue dependency below; decoding/issuing a
            # wait instruction uses the same scalar port as other s_* work.
            resource = 'SALU' if inst.kind == 'wait' else price.resource
            service_resource = price.service_resource or resource
            intervals = {resource: price.interval}
            if price.service_interval is not None:
                intervals[service_resource] = price.service_interval
            for resource, interval in intervals.items():
                demand, longest = (total, peak) if resource == service_resource else (issued, int(issued > 0))
                services[resource] = interval * demand / model.cal.contract.service_capacity(resource, context.effective_waves)
                local_demand = local_total if resource == service_resource else issued
                issue[resource] = interval * max(longest, local_demand / model.cal.contract.service_capacity(resource, context.waves))
        inputs = list(inst.uses)
        outputs = list(inst.defs)
        waits = native_waits(inst)
        if ('vmem', 0) in waits:
            reuse.complete()
        request=('vmem' if inst.kind.startswith(('vmem','scratch')) or inst.kind=='atomic' else
                 'lgkm' if inst.kind.startswith(('lds', 'smem')) or inst.kind=='shuffle' and inst.opcode.startswith('ds_') else '')
        node = Work(price.latency if issued or inst.kind in ('barrier', 'wait', 'salu', 'control') else 0.,
                    services, tuple(inputs), tuple(outputs), memory,
                    inst.kind.endswith('load'), inst.kind.endswith('store') or 'atomic' in inst.kind,
                    False, inst.index,issue=issue,request=request if issued else '',waits=tuple(waits),
                    in_order=True,gate=inst.kind in ('control','wait','barrier'),
                    completion={key:value for key,value in issue.items()
                                if key.startswith('MEMORY_') or key == 'LDS_MEMORY'},
                    issue_scope=price.issue_scope,
                    service_scope=price.service_scope,
                    counter=price.counter)
        if evidence_enabled():
            explanations.append({'instruction': inst.index, 'opcode': inst.opcode, 'price': price.as_dict(),
                                 'issued_waves': issued, 'services': services, 'geometry': geom, 'attribution': attribution})
        if is_vmem and issued:
            attribution_kind = attribution['method'] if attribution else ('private_geometry' if geom else 'unattributed')
            memory_attributions[(inst.kind, attribution_kind, cache)] += 1
            reuse.touch(reuse_key, byte_count * math.prod(grid), inst.kind.endswith('store'))
        elif 'atomic' in inst.kind:
            reuse.touch(None, 0, True)
        for reg in inst.defs:
            versions[reg] = inst.index + 1
        return node

    def block_nodes(block):
        nonlocal reuse
        reuse = CacheReuse(model.cal)
        return [instruction(inst) for inst in cfg.blocks[block].instructions]

    loop_blocks = {block for loop, _ in loops.values() for block in loop['blocks']}
    sync_blocks = {block for block in mandatory - loop_blocks
                   if any(inst.kind == 'barrier' for inst in cfg.blocks[block].instructions)}
    all_nodes = native_flow(cfg, loops, block_nodes, boundary_blocks=sync_blocks)
    barriers = {inst.index for inst in kernel.instructions if inst.kind == 'barrier'}
    rows = phases(all_nodes, split_after=lambda work: work.source in barriers)
    blocks = math.ceil(math.prod(grid) / model.cal.device['compute_units'])
    score, replay_proof = replay([(all_nodes, 1.)], blocks, resident)
    # A producer wave does not wait for every active CU to retire an
    # identical request. The calendar carries local packet/RAW clocks. Charge
    # aggregate channel occupation once for the actual launch, including its
    # partial last CU round. Phases already include loop and path multiplicity.
    score, memory_proof = account_memory(model, kernel, instance, grid, all_nodes, rows, score)
    result = {'score': score, **memory_proof, 'artifact_hashes': kernel.hashes, 'resources': kernel.resources,
              'grid': list(grid), 'phases': rows, 'resident_blocks': resident,
              'blocks_per_completion_CU': blocks, 'calendar': replay_proof}
    result['emitted_opcode_counts']=dict(Counter(inst.opcode for inst in kernel.instructions))
    result['static_memory_attributions'] = [{'kind': kind, 'geometry': geometry, 'cache': cache, 'instructions': count}
                                            for (kind, geometry, cache), count in sorted(memory_attributions.items())]
    result['static_backing_channel_conditions'] = dict(channel_conditions)
    result['static_vmem_traffic'] = dict(traffic, contract=(
        'Static request-line volumes before loop/control replay; unresolved backing work is not measured HBM traffic.'))
    if smem:
        result['static_smem'] = dict(smem, completion_price_evidence=dict(smem_completion))
    result['proved_loops']=[{'header':loop['header'],'latch':loop['latch'],'count':count} for loop,count in loops.values()]
    result['control_cost_contract']='feasible-path upper envelope' if any(
        len([child for child in block.successors if (block.id,child) not in cfg.backedges])>1
        for block in cfg.blocks) else 'statically bound control'
    if evidence_enabled():
        result.update(instructions=explanations, native_bank_proof=bank_proof)
    return result
