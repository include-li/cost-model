"""TTGIR facts and lowering, without the legacy score/scheduling engine."""
from collections import Counter
from dataclasses import replace
from itertools import groupby
import math
from types import SimpleNamespace
from ..storage import digest, identity
from ..models.ttgir.ttgir_model import TTGIRModel
from ..models.ttgir.ttgir_hardware import HardwareInference
from ..models.ttgir.ttgir_ir import Evaluator, known, SSAValueBinding, Pointer
from ..models.ttgir.geometry import Expr
from ..models.ttgir.runtime_estimates import prepare_dependencies, runtime_dependent
from ..models.ttgir.ttgir_pressure import width_adjusted_trace
from ..models.grid_domain import domain_points, coordinates, iteration_classes, DomainError
from ..scoring import Unscorable
from ..models.static_memory import bind as bind_static_memory,uniform_trip_count
from . import VERSION
from .algebra import Work, Loop, Flow, phases
from .calendar import replay
from .hardware import Hardware, CacheReuse, memory_identity, normalized_services, residency
from .hardware_contract import GFX936_PACKED_VGPR_ADDRESSABLE
from .memory import Region, from_geometry
from .source_membar import local_barriers
from .source_device_packets import device_stream, expand_memory, packet_proof
from .source_cache_replay import Wire, wire_kind
from .source_local_reads import LocalReadWindow, read_words
from .source_operand_frontier import expose_frontiers
from .source_reduce_frontier import expose_register_reductions
from .source_prefetch import layout_prefetch_body, retime_loop_entries
from .source_stream_feed import matched_read, rectangle_for_launch, replay_feed
from .control import condition, flow, loop_bindings, incoming_values
from .source_grid import AccessWindow, compose


POLICY = dict(runtime_data_estimates=True, sample_loop_geometry=True,
              nonlinear_runtime_value_atoms=True, allow_unknown_iteration_fallback=False)


def check_control(program, instance, grid):
    """Reject unbounded dynamic repetition, not finite conditional work.

    An unknown finite branch has a structural execution envelope. It is not
    evidence that layouts cannot be compared. No payload or branch likelihood
    is substituted: extraction records and prices the feasible acyclic paths.
    """
    if grid is not None and not math.prod(grid):
        return
    prepare_dependencies(program)
    cache=getattr(program,'control_checks',None)
    if cache is None:cache={};program.control_checks=cache
    key=identity((instance,grid))
    if key in cache:return
    evaluator = Evaluator(program, instance.get('sizes', {}), coordinates(None, grid or (1,)), grid or (1,),static_memory=bind_static_memory(instance))
    def walk(region, ev):
        if len(region.blocks)>1:
            _,_,_,reachable,_,_=flow(region,ev)
            operations=[op for block in region.blocks if block in reachable for op in region.blocks[block]]
        else:operations=region.operations
        for op in operations:
            predicate = None
            if op.opcode in ('scf.if', 'cf.cond_br', 'scf.condition') and op.operands:
                predicate = op.operands[0]
            if op.opcode in ('scf.for', 'scf.while'):
                count, proof = ev.loop_count(op)
                if count is None:count,proof=uniform_trip_count(ev,op)
                dependencies = list(op.bounds)
                if op.opcode == 'scf.while':
                    dependencies += [term.operands[0] for child in op.regions for term in child.operations
                                     if term.opcode == 'scf.condition' and term.operands]
                if count is None and any(runtime_dependent(value) for value in dependencies):
                    raise Unscorable('Loop count depends on runtime tensor contents',
                                     'runtime_data_dependent_control', {'line': op.source_line, 'operation': op.opcode})
                if count == 0:
                    continue
                if count is not None:
                    bindings,bounds,_=loop_bindings(program,op,ev,count,proof)
                    child_ev=ev.fork(bindings,ev.evaluation_epoch+((op.uid,'control'),))
                    child_ev.symbol_bounds=bounds
                    for child in op.regions:walk(child,child_ev)
                    continue
            if op.opcode == 'scf.if' and predicate is not None:
                value = condition(predicate,ev)
                if value is not None:
                    index = 0 if value else 1
                    if index < len(op.regions):
                        walk(op.regions[index], ev)
                    continue
            for child in op.regions:
                walk(child, ev)
    walk(program.root, evaluator)
    cache[key]=True


class SourceModel(TTGIRModel):
    VERSION = VERSION

    def __init__(self, calibration, **_):
        super().__init__(calibration, assess_backend=False)
        self.cal = Hardware(self.cal, 'ttgir')
        self.analysis_policy = dict(POLICY)

    def program(self, record):
        paths = record.get('ttgir_stages') or [record.get('ttgir')]
        if isinstance(paths, dict):
            paths = list(paths.values())
        key = identity([(path, digest(path)) for path in paths if path])
        # The inherited parser's caches are request-local and content keyed.
        marker = getattr(self, '_source_content', {})
        path_key = repr((record.get('ttgir'), record.get('ttgir_stages')))
        if marker.get(path_key) != key:
            self.program_cache.pop(path_key, None)
            self.resource_cache.pop(path_key, None)
            marker[path_key] = key
        self._source_content = marker
        program = super().program(record)
        program.analysis_policy = dict(POLICY)
        program.iteration_permissions = {}
        return program

    def kernel(self, record, instance):
        program = self.program(record)
        key = identity(program.hashes)
        if key not in self.resource_cache:
            estimate = Inference(program, self.cal).resources()
            self.resource_cache[key] = estimate, program.pressure_events, program.pressure_recipe
        estimate, program.pressure_events, program.pressure_recipe = self.resource_cache[key]
        return program, SimpleNamespace(resources=dict(estimate), hashes=program.hashes, metadata={})


class Inference(HardwareInference):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.eval.static_memory=bind_static_memory(self.instance)
        self.reuse = CacheReuse(self.cal)
        self.current_scene = 'HBM'
        self.mechanism_facts = {}
        self.value_reads={}
        from ..models.memory_service import active_compute_units
        self.active_cus = active_compute_units(self.cal, self.eval.grid)
        self.cache_bytes={'L2':0.,'HBM':0.}

    def runtime_context(self, bindings, evaluation_epoch):
        child = super().runtime_context(bindings, evaluation_epoch)
        child.reuse = CacheReuse(self.cal)
        child.local_read_window = None  # no speculative read residency across control/loop slots
        child.value_reads=dict(self.value_reads)
        if hasattr(self, 'reload_bases'):
            child.reload_bases = set(self.reload_bases)
        child.cache_bytes={'L2':0.,'HBM':0.}
        return child

    def cache_scene(self, base):
        return self.current_scene, {'evidence': 'completed_equal_address_reuse' if self.current_scene == 'L2'
                                    else 'backing_memory_without_reuse_proof',
                                    'capacity_source': self.cal.cache_knees['source']}

    def prove_local_return(self, op, plan):
        window = getattr(self, 'local_read_window', None)
        if window is None or window.disabled:
            return plan
        base = plan.memory_base
        device_effect = (plan.reads or plan.writes) and not base.startswith('shared:')
        traffic = sum(proof.get('requested_or_line_bytes', 0) for row in plan.geometry for proof in (
            row.get('memory_service_contract', {}), row.get('memory_conditional_service', {})))
        # An omitted side effect cannot be represented as zero cache bytes.
        scalar_cache = bool(plan.lookups) and all(row['kind'] == 'smem' for row in plan.lookups)
        unknown = device_effect and (not base or not traffic) and not scalar_cache
        load = None
        if (op.opcode == 'hcug.buffer_load' and plan.reload_packets and base and
                {row['primitive'] for row in plan.lookups if row['kind'] == 'vmem_load'} == {'buffer_load_dword'}):
            arg = self.arguments.get(base)
            bytes_per_word = arg.typ.loaded().bytes if arg is not None else 4
            binding = self.instance.get('provenance', {}).get('compiler_buffer_bindings', {}).get(base.lstrip('%'), {})
            load = read_words(from_geometry(base, plan.geometry, self.instance, element_bytes=bytes_per_word),
                              plan.reload_packets, op.source_line, binding.get('offset', 0) * bytes_per_word)
        proof = window.price(load) if not unknown and window.prefix + traffic <= window.capacity else None
        if proof is not None:
            scene = self.current_scene
            self.current_scene = 'L1'
            try:
                hot = self._build_plan(op)
            finally:
                self.current_scene = scene
            exact = [r['price'] for r in hot.lookups if r['kind'] == 'vmem_load']
            if (exact and not hot.unknown and hot.latency < plan.latency and all(
                    p['evidence'] == 'measured' and "'L1'" in p['source'] for p in exact)):
                # Readiness evidence is per CU; do not convert the already
                # budgeted backing service into an unmeasured L1 throughput.
                proof.update(previous_raw_ticks=plan.latency, proved_cu_raw_ticks=hot.latency,
                             timing_source=exact[0]['source'])
                plan = replace(plan, latency=hot.latency, geometry=[*plan.geometry, {'local_read_return': proof}])
        # The data-bearing first phase consumes op operands before the
        # publication. A plain barrier with no operand path never primes L1.
        phases = plan.ordered_phases
        publish = bool(phases and any(part.barriers for part in phases[1:]) and
                       any(r['kind'] == 'lds_store' for r in phases[0].lookups))
        window.observe(op.uid, (v.uid for v in op.operands), (v.uid for v in op.results), traffic=traffic,
                       unknown=unknown, write=device_effect and plan.writes, load=load, publish=publish)
        return plan

    def plan(self, op):
        memory = op.opcode in ('tt.load', 'tt.store', 'hcug.buffer_load', 'hcug.buffer_store')
        key = None
        consumed=set().union(*(self.value_reads.get(value.uid,set()) for value in op.operands))
        self.reuse.complete(consumed)
        plan = super().plan(op)
        if memory:
            typ, pointer, mask, store, atomic = self._memory_spec(op)
            region=from_geometry(plan.memory_base,plan.geometry,self.instance,element_bytes=typ.bytes)
            masked=any(row.get('unknown_control') for row in plan.geometry if 'waves' in row)
            argument=self.arguments.get(plan.memory_base)
            binding=self.instance.get('provenance',{}).get('compiler_buffer_bindings',{}).get(plan.memory_base.lstrip('%'),{})
            alignment=math.gcd(64,getattr(argument,'alignment',1),int(binding.get('offset',0))*typ.bytes)
            key=(region,mask.uid if masked and mask is not None else None,self.eval.evaluation_epoch,alignment)
            scene=self.reuse.scene(key) if not store else 'HBM'
            if scene=='L2':
                self.current_scene='L2';plan=self._build_plan(op)
            lines = sum(wave['lines'] for row in plan.geometry for wave in row.get('waves', []))
            self.cache_bytes[scene]+=lines*64
            self.reuse.touch(key, lines * 64 * math.prod(self.eval.grid), plan.writes)
            if plan.reads:consumed.add(key)
        elif plan.writes and not plan.memory_base.startswith('shared:'):
            self.reuse.touch(None, 0, True)
        plan = self.prove_local_return(op, plan)
        for result in op.results:self.value_reads[result.uid]=set(consumed)
        if plan.barriers:self.reuse.complete(consumed)
        self.current_scene = 'HBM'
        return plan


def _facts(details):
    return {'details':details,'operations':[],'loops':[],'instructions':Counter(),
            'primitives':set(),'widths':set(),'banks':set(),'conditional_controls':[]}


def _merge_facts(target, rows, instruction_counts=None):
    """Path envelope for counts; union diagnostic locations and mechanisms."""
    for field in ('primitives','widths','banks'):
        target[field].update(value for row in rows for value in row[field])
    for field in ('operations','loops','conditional_controls','local_read_returns','read_line_bursts','loop_entry_layouts'):
        values = [value for row in rows for value in row.get(field, ())]
        if values:
            target.setdefault(field, []).extend(values)
    if instruction_counts is None:
        instruction_counts={opcode:max(row['instructions'].get(opcode,0.) for row in rows)
                            for opcode in {key for row in rows for key in row['instructions']}}
    target['instructions'].update(instruction_counts)


def local_services(hw, plan, waves, wave_limits):
    amounts = normalized_services(plan, waves, wave_limits=wave_limits, contract=hw.cal.contract)
    # Source packet plans include device service multiplied by active CUs.
    # A local consumer waits on its own request only. Whole-grid occupation
    # is composed after CTA replay, without duplicating it in every clock.
    active_cus = getattr(hw, 'active_cus', None) or 1
    return {key: ticks / active_cus if key.startswith('MEMORY_') else ticks
            for key, ticks in amounts.items()}


def replay_work(hw, op, plan, inputs, outputs):
    services = local_services(hw, plan, hw.service_waves, False)
    issue = local_services(hw, plan, hw.p.warps, True)
    price_rows = [row['price'] for row in plan.lookups if row.get('price')]

    def uniform(field):
        values = {row[field] for row in price_rows if row.get(field)}
        return next(iter(values)) if len(values) == 1 else 'mixed'

    if any(not math.isfinite(x) or x < 0 for x in (plan.latency, *services.values())):
        raise Unscorable('Invalid primitive cost', 'invalid_cost_domain')
    control = op.opcode in ('cf.br', 'cf.cond_br')
    region = ''
    if plan.memory_base:
        argument = hw.arguments.get(plan.memory_base)
        region = from_geometry(plan.memory_base, plan.geometry, hw.instance,
                               element_bytes=argument.typ.loaded().bytes if argument is not None else 1)
    # LDS and SMEM share the gfx936 LGKM counter. An aggregate plan is
    # represented by its latest completion; this is sufficient for cnt(0),
    # but not for claiming a candidate's exact partial wait instruction.
    request = 'lgkm' if services.get('LDS_MEMORY', 0.) or issue.get('LGKM', 0.) else ''
    barrier = bool(plan.barriers)
    publication = barrier and bool(price_rows) and all(row.get('kind') == 'barrier' for row in plan.lookups)
    storage = getattr(region, 'storage', '')
    explicit_shared = isinstance(storage, str) and storage.startswith('shared:') and not storage.endswith(':?')
    wire = None
    if getattr(hw, 'streaming_packet_view', False) and not explicit_shared:
        charge = sum(proof.get('requested_or_line_bytes', 0) for row in plan.geometry for proof in (
            row.get('memory_service_contract', {}), row.get('memory_conditional_service', {})))
        if charge and charge == int(charge):
            kind = ''
            alignment = 1
            packets = ()
            if plan.reload_packets and isinstance(region, Region) and region.complete:
                memory = {row['primitive'] for row in plan.lookups if row['kind'] in ('vmem_load', 'vmem_store')}
                kind = wire_kind(op, next(iter(memory))) if len(memory) == 1 else ''
                if kind:
                    elem_bytes = argument.typ.loaded().bytes if argument is not None else 1
                    backing = hw.instance.get('provenance', {}).get('compiler_buffer_bindings', {}).get(plan.memory_base.lstrip('%'), {})
                    delta = backing.get('offset', 0) * elem_bytes
                    alignment = math.gcd(64, getattr(argument, 'alignment', 1), delta)
                    packets = tuple((width, tuple((wave, terms, lo + delta, mask) for wave, terms, lo, mask in accesses))
                                    for width, accesses in plan.reload_packets)
            tail = max([plan.latency, *[v for k, v in issue.items() if k.startswith('MEMORY_')]])
            split = next((row['read_line_burst']['service_bytes_by_port'] for row in plan.geometry
                          if 'read_line_burst' in row), ())
            if split:
                # Do not apply an additional store-prime discount to the same burst.
                wire = Wire(int(charge), tail, port_bytes=split)
            else:
                wire = Wire(int(charge), tail, kind, alignment, packets)
    cold_raw = next((row['local_read_return']['previous_raw_ticks'] for row in plan.geometry
                     if 'local_read_return' in row), None)
    work = Work(plan.latency, services, inputs, outputs, region, plan.reads, plan.writes,
                barrier, op.source_line, issue=issue, in_order=control, gate=control or publication,
                request=request, waits=(('lgkm', 0),) if publication else (),
                completion={key: value for key, value in issue.items()
                            if key.startswith('MEMORY_') or key == 'LDS_MEMORY'},
                issue_scope=uniform('issue_scope'), service_scope=uniform('service_scope'),
                counter=uniform('counter'), lds_completion_tail=plan.lds_completion_tail,
                shared_allocations=(storage,) if explicit_shared else (),
                barrier_scope='lds_publication' if publication else '',source_operation=op.uid,wire=wire, cold_raw=cold_raw)
    if (getattr(hw, 'streaming_packet_view', False) and not explicit_shared
            and op.opcode in ('tt.load', 'hcug.buffer_load')
            and packet_proof(plan) is not None):
        charges = [(local_services(hw, packet['plan'], hw.service_waves, False),
                    local_services(hw, packet['plan'], hw.p.warps, True)) for packet in plan.issue_packets]
        work.device_packets = expand_memory(work, op, plan, charges)
        scene = getattr(hw, 'strided_feed', None)
        if scene is not None and work.device_packets:
            work.stream_feed = matched_read(hw, scene, op, plan)
    return work


def private_work(hw, op, event, inputs, outputs, store, evidence, multiplier):
    """Price an unproved private-cache scene via independent VMEM primitives.

    A private dword is lane-interleaved within a wave on gfx936. One grouped
    transfer per slot/wave is the conservative scalar lowering. No backend
    slot width, L2 residency or actual spilled instruction is assumed.
    """
    opcode = 'scratch_store_dword' if store else 'scratch_load_dword'
    words = sum(count for _, count in event)
    price = hw.cal.vmem(opcode, 4, 'HBM', store)
    requests = words * hw.p.warps
    occupancy = requests * price.interval
    budget = {'VMEM':occupancy / hw.cal.contract.issue_capacity('VMEM', hw.service_waves)}
    issue = {'VMEM':max(words * price.interval, occupancy / hw.cal.contract.issue_capacity('VMEM', hw.p.warps))}
    channel, ticks, _ = hw.cal.memory_service_contract.bound(requests * hw.p.wave_size * 4,
        'store' if store else 'load', 'HBM', 1)
    budget[channel] = issue[channel] = ticks
    tail = price.latency + (words - 1) * price.interval
    evidence['instructions'][opcode] += multiplier * requests
    evidence['primitives'].add(opcode)
    return Work(tail, budget, inputs, outputs, Region('global:private-cta'), not store, store,
                source=op.source_line, issue=issue, issue_scope='simd_issue', service_scope='device_shared', counter='vmem')


def scalar_narrow_load(op, plan):
    if op.opcode not in ('tt.load','hcug.buffer_load') or len(op.results)!=1:
        return False
    typ=op.results[0].typ
    if not typ.shape or typ.bytes>=4:
        return False
    loads=[row['primitive'] for row in plan.lookups if row.get('kind')=='vmem_load']
    return bool(loads) and all(name.endswith(('ubyte','sbyte','ushort','sshort')) for name in loads)



def restore_cold_reads(nodes):
    return [replace(work, latency=work.cold_raw, cold_raw=None) if work.cold_raw is not None else work
            for work in nodes]

def materialization_pressure(hw, nodes, evidence):
    recipe=getattr(hw.p,'pressure_recipe',None)
    if recipe is None or not all(isinstance(node,Work) for node in nodes):
        return nodes
    scalar=getattr(hw,'scalar_pressure_loads',())
    events=width_adjusted_trace(hw.p,recipe,scalar,GFX936_PACKED_VGPR_ADDRESSABLE)
    if not events:
        return nodes
    out=[]
    for uid,batch in groupby(nodes,key=lambda work:work.source_operation):
        group=list(batch); pressure=events.get(uid)
        if pressure is None:
            out.extend(group);continue
        op=SimpleNamespace(uid=uid,source_line=group[0].source)
        prerequisite=()
        if pressure.before:
            prerequisite=(('pressure-eviction',uid),)
            out.append(private_work(hw,op,pressure.before,tuple(v for v,_ in pressure.before),prerequisite,True,evidence,1))
        if pressure.reloads:
            done=(('pressure-refill',uid),)
            out.append(private_work(hw,op,pressure.reloads,prerequisite,done,False,evidence,1))
            # Keep this access grouped in device replay so a split request
            # cannot bypass its newly exposed register refill dependency.
            group[0]=replace(group[0],inputs=group[0].inputs+done,device_packets=())
        out.extend(group)
        if pressure.after:
            inputs=group[-1].outputs+tuple(v for v,_ in pressure.after)
            out.append(private_work(hw,op,pressure.after,inputs,(),True,evidence,1))
    # The L1 witness counted all visible VMEM traffic before this pass.
    # Synthetic private requests are additional traffic, so withdraw the
    # short return latency rather than treating it as prefix-proved.
    out = restore_cold_reads(out)
    evidence.pop('local_read_returns', None)
    evidence['projected_pressure']={'stores':sum(w for e in events.values() for _,w in (*e.before,*e.after)),
        'reloads':sum(w for e in events.values() for _,w in e.reloads), 'scalar_memory_results':len(scalar)}
    return out


def extract(hw, region, evidence, multiplier=1):
    nodes = []
    if len(region.blocks) > 1:
        labels, successors, parents, _, ordered, remaining = flow(region, hw.eval)
        if remaining:
            raise Unscorable('TTGIR CFG cycle needs a finite iteration proof', 'unbound_control_flow')
        if any(len(successors[key])>1 for key in ordered):
            window = getattr(hw, 'local_read_window', None)
            capacity = window.capacity if window is not None and not window.disabled else 0
            entry_prefix = window.prefix if capacity else None
            if window is not None:
                window.stop()  # never carry ready values across a CFG join
            blocks=[];block_facts=[];path_counts={};path_bytes={};l1_prefix={}
            for block in ordered:
                incoming=incoming_values(region,block,parents[block])
                bindings={uid:hw.eval.snapshot_binding(values[0]) for uid,values in incoming.items()
                          if values and all(value.uid==values[0].uid for value in values)}
                child=hw.runtime_context(bindings,hw.eval.evaluation_epoch+((region.uid,block),))
                if capacity:
                    prefixes = [l1_prefix.get(parent) for parent in parents[block]] if parents[block] else [entry_prefix]
                    child.local_read_window = LocalReadWindow.join_prefixes(capacity, prefixes)
                facts=_facts(evidence['details'])
                body=[Work(0.,inputs=tuple(value.uid for value in values),outputs=(uid,)) for uid,values in incoming.items()]
                body.extend(extract(child,SimpleNamespace(blocks={},operations=region.blocks[block]),facts,multiplier))
                if capacity:
                    child_window = getattr(child, 'local_read_window', None)
                    l1_prefix[block] = child_window.prefix if child_window is not None and not child_window.disabled else None
                incoming=[path_counts[parent] for parent in parents[block] if parent in path_counts]
                counts=Counter(facts['instructions'])
                for opcode in {key for row in incoming for key in row}:
                    counts[opcode]+=max(row.get(opcode,0.) for row in incoming)
                path_counts[block]=counts;block_facts.append(facts)
                path_bytes[block]={level:amount+max((path_bytes[parent][level] for parent in parents[block] if parent in path_bytes),default=0.)
                                   for level,amount in child.cache_bytes.items()}
                blocks.append((block,body,tuple(parents[block])))
            exits=[block for block in ordered if not successors[block]]
            counts={opcode:max(path_counts[block].get(opcode,0.) for block in exits)
                    for opcode in {key for block in exits for key in path_counts[block]}}
            _merge_facts(evidence,block_facts,counts)
            for level in hw.cache_bytes:hw.cache_bytes[level]+=max((path_bytes[block][level] for block in exits),default=0.)
            hw.reuse=CacheReuse(hw.cal)
            evidence['conditional_controls'].append({'region':region.uid,'kind':'acyclic CFG',
                'contract':'feasible-path dependency/resource envelope; no branch probability'})
            return [Flow(tuple(blocks))]
        operations = [op for block in ordered for op in region.blocks[block]]
    else:
        operations = region.operations
    if getattr(hw, 'source_operand_frontiers', False):
        operations, entries = retime_loop_entries(hw, operations)
        if entries:
            evidence.setdefault('loop_entry_layouts', []).extend(entries)
    for op in operations:
        if op.opcode in ('scf.for', 'scf.while', 'scf.if'):
            window = getattr(hw, 'local_read_window', None)
            if window is not None:
                window.stop()
        if op.opcode in ('scf.for', 'scf.while'):
            count, proof = hw.eval.loop_count(op)
            if count is None:
                count, proof = uniform_trip_count(hw.eval, op)
            if count is None:
                raise Unscorable('Loop trip count is not bound by the instance', 'unbound_loop_count', proof)
            body = op.regions[-1]
            terminal = next((term for term in reversed(body.operations) if term.opcode == 'scf.yield'), None)
            yielded = terminal.operands if terminal is not None else ()
            if len(op.loop_arguments) != len(op.results) or len(yielded) != len(op.loop_arguments):
                raise Unscorable('Incomplete loop carried SSA', 'unsupported_loop_transfer')
            carries = tuple((arg.uid, arg.initial.uid, value.uid, result.uid)
                            for arg, value, result in zip(op.loop_arguments,
                                yielded, op.results))
            if count == 0:
                nodes.append(Loop([], 0, carries, op.source_line))
                continue
            iteration_body, latch_conversions = (layout_prefetch_body(hw, op, body, terminal)
                                                  if count > 1 else (body, ()))
            bindings,symbol_bounds,steps=loop_bindings(hw.p,op,hw.eval,int(count),proof)
            groups=None
            if op.opcode=='scf.for' and all(step is not None for uid,step in steps.items()
                                          if any(v.uid==uid and (v.typ.pointer or v.typ.element.startswith('i')) for v in op.loop_arguments)):
                try:
                    classes=iteration_classes(hw,op,proof['bounds'],int(count),{uid:step for uid,step in steps.items() if step is not None})
                    if len(classes)<=64:
                        groups=[]
                        for _,items in groupby(classes,key=lambda row:tuple(row['interval'])):
                            sequence=list(items);lo,hi=sequence[0]['interval'];period=sequence[0]['step']
                            q,r=divmod(hi-lo,period)
                            if q:groups.append((list(range(lo,lo+period)),q))
                            if r:groups.append((list(range(lo,lo+r)),1))
                except DomainError:pass
            groups=groups if groups is not None else [([None],int(count))]
            previous=False
            for indices,repetitions in groups:
                cycle=[]
                for position,index in enumerate(indices):
                    current,bounds,_=loop_bindings(hw.p,op,hw.eval,int(count),proof,index)
                    child=hw.runtime_context(current,hw.eval.evaluation_epoch+((op.uid,index),))
                    child.eval.symbol_bounds=bounds
                    if position:
                        cycle.extend(Work(0.,inputs=(value.uid,),outputs=(arg.uid,)) for arg,value in zip(op.loop_arguments,yielded))
                    if op.opcode=='scf.while':
                        for child_region in op.regions:
                            cycle.extend(Work(0.,inputs=(arg.uid,),outputs=(alias.uid,)) for arg,alias in zip(op.loop_arguments,child_region.arguments))
                            cycle.extend(extract(child,child_region,evidence,multiplier*repetitions))
                    else:cycle.extend(extract(child,iteration_body,evidence,multiplier*repetitions))
                    for level,amount in child.cache_bytes.items():hw.cache_bytes[level]+=amount*repetitions
                bindings_ready=tuple((arg,result if previous else initial,yielded,result) for arg,initial,yielded,result in carries)
                nodes.append(Loop(cycle,repetitions,bindings_ready,op.source_line));previous=True
            if op.opcode=='scf.while':
                final,bounds,_=loop_bindings(hw.p,op,hw.eval,int(count),proof,int(count))
                child=hw.runtime_context(final,hw.eval.evaluation_epoch+((op.uid,int(count)),))
                child.eval.symbol_bounds=bounds
                nodes.extend(Work(0.,inputs=(result.uid,),outputs=(arg.uid,)) for arg,result in zip(op.regions[0].arguments,op.results))
                nodes.extend(extract(child,op.regions[0],evidence,multiplier))
            evidence['loops'].append({'line': op.source_line, 'count': count, 'latch_layout_lines':latch_conversions,
                                      'geometry': 'proved affine/residue classes' if groups[0][0][0] is not None else 'common affine iteration with bounded unknown carries',
                                      'geometry_classes':sum(len(indices) for indices,_ in groups)})
            continue
        if op.opcode == 'scf.if':
            predicate = condition(op.operands[0],hw.eval)
            if predicate is None:
                # The successor must await the predicate and branch issue,
                # even when its arithmetic does not consume the loaded value.
                guard=replace(op,opcode='cf.cond_br',results=[],regions=[])
                nodes.extend(extract(hw,SimpleNamespace(blocks={},operations=[guard]),evidence,multiplier))
                branches=[];facts=[];traffic=[]
                for index in range(2):
                    child=hw.runtime_context({},hw.eval.evaluation_epoch+((op.uid,'branch',index),))
                    branch_facts=_facts(evidence['details'])
                    body=extract(child,op.regions[index],branch_facts,multiplier) if index<len(op.regions) else []
                    terminal=next((term for term in reversed(op.regions[index].operations) if term.opcode=='scf.yield'),None) if index<len(op.regions) else None
                    if terminal:
                        body.extend(Work(0.,inputs=(value.uid,),outputs=(result.uid,)) for value,result in zip(terminal.operands,op.results))
                    branches.append((index,body,()))
                    facts.append(branch_facts);traffic.append(child.cache_bytes)
                _merge_facts(evidence,facts)
                for level in hw.cache_bytes:hw.cache_bytes[level]+=max(row[level] for row in traffic)
                hw.reuse=CacheReuse(hw.cal)
                evidence['conditional_controls'].append({'line':op.source_line,'kind':'scf.if',
                    'contract':'feasible-path dependency/resource envelope; no branch probability'})
                nodes.append(Flow(tuple(branches)))
                continue
            index = 0 if predicate else 1
            if index < len(op.regions):
                child = op.regions[index]
                nodes.extend(extract(hw, child, evidence,multiplier))
                terminal = next((term for term in reversed(child.operations) if term.opcode == 'scf.yield'), None)
                if terminal:
                    for source, result in zip(terminal.operands, op.results):
                        nodes.append(Work(0., inputs=(source.uid,), outputs=(result.uid,)))
            continue
        plan = hw.plan(op)
        missing = {key: value for key, value in plan.unknown.items() if value}
        if missing:
            raise Unscorable('Unpriced lowered work', 'missing_primitive', {'line': op.source_line, 'unknown_work': missing})
        inputs = tuple(value.uid for value in op.operands)
        outputs = tuple(value.uid for value in op.results)
        if getattr(hw.p,'pressure_recipe',None) is not None and scalar_narrow_load(op,plan):
            hw.scalar_pressure_loads.add(op.results[0].uid)
        # Shared layout conversions contain store/publication/load/reuse
        # phases. A barrier inside the op must not retroactively block its
        # earlier stores, or implicitly drain unrelated global memory.
        parts = plan.ordered_phases or [plan]
        for index, part in enumerate(parts):
            incoming = inputs if index == 0 else (('source-phase', op.uid, index - 1),)
            outgoing = outputs if index + 1 == len(parts) else (('source-phase', op.uid, index),)
            work = replay_work(hw, op, part, incoming, outgoing)
            if index == 0 and (plan.lds_packet_stream is not None or
                               getattr(hw, 'source_operand_frontiers', False) and op.opcode == 'tt.dot' or
                               getattr(hw, 'streaming_packet_view', False) and
                               (work.device_packets or op.opcode == 'arith.extf' or plan.register_reduce_suffix is not None)):
                work.source_lowering = (op, plan)
            if op.opcode == 'ttg.convert_layout' and part.lds_packet_stream is not None and index + 1 == len(parts):
                work.source_lowering = (op, part)
            nodes.append(work)
        services = local_services(hw, plan, hw.service_waves, False)
        for row in plan.lookups:
            evidence['instructions'][row['primitive']]+=multiplier*row.get('inferred_instructions_per_wave',0.)*row.get('issued_waves',1.)
            evidence['primitives'].add(row['primitive'])
        for row in plan.geometry:
            if 'read_line_burst' in row:
                evidence.setdefault('read_line_bursts', []).append(dict(row['read_line_burst'], line=op.source_line))
            if 'local_read_return' in row:
                evidence.setdefault('local_read_returns', []).append(dict(row['local_read_return'], line=op.source_line))
            if 'width' in row:evidence['widths'].add((row.get('kind',''),row['width']))
            bank=row.get('bank_conflict', row.get('lds_phase', {}))
            if 'factor' in bank:evidence['banks'].add(bank['factor'])
        if evidence['details']:
            evidence['operations'].append({'line': op.source_line, 'opcode': op.opcode,
                'latency': plan.latency, 'services': services, 'lookups': plan.lookups, 'geometry': plan.geometry})
    return nodes


def score_stage(model, record, instance, grid):
    from ..execution import evidence_enabled
    if grid is None:
        raise Unscorable('Graph replay needs a bound launch grid', 'unbound_grid')
    program = model.program(record)
    if math.prod(grid) == 0:
        return {'score': 0., 'zero_grid': True, 'artifact_hashes': program.hashes}
    program, kernel = model.kernel(record, instance)
    physical = model.cal.contract
    estimate = kernel.resources
    if (program.warps > physical.max_waves_per_cu or
            estimate['resource_estimate_details']['largest_explicit_allocation'] > physical.lds_bytes_per_cu):
        raise Unscorable('An explicit launch/allocation exceeds physical LDS or wave capacity',
                         'resource_capacity_exceeded', estimate)
    resident = residency(physical, estimate)
    if resident == 0:
        # A typed SSA peak can exceed physical residency even for lowered
        # programs: splitting/rematerialization, RA spilling, and HCU scratch
        # decomposition happen after TTGIR. Do not certify an allocation or
        # price hypothetical spill traffic; use the single-resident scenario.
        estimate['residency_evidence'] = 'single CTA scenario; pre-allocation pressure exceeds capacity'
        resident = 1
    launch_blocks = math.prod(grid)
    units = model.cal.device['compute_units']
    blocks = math.ceil(launch_blocks / units)
    context=model.context(kernel,instance,grid)
    strided_feed = rectangle_for_launch(model.cal, program, instance, tuple(grid)) if launch_blocks > resident * units else None
    combined = []
    reports, domains = [], []
    for point, weight in domain_points(tuple(grid), program, instance):
        hw = Inference(program, model.cal, instance, coordinates(point, grid), grid)
        hw.service_waves=context.effective_waves
        hw.streaming_packet_view = launch_blocks > resident * units
        hw.strided_feed = strided_feed
        hw.source_operand_frontiers = program.target == 'hip:gfx936' and program.wave_size == 64
        plateaus = getattr(model.cal, 'cache_knees', {}).get('platform_ends', ())
        if hw.source_operand_frontiers and launch_blocks <= units and plateaus:
            hw.local_read_window = LocalReadWindow(plateaus[0])
        if (hw.streaming_packet_view and program.target == 'hip:gfx936' and program.wave_size == 64 and
                getattr(model.cal, 'vmem_store_reload_window', 0)):
            hw.reload_bases = set()
        hw.scalar_pressure_loads = set()
        hw.eval.tensor_shapes = instance.get('tensor_shapes', {})
        evidence = _facts(evidence_enabled())
        nodes = materialization_pressure(hw, extract(hw, program.root, evidence), evidence)
        if hw.source_operand_frontiers and not evidence.get('projected_pressure'):
            if hw.streaming_packet_view:
                nodes = expose_register_reductions(hw, nodes, evidence.setdefault('register_reduction_frontiers', []), replay_work, local_services)
            nodes = expose_frontiers(hw, nodes, evidence.setdefault('operand_frontiers', []), replay_work, local_services)
        if program.warps > 1:
            nodes, sites = local_barriers(nodes, model.cal.barrier(program.warps).latency)
            evidence['implicit_lds_publication'] = sites
        domains.append((nodes, weight))
        evidence['cache_bytes']=dict(hw.cache_bytes)
        reports.append(dict(evidence,primitives=sorted(evidence['primitives']),widths=sorted(evidence['widths']),banks=sorted(evidence['banks']),
                            domain_point=point, cardinality=round(weight * math.prod(grid))))
    feed_proof = feed_schedule = None
    if strided_feed is not None and not any(row.get('projected_pressure') for row in reports):
        domains, feed_proof, feed_schedule = replay_feed(domains, launch_blocks, units, resident)
    for nodes, weight in domains:
        for index, row in enumerate(phases(nodes)):
            while len(combined) <= index:
                combined.append({'tail': 0., 'services': {}})
            combined[index]['tail'] = max(combined[index]['tail'], row['tail'])
            for key, value in row['services'].items():
                combined[index]['services'][key] = combined[index]['services'].get(key, 0.) + weight * value
    local_ticks, replay_proof = replay(domains, blocks, resident)
    # An estimated private region does not have a proved whole-launch cache
    # window. Do not discount its traffic using the public buffer proof.
    windows = None if any(row.get('projected_pressure') for row in reports) else AccessWindow(program, instance, grid).prove()
    cost, memory_proof = compose(model.cal, domains, grid, local_ticks, windows)
    if feed_schedule is not None:
        duration, device_proof = feed_schedule
        memory_proof['strided_read_feed'] = feed_proof
        memory_proof['source_device_replay'] = device_proof
        memory_proof['source_device_replay_ticks'] = duration
        cost = max(cost, duration)
    elif 'resident_read_model' not in memory_proof and launch_blocks > resident * units:
        channel_ticks = memory_proof['grid_memory_service_ticks'].get('MEMORY_HBM', 0.)
        if channel_ticks >= local_ticks:
            use_cache=getattr(model.cal,'vmem_store_reload_window',0)
            if use_cache:
                reference=model.cal.memory_service_contract.bound(1,'load','L2',1)
                l2=reference[1] if reference else 0.
            else:
                l2=0.
            duration, device_proof = device_stream(domains, launch_blocks, units, resident,
                                                    reuse_capacity=use_cache,l2_rate=l2)
            memory_proof['source_device_replay'] = device_proof
            if duration is not None:
                if device_proof.get('forwarded_load_bytes'):
                    memory_proof['pre_forwarding_grid_memory_service_ticks']=memory_proof['grid_memory_service_ticks']
                    memory_proof['grid_memory_service_ticks']=device_proof['device_port_work']
                    cost=max(local_ticks,duration)
                else:
                    cost = max(cost, duration)
                memory_proof['source_device_replay_ticks'] = duration
    result = {'score': cost, **memory_proof, 'artifact_hashes': program.hashes, 'resources': kernel.resources,
              'grid': list(grid), 'blocks_per_completion_CU': blocks, 'resident_blocks': resident,
              'phases': combined, 'calendar': replay_proof, 'loops': [loop for row in reports for loop in row['loops']]}
    # The source summary is not an ordering certificate after an
    # ownership-sensitive collective or redistribution lowers to hardware.
    result['native_refinement_required'] = any(
        op.opcode in ('tt.reduce', 'tt.scan', 'ttg.convert_layout') for op in program.operations)
    result['physical_signature']={'waves':program.warps,'resident_blocks':resident,
        'widths':sorted({tuple(width) for row in reports for width in row['widths']}),
        'banks':sorted({bank for row in reports for bank in row['banks']}),
        'communication':sorted({primitive for row in reports for primitive in row['primitives']
                                if primitive.startswith('ds_') or 'dpp' in primitive or 'mmac' in primitive})}
    cache_totals={level:sum(row['cache_bytes'][level]*row['cardinality'] for row in reports) for level in ('L2','HBM')}
    result['cache_service_bytes']=cache_totals
    result['proved_cache_reuse_fraction']=cache_totals['L2']/sum(cache_totals.values()) if sum(cache_totals.values()) else 0.
    instructions=Counter()
    for row in reports:
        for opcode,count in row['instructions'].items():instructions[opcode]+=count*row['cardinality']/math.prod(grid)
    result['inferred_dynamic_instructions_per_CTA']=dict(instructions)
    result['conditional_controls']=[item for row in reports for item in row['conditional_controls']]
    for kind in ('register_reduction_frontiers', 'operand_frontiers', 'read_line_bursts', 'local_read_returns', 'loop_entry_layouts'):
        proofs = [dict(site, domain_point=row['domain_point']) for row in reports for site in row.get(kind, ())]
        if proofs:
            result[kind] = proofs
    result['implicit_lds_publication']=[dict(site, domain_point=row['domain_point'])
        for row in reports for site in row.get('implicit_lds_publication', ())]
    result['projected_pressure']=[row['projected_pressure'] for row in reports if 'projected_pressure' in row]
    result['control_cost_contract']='feasible-path upper envelope' if result['conditional_controls'] else 'statically bound control'
    if evidence_enabled():
        result['facts'] = reports
    return result
