"""Emitted ISA facts feeding the same dependency/resource algebra as TTGIR."""
import math
from pathlib import Path
import re
from collections import Counter
from ..models.native.model import NativeModel
from ..models.native.extract import extract_kernel
from ..models.native.cfg import build_cfg
from ..models.native.memory_alignment import MemoryGeometryIndex
from ..models.native.native_lds import native_lds_geometry
from ..models.resource_scopes import service_capacity
from ..native_recurrence import _native_count, _source_count
from ..native_expansion import physical_multiblock_count, regular_loop
from ..scoring import Unscorable
from . import VERSION
from .hardware import Hardware, CacheReuse, memory_identity, residency
from .algebra import Work, Loop, Flow, Schedule, latest, phases, work_totals, kernel_cost, counter_limits, walk
from .memory import from_geometry, Region, private_geometry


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


def native_flow(cfg,loops,block_work):
    """Compact a laminar natural-loop tree into the shared Loop/Flow algebra."""
    scopes={header:set(loop['blocks']) for header,(loop,_) in loops.items()}
    def region(members,owner=None):
        rows=[];consumed=set()
        for block in cfg.topological:
            if block not in members or block in consumed:continue
            parents=tuple(parent for parent in cfg.block_dependencies.get(block,()) if parent in members)
            if block in loops and block!=owner:
                scope=scopes[block]
                if not scope<=members:raise Unscorable('Non-laminar native control scope','unsupported_native_loop')
                body=[region(scope,block)]
                used={value for work in walk(body) for value in work.inputs}
                defined={value for work in walk(body) for value in work.outputs}
                carried=tuple((value,value,value,value) for value in sorted(used&defined))
                rows.append((block,[Loop(body,loops[block][1],carried,block)],tuple(parent for parent in parents if parent not in scope)))
                # Every outgoing edge from the collapsed loop observes the
                # loop's completed transfer, including nested exit blocks.
                rows.extend((index,[],(block,)) for index in cfg.topological if index in scope and index!=block)
                consumed.update(scope)
            else:rows.append((block,block_work(block),parents))
        return Flow(tuple(rows))
    return [region(set(cfg.topological))]


def score_stage(model, record, instance, grid):
    from ..execution import evidence_enabled
    if grid is None:
        raise Unscorable('Graph replay needs a bound launch grid', 'unbound_grid')
    kernel = extract_kernel(record, instance,grid)
    if not math.prod(grid):
        return {'score': 0., 'zero_grid': True, 'artifact_hashes': kernel.hashes}
    if not kernel.instructions:
        raise Unscorable('Missing emitted instructions', 'missing_native_body')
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
    banks, bank_proof = native_lds_geometry(Path(record['amdgcn']).read_text(), kernel.instructions,
                                          context.waves, kernel.resources['wavefront_size'])
    explanations = []
    reuse = CacheReuse(model.cal)
    versions = {}

    def instruction(inst):
        geom, attribution = geometry.match(inst) if inst.kind in ('vmem_load', 'vmem_store', 'lds_load', 'lds_store', 'atomic', 'lds_atomic') else (None, None)
        if inst.kind.startswith('scratch'):
            geom=private_geometry(inst,context.waves,kernel.resources['wavefront_size'])
        waves = geom.get('waves', []) if geom else []
        issued = sum(wave['active_lanes'] > 0 for wave in waves) if waves else context.waves
        scope = geometry.match_execution(inst)
        if scope is not None:
            issued = min(issued, scope['issued_waves'])
        conflict = 1.
        bank_geometry=banks.get(inst.index)
        if inst.kind in ('lds_load', 'lds_store'):
            conflict = model.cal.phase_conflict(inst.opcode, bank_geometry or geom)['factor']
        reuse_key = cache_address(inst,versions)
        cache = reuse.scene(reuse_key) if inst.kind == 'vmem_load' else 'HBM'
        try:
            price = model.cal.barrier(context.waves) if inst.kind == 'barrier' else model.cal.price(inst, cache=cache, conflict=conflict)
        except (ValueError, KeyError) as error:
            raise Unscorable(str(error), 'missing_primitive', {'opcode': inst.opcode}) from error
        if price is None:
            raise Unscorable('Missing independent opcode price: ' + inst.opcode, 'missing_primitive')
        factor = 1.
        if inst.kind.startswith(('vmem', 'scratch')) and issued:
            active = sum(wave['active_lanes'] for wave in waves) / issued if waves else 64
            lines = sum(wave['lines'] for wave in waves) / issued if waves else 64
            phase = sum(wave.get('phase32_lines', wave['lines']) for wave in waves) / issued if waves else 64
            factor = model.cal.topology(inst.width, inst.kind.endswith('store'), active, lines,
                                        cache=cache, phase32_lines=phase,
                                        path='buffer' if inst.opcode.startswith('buffer') else 'global')['factor']
        services = {}
        issue = {}
        if inst.kind != 'barrier':
            services[price.resource] = price.interval * issued / service_capacity(price.resource, context.effective_waves)
            issue[price.resource]=price.interval*max(1.,issued/service_capacity(price.resource,context.waves)) if issued else 0.
            service_resource = price.service_resource or price.resource
            if price.service_interval is not None:
                services[service_resource] = price.service_interval * issued / service_capacity(service_resource, context.effective_waves)
                issue[service_resource]=price.service_interval*max(1.,issued/service_capacity(service_resource,context.waves)) if issued else 0.
            services[service_resource] *= factor
            issue[service_resource]*=factor
        if inst.kind.startswith(('vmem', 'scratch')) and issued:
            byte_count = 64 * sum(wave['lines'] for wave in waves) if waves else 64 * 64 * issued
            bandwidth = model.cal.memory_service_contract.bound(byte_count, 'store' if inst.kind.endswith('store') else 'load',
                                                               cache, context.active_compute_units_estimate, inst.opcode)
            if bandwidth:
                family, amount, _ = bandwidth
                services[family] = amount
                issue[family]=amount
        inputs = list(inst.uses)
        outputs = list(inst.defs)
        waits=[]
        if inst.kind == 'wait':
            for family, token in (('vmem', 'vmcnt'), ('lgkm', 'lgkmcnt')):
                match = re.search(r'\b' + token + r'\((\d+)\)', inst.operands)
                if match:
                    waits.append((family,int(match[1])))
                    if family == 'vmem' and int(match[1]) == 0:
                        reuse.complete()
            if inst.operands.strip()=='0':waits=[('vmem',0),('lgkm',0)];reuse.complete()
        if inst.kind=='barrier':waits.append(('lgkm',0))
        request=('vmem' if inst.kind.startswith(('vmem','scratch')) or inst.kind=='atomic' else
                 'lgkm' if inst.kind.startswith('lds') or inst.kind=='shuffle' and inst.opcode.startswith('ds_') else '')
        memory=instruction_memory(inst,geom,bank_geometry,instance)
        node = Work(price.latency if issued or inst.kind in ('barrier', 'wait', 'salu', 'control') else 0.,
                    services, tuple(inputs), tuple(outputs), memory,
                    inst.kind.endswith('load'), inst.kind.endswith('store') or 'atomic' in inst.kind,
                    False, inst.index,issue=issue,request=request if issued else '',waits=tuple(waits),
                    in_order=True,gate=inst.kind in ('control','wait','barrier'))
        if evidence_enabled():
            explanations.append({'instruction': inst.index, 'opcode': inst.opcode, 'price': price.as_dict(),
                                 'issued_waves': issued, 'services': services, 'geometry': geom, 'attribution': attribution})
        if inst.kind.startswith(('vmem', 'scratch')) and issued:
            reuse.touch(reuse_key, byte_count * math.prod(grid), inst.kind.endswith('store'))
        elif 'atomic' in inst.kind:
            reuse.touch(None, 0, True)
        for reg in inst.defs:
            versions[reg] = inst.index + 1
        return node

    limits={}
    for inst in kernel.instructions:
        for family,token in (('vmem','vmcnt'),('lgkm','lgkmcnt')):
            match=re.search(r'\b'+token+r'\((\d+)\)',inst.operands) if inst.kind=='wait' else None
            if match:limits[family]=max(limits.get(family,0),int(match[1]))
    limits.setdefault('vmem',0);limits.setdefault('lgkm',0)
    def block_nodes(block):
        nonlocal reuse
        reuse=CacheReuse(model.cal)
        return [instruction(inst) for inst in cfg.blocks[block].instructions]
    all_nodes=native_flow(cfg,loops,block_nodes)
    state=Schedule(limits).run(all_nodes)
    rows=[{'tail':max(state.finish.values(),default=0.),'services':work_totals(all_nodes)}]
    blocks = math.ceil(math.prod(grid) / model.cal.device['compute_units'])
    score = kernel_cost(rows, blocks, resident)
    result = {'score': score, 'artifact_hashes': kernel.hashes, 'resources': kernel.resources,
              'grid': list(grid), 'phases': rows, 'resident_blocks': resident,
              'blocks_per_completion_CU': blocks}
    result['emitted_opcode_counts']=dict(Counter(inst.opcode for inst in kernel.instructions))
    result['proved_loops']=[{'header':loop['header'],'latch':loop['latch'],'count':count} for loop,count in loops.values()]
    result['control_cost_contract']='feasible-path upper envelope' if any(
        len([child for child in block.successors if (block.id,child) not in cfg.backedges])>1
        for block in cfg.blocks) else 'statically bound control'
    if evidence_enabled():
        result.update(instructions=explanations, native_bank_proof=bank_proof)
    return result
