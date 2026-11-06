"""Register-component SSA event scheduling without backend artifacts.

Each event consumes particular logical tensor components. Zero-copy views map
coordinates, rather than impose a fictitious whole-tensor completion barrier.
Resource issue intervals and true dependent latency remain distinct.
"""
from collections import defaultdict,OrderedDict
from dataclasses import dataclass,field
import heapq
import math
from .ttgir_hardware import ALIASES,CONTROL
from .ttgir_ir import known
from .ttgir_atomic_contracts import resource_capacity
from .ttgir_dependency_paths import merge_paths, delay_paths, path_depth
from .ttgir_issue_scope import ensure_scope, merge_work, issue_capacity, work_rows
from types import SimpleNamespace

MAX_DEPENDENCY_RECIPES=16384
MAX_DEPENDENCY_SCOPES=32768

@dataclass
class Event:
    uid:int
    operation:int
    deps:set=field(default_factory=set)
    demand:dict=field(default_factory=dict)
    latency:float=0.
    external_ready:float=0.
    seeded:bool=False
    external_seed_paths:dict=field(default_factory=dict)
    wave_demand:dict=field(default_factory=dict)
    wave_unknown_peak:dict=field(default_factory=dict)
    capacities:dict=field(default_factory=dict)
    external_refs:set=field(default_factory=set)
    path_roots:set=field(default_factory=set)
    memory_reads:set=field(default_factory=set)
    guarded:bool=True

@dataclass
class PacketResult:
    critical:float
    ready:dict
    seed_ready:dict
    demand:dict
    event_count:int
    trace:list
    issue_clock:dict=field(default_factory=dict)
    seed_paths:dict=field(default_factory=dict)
    wave_clock:dict=field(default_factory=dict)
    wave_demand:dict=field(default_factory=dict)
    wave_unknown_peak:dict=field(default_factory=dict)
    memory_store:dict=field(default_factory=dict)
    memory_store_paths:dict=field(default_factory=dict)

class RegisterPacketScheduler:
    def __init__(self,inference,use_templates=True):
        self.use_templates=use_templates;self.template_reused=False
        self.hw=inference;self.program=inference.p;self.events=[];self.ends={};self.aliases={};self.initial={};self.seed_values=set()
        self.external_seed={};self.resolved_cache={}
        from .expression_reuse import share_compile_analysis
        self.reuse_dependency_recipes=use_templates and share_compile_analysis(self.program)
        self.dependency_policy_key=tuple(sorted(getattr(self.program,'analysis_policy',{}).items()))

    def dependency_scope(self,description):
        """Intern a compact immutable topology token, never runtime state."""
        if not self.reuse_dependency_recipes:return None
        scopes=getattr(self.program,'coordinate_dependency_scopes',None)
        if scopes is None:scopes={};self.program.coordinate_dependency_scopes=scopes
        token=scopes.get(description)
        if token is not None:return token
        if len(scopes)>=MAX_DEPENDENCY_SCOPES:scopes.clear()
        # Tokens are never recycled, including after eviction. A live prefix
        # may still refer to an evicted parent token without colliding with a
        # different topology built later.
        token=getattr(self.program,'coordinate_dependency_next_scope',0)
        self.program.coordinate_dependency_next_scope=token+1
        scopes[description]=token
        return token

    def extend_dependency_scope(self,parent,kind,changes):
        if not self.reuse_dependency_recipes or not changes:return parent
        return self.dependency_scope(('prefix',parent,kind,changes))

    def new_event(self,operation,dependencies,demand,latency,external=0.,wave_demand=None,wave_unknown_peak=None,capacities=None):
        event=Event(len(self.events),operation,set(dependencies),dict(demand),float(latency),float(external),
                    wave_demand=dict(wave_demand or {}),wave_unknown_peak=dict(wave_unknown_peak or {}),capacities=dict(capacities or {}))
        self.events.append(event);return event.uid

    def coordinate_dependency_full(self,value,coordinate,warp=0,lane=0,seen=None):
        coordinate=tuple(coordinate);key=(value.uid,coordinate,warp,lane)
        if key in self.resolved_cache:return self.resolved_cache[key]
        seen=set() if seen is None else set(seen)
        if value.uid in seen:return set(),self.initial.get(value.uid,0.),{(value.uid,None)}
        seen.add(value.uid)
        if value.uid in self.aliases:
            op=self.aliases[value.uid];source=op.operands[0];c=coordinate
            if op.opcode in ('tt.splat','tt.broadcast'):
                c=tuple(0 if n==1 else i for i,n in zip(c,source.typ.shape)) if source.typ.shape else ()
            elif op.opcode=='tt.expand_dims':
                axis=op.attrs.get('axis',0);c=c[:axis]+c[axis+1:]
            elif op.opcode=='tt.reshape':
                flat=0
                for i,n in zip(c,value.typ.shape):flat=flat*n+i
                out=[]
                for n in reversed(source.typ.shape):out.append(flat%n);flat//=n
                c=tuple(reversed(out))
            elif op.opcode=='tt.trans':
                order=op.attrs.get('order',list(reversed(range(len(c)))));out=[0]*len(c)
                for i,dimension in enumerate(order):out[dimension]=c[i]
                c=tuple(out)
            elif op.opcode=='tt.join':
                source=op.operands[c[-1]];c=c[:-1]
            elif op.opcode=='tt.split':c=c+(value.result_index,)
            result=self.coordinate_dependency_full(source,c,warp,lane,seen)
        elif value.uid not in self.ends:
            result=(set(),self.initial.get(value.uid,self.initial.get(value.initial.uid,0.) if value.initial else 0.),{(value.uid,value.initial.uid if value.initial else None)})
        elif not value.typ.shape:
            result=(set(self.ends[value.uid].values()),0.,set())
        else:
            layout=self.hw.layout(value.typ)
            from .linear_layout import preferred_register_owner
            reg=preferred_register_owner(layout,coordinate,warp,lane)
            event=self.ends[value.uid].get(reg)
            if event is None:result=(set(self.ends[value.uid].values()),0.,set())
            else:result=({event},0.,set())
        self.resolved_cache[key]=result;return result

    def coordinate_dependency(self,value,coordinate,warp=0,lane=0,seen=None):
        parents,time,refs=self.coordinate_dependency_full(value,coordinate,warp,lane,seen)
        return parents,time

    def external_paths(self, value, seen=None):
        # Internal paid events carry their own paths; only zero-copy views and
        # external SSA/block arguments contribute an imported origin here.
        if value.uid in self.ends:
            return {}
        seen = set() if seen is None else set(seen)
        if value.uid in seen:
            return {}
        seen.add(value.uid)
        if value.uid in self.aliases:
            return merge_paths(*(self.external_paths(v, seen) for v in self.aliases[value.uid].operands))
        imported=self.input_seed_paths.get(value.uid,{})
        if value.initial:
            imported=merge_paths(imported,self.external_paths(value.initial, seen))
        return imported

    def required_operands(self,op,coordinate,phase='issue'):
        from .ttgir_value_paths import coordinate_operands
        return coordinate_operands(self.hw,op,coordinate,phase)

    def view_ownership_congruent(self, value, layout, typ):
        """Prove a zero-copy view preserves fixed lane/warp contributions.

        Accepted views are GF(2) affine coordinate maps. Equality on each lane
        and warp basis vector is therefore a complete proof, not sampling.
        Register ownership may differ and is still resolved exactly.
        """
        requested = value
        chain = []
        seen = set()
        while value.uid in self.aliases:
            if value.uid in seen: return False
            seen.add(value.uid); op = self.aliases[value.uid]
            if not op.operands or op.opcode == 'tt.join': return False
            if op.opcode == 'tt.reshape' and any(n & (n-1) for n in value.typ.shape+op.operands[0].typ.shape):
                return False
            chain.append((op, value)); value = op.operands[0]
        if value.uid not in self.ends or not value.typ.shape:
            return False
        source = self.hw.layout(value.typ)
        def transform(c):
            c = c if requested.typ.shape == typ.shape else () if not requested.typ.shape else (0,)*len(requested.typ.shape)
            for op, result in chain:
                parent = op.operands[0]
                if op.opcode in ('tt.splat','tt.broadcast'):
                    c = tuple(0 if n==1 else i for i,n in zip(c,parent.typ.shape)) if parent.typ.shape else ()
                elif op.opcode == 'tt.expand_dims':
                    axis=op.attrs.get('axis',0);c=c[:axis]+c[axis+1:]
                elif op.opcode == 'tt.reshape':
                    flat=0
                    for i,n in zip(c,result.typ.shape):flat=flat*n+i
                    out=[]
                    for n in reversed(parent.typ.shape):out.append(flat%n);flat//=n
                    c=tuple(reversed(out))
                elif op.opcode == 'tt.trans':
                    order=op.attrs.get('order',list(reversed(range(len(c)))));out=[0]*len(c)
                    for i,d in enumerate(order):out[d]=c[i]
                    c=tuple(out)
                elif op.opcode == 'tt.split':c=c+(result.result_index,)
                elif op.opcode != 'ttg.convert_layout':return None
            return c
        origin = transform(layout.apply())
        if origin is None or len(origin) != len(source.shape): return False
        for axis,bits in (('lane',6),('warp',max(0,self.program.warps.bit_length()-1))):
            for bit in range(bits):
                args={axis:1<<bit}; mapped=transform(layout.apply(**args))
                if mapped is None or tuple(a^b for a,b in zip(mapped,origin)) != source.apply(**args):
                    return False
        return True

    def direct_dependencies(self, op, registers, typ, phase):
        """Exact whole-owner union for direct SSA and uniform view paths.

        Equal ownership maps cancel the fixed lane/warp contribution in GF(2).
        The inverse register therefore does not vary with lane or warp. A view
        ending at an external/scalar endpoint likewise has no coordinate-
        dependent readiness. Everything else retains the exhaustive resolver.
        """
        if not typ.shape:
            return None
        operands = op.operands
        if op.opcode in ('arith.select','tt.load','hcug.buffer_load'):
            from .expression_reuse import coordinate_selection
            index = 0 if op.opcode=='arith.select' else 1 if op.opcode=='tt.load' else 2
            mask = operands[index] if len(operands)>index else None
            supported, selected = coordinate_selection(self.hw,mask)
            if not supported:return None
            if op.opcode=='arith.select':
                operands = [] if phase=='fallback' else operands if selected is None else [operands[1 if selected else 2]]
            elif phase=='fallback':
                operands = [] if selected==1 else operands[index+1:index+2]
            else:
                operands = [mask] if selected==0 else operands[:index]+([mask] if mask is not None else [])
        elif phase == 'fallback':
            return set(), 0., {}, set(), set()
        def uniform(value, seen=None):
            seen = set() if seen is None else set(seen)
            if value.uid in seen: return False
            seen.add(value.uid)
            if value.uid in self.aliases:
                alias = self.aliases[value.uid]
                return alias.opcode != 'tt.join' and bool(alias.operands) and uniform(alias.operands[0], seen)
            return value.uid not in self.ends or not value.typ.shape
        layout = self.hw.layout(typ)
        routes = []
        for value in operands:
            if value.typ.shape and value.typ.shape != typ.shape and value.uid in self.ends:
                routes.append((value, 'aggregate'))
            elif uniform(value):
                routes.append((value, 'uniform'))
            elif ((value.uid in self.ends and value.uid not in self.aliases
                   and value.typ.shape == typ.shape and self.hw.layout(value.typ) == layout)
                  or self.view_ownership_congruent(value, layout, typ)):
                routes.append((value, 'owned'))
            else:
                return None
        deps=set(); external=0.; imported={}; refs=set(); roots=set()
        for value, kind in routes:
            if kind == 'aggregate':
                deps.update(self.ends[value.uid].values()); continue
            coordinates = [layout.apply(r) for r in registers] if kind == 'owned' else [layout.apply(registers[0])]
            for coordinate in coordinates:
                c = coordinate if value.typ.shape == typ.shape else () if not value.typ.shape else (0,)*len(value.typ.shape)
                parent, time, inputs = self.coordinate_dependency_full(value, c)
                deps.update(parent); external=max(external,time); refs.update(inputs)
                if not parent:
                    roots.add(value.uid); imported=merge_paths(imported,self.external_paths(value))
        return deps, external, imported, refs, roots

    def dependencies(self,op,registers,typ,phase='issue',scope_token=None):
        # Compile a dependency RECIPE, not a priced schedule. Bind event IDs
        # only when their complete current endpoint/alias topology is equal.
        # External readiness, imported paths and loop/memory state are always
        # rebound below (and memory ordering is applied separately in build).
        cache=None;key=None;stats=None
        reuse_recipe=self.reuse_dependency_recipes
        if reuse_recipe:
            cache=getattr(self.program,'coordinate_dependency_recipes',None)
            if cache is None:cache=OrderedDict();self.program.coordinate_dependency_recipes=cache
            if scope_token is None:
                # Standalone callers may mutate endpoint maps themselves.
                # Only build() supplies a certified incremental prefix.
                scope_token=self.dependency_scope(('snapshot',self.dependency_policy_key,
                    tuple((uid,tuple(outputs.items())) for uid,outputs in self.ends.items()),
                    tuple((uid,alias.uid) for uid,alias in self.aliases.items())))
            key=op.uid,tuple(registers),typ,phase,scope_token
            stats=getattr(self.program,'coordinate_dependency_stats',None)
            if stats is None:
                stats={'hits':0,'misses':0,'evictions':0};self.program.coordinate_dependency_stats=stats
        recipe=cache.get(key) if reuse_recipe else None
        if recipe is not None:
            cache.move_to_end(key);stats['hits']+=1
            deps, refs, roots = recipe
            external = max((self.initial.get(uid, self.initial.get(initial, 0.)
                           if initial is not None else 0.) for uid, initial in refs), default=0.)
            imported = merge_paths(*(self.external_paths(self.program.values[uid]) for uid in roots))
            self.last_dependency_refs = set(refs); self.last_dependency_roots = set(roots)
            return set(deps), external, imported
        if stats is not None:stats['misses']+=1
        deps=set();external=0.; imported={};refs=set();roots=set()

        direct = self.direct_dependencies(op, registers, typ, phase) if self.use_templates else None
        if direct is not None:
            deps, external, imported, refs, roots = direct
        else:
            if typ.shape:
                layout=self.hw.layout(typ)
                for register in registers:
                    for warp in range(self.program.warps):
                        for lane in range(64):
                            coordinate=layout.apply(register,lane,warp)
                            for value in self.required_operands(op,coordinate,phase):
                                if value.typ.shape and value.typ.shape!=typ.shape and value.uid in self.ends:
                                    # Aggregate matrix/reduction consumers depend
                                    # on the complete input coordinate domain, not
                                    # an invented input coordinate zero.
                                    deps.update(self.ends[value.uid].values());continue
                                c=coordinate if value.typ.shape==typ.shape else () if not value.typ.shape else (0,)*len(value.typ.shape)
                                parent,time,inputs=self.coordinate_dependency_full(value,c,warp,lane);deps.update(parent);external=max(external,time);refs.update(inputs)
                                if not parent:
                                    roots.add(value.uid);imported=merge_paths(imported,self.external_paths(value))
            else:
                for value in self.required_operands(op,(),phase):
                    if value.typ.shape and value.uid in self.ends:
                        deps.update(self.ends[value.uid].values());continue
                    parent,time,inputs=self.coordinate_dependency_full(value,());deps.update(parent);external=max(external,time);refs.update(inputs)
                    if not parent:
                        roots.add(value.uid);imported=merge_paths(imported,self.external_paths(value))
        self.last_dependency_refs=refs;self.last_dependency_roots=roots
        if reuse_recipe:
            cache[key] = (frozenset(deps), frozenset(refs), frozenset(roots))
            while len(cache)>MAX_DEPENDENCY_RECIPES:
                cache.popitem(last=False);stats['evictions']+=1
        return deps,external,imported

    def build(self,region,plans,initial=None,seeds=None,issue_clock=None,seed_paths=None,wave_clock=None,memory_store=None,memory_store_paths=None,memory_fence_ready=None,execution_epoch=(),control_ready=0.):
        self.execution_epoch=tuple(execution_epoch);self.control_ready=float(control_ready)
        self.initial_wave_clock=dict(wave_clock or {})
        self.initial_memory_store=dict(memory_store or {});self.initial_memory_paths=dict(memory_store_paths or {})
        self.initial_memory_fences=dict(memory_fence_ready or {})
        self.initial=dict(initial or {});self.seed_values=set(seeds or []);self.initial_issue_clock=dict(issue_clock or {})
        self.input_seed_paths={uid:dict(paths) for uid,paths in (seed_paths or {}).items()}
        for uid in self.seed_values:
            self.input_seed_paths[uid]=merge_paths(self.input_seed_paths.get(uid,{}),{uid:0.})
        last_writes={};self.last_writes=last_writes;self.memory_write_operations={}
        from .ttgir_packet_templates import template_key,restore_template,save_template
        template=None;key=None
        if self.use_templates:
            key=template_key(self.hw,region,plans)
            if key is not None:
                cache=getattr(self.program,'packet_template_cache',None)
                if cache is None:cache={};self.program.packet_template_cache=cache
                template=cache.get(key)
                if template is None and self.reuse_dependency_recipes and self.hw.eval.analysis_policy.get('runtime_data_estimates'):
                    from ...execution import packet_facts
                    shared=packet_facts()
                    if shared is not None:
                        template=shared.get(key)
                        if template is not None:
                            shared.move_to_end(key);cache[key]=template
                            stats=getattr(self.program,'packet_template_stats',None)
                            if stats is None:stats={'builds':0,'restores':0};self.program.packet_template_stats=stats
                            stats['cross_candidate_restores']=stats.get('cross_candidate_restores',0)+1
                if template is not None:
                    restore_template(self,template)
                    self.template_reused=True;return self
        dependency_scope=self.dependency_scope(('root',self.dependency_policy_key))
        for op in region.operations:
            plan=ensure_scope(self.hw,op,plans[op.uid])
            from .ttgir_value_paths import load_contract
            _,_,can_read=load_contract(self.hw,op)
            if (op.opcode in ALIASES or op.opcode=='ttg.convert_layout') and not plan.demand and not plan.latency and not plan.unknown:
                for value in op.results:self.aliases[value.uid]=op
                dependency_scope=self.extend_dependency_scope(dependency_scope,'aliases',tuple((v.uid,op.uid) for v in op.results))
                continue
            if op.opcode in CONTROL or op.opcode=='arith.constant':continue
            value=op.results[0] if op.results else None
            typ=value.typ if value else op.operands[0].typ if op.operands else None
            simple=(op.opcode.startswith(('arith.','math.')) or op.opcode in ('tt.fp_to_fp','tt.clampf','tt.addptr','tle.local_pointers','tt.make_range')) and value is not None
            memory=op.opcode in ('tt.load','tt.store','hcug.buffer_load','hcug.buffer_store')
            packet_groups=[]
            if simple and typ.shape:
                layout=self.hw.layout(typ);registers=[r for r in range(layout.extent('register')) if not any(r&(1<<bit) for bit in layout.free_bits('register'))]
                counts=[row['inferred_instructions_per_wave'] for row in plan.lookups if row['inferred_instructions_per_wave']>0]
                group_count=max(1,min(len(registers),int(min(counts)))) if counts else len(registers)
                if group_count==len(registers):packet_groups=[[register] for register in registers]
                else:
                    size=math.ceil(len(registers)/group_count);packet_groups=[registers[i:i+size] for i in range(0,len(registers),size)]
            elif memory and typ is not None and typ.shape and plan.geometry:
                packet_groups=[list(range(g.get('register_group',0),g.get('register_group',0)+g.get('vector_elements',1))) for g in plan.geometry if 'register_group' in g]
            if not packet_groups:packet_groups=[list(range(self.hw.layout(typ).extent('register'))) if typ is not None and typ.shape else [0]]
            count=len(packet_groups);out_events={};new_events=[]
            memory_parts={tuple(range(part['register_group'],part['register_group']+part['vector_elements'])):part['plan'] for part in plan.issue_packets}
            group_weights=[]
            if simple and typ.shape:
                layout=self.hw.layout(typ)
                for registers in packet_groups:
                    group_weights.append({wave:sum(any(self.hw.demand.needed(value,layout.apply(register,lane,wave)) for lane in range(64)) for register in registers)
                                          for wave in range(self.program.warps)})
            weight_total=sum(sum(weights.values()) for weights in group_weights)
            per_wave_total={wave:sum(weights[wave] for weights in group_weights) for wave in range(self.program.warps)}
            for group_index,registers in enumerate(packet_groups):
                deps,external,imported=self.dependencies(op,registers,typ,scope_token=dependency_scope) if typ is not None else (set(),0.,{})
                input_refs=set(self.last_dependency_refs) if typ is not None else set()
                path_roots=set(self.last_dependency_roots) if typ is not None else set()
                memory_reads=set()
                external=max(external,self.control_ready)
                if plan.reads and can_read and plan.memory_base in last_writes:
                    deps.update(last_writes[plan.memory_base])
                elif plan.reads and can_read:
                    memory_reads.add(plan.memory_base)
                    if plan.memory_base in self.initial_memory_store:
                        external=max(external,self.initial_memory_store[plan.memory_base][0],self.initial_memory_fences.get(plan.memory_base,0.))
                        imported=merge_paths(imported,self.initial_memory_paths.get(plan.memory_base,{}))
                part=memory_parts.get(tuple(registers)) if memory else None
                wave_work={key:quantity/count for key,quantity in plan.wave_demand.items()}
                peaks={key:quantity/count for key,quantity in plan.wave_unknown_peak.items()}
                demand={family:quantity/count for family,quantity in plan.demand.items()}
                if part is not None:
                    demand=dict(part.demand);wave_work=dict(part.wave_demand);peaks=dict(part.wave_unknown_peak)
                elif group_weights and weight_total:
                    weights=group_weights[group_index];group_total=sum(weights.values())
                    wave_work={(family,wave):quantity*weights[wave]/per_wave_total[wave] if per_wave_total[wave] else quantity/count
                               for (family,wave),quantity in plan.wave_demand.items()}
                    demand={family:sum(quantity for (key,_),quantity in wave_work.items() if key==family)
                            if any(key==family for key,_ in plan.wave_demand) else quantity*group_total/weight_total
                            for family,quantity in plan.demand.items()}
                    peaks={key:quantity/count for key,quantity in plan.wave_unknown_peak.items()}
                if part is not None:
                    latency=part.latency
                elif simple and count>1:
                    latency=plan.component_latency if plan.component_latency is not None else sum(row['price']['latency']*max(1.,row['inferred_instructions_per_wave']/count) for row in plan.lookups)
                elif memory and count>1:
                    family='LGKM' if plan.memory_base.startswith('shared:') else 'VMEM'
                    latency=max([row['price']['latency'] for row in plan.lookups if row['price']['resource']==family] or [plan.latency])
                else:latency=plan.latency
                scoped=SimpleNamespace(demand=demand,wave_coverage=(part.wave_coverage if part is not None else plan.wave_coverage),wave_demand=wave_work,wave_unknown_peak=peaks,lookups=part.lookups if part is not None else plan.lookups)
                capacities={family:issue_capacity(scoped,family,self.program.warps) for family in demand}
                event=self.new_event(op.uid,deps,demand,latency,external,wave_work,peaks,capacities)
                self.events[event].external_refs=input_refs;self.events[event].path_roots=path_roots;self.events[event].memory_reads=memory_reads
                self.events[event].external_seed_paths=imported
                self.events[event].seeded=bool(imported)
                new_events.append(event)
                endpoint=event
                if op.opcode in ('tt.load','hcug.buffer_load'):
                    fdeps,ftime,fpaths=self.dependencies(op,registers,typ,phase='fallback',scope_token=dependency_scope)
                    fallback_refs=set(self.last_dependency_refs);fallback_roots=set(self.last_dependency_roots)
                    if fdeps or ftime or fpaths or fallback_refs or fallback_roots:
                        # This is an SSA value-path join, not an extra priced
                        # machine instruction. The existing hardware Plan
                        # remains the explicit latency/issue estimate.
                        endpoint=self.new_event(op.uid,{event}|fdeps,{},0.,ftime)
                        self.events[endpoint].external_refs=fallback_refs;self.events[endpoint].path_roots=fallback_roots;self.events[endpoint].guarded=False
                        self.events[endpoint].external_seed_paths=fpaths
                        self.events[endpoint].seeded=bool(fpaths)
                for register in registers:out_events[register]=endpoint
            for result in op.results:self.ends[result.uid]=out_events
            dependency_scope=self.extend_dependency_scope(dependency_scope,'ends',tuple((v.uid,tuple(out_events.items())) for v in op.results))
            if plan.writes and plan.memory_base:
                last_writes[plan.memory_base]=set(new_events);self.memory_write_operations[plan.memory_base]=(op.uid,self.execution_epoch) if self.execution_epoch else op.uid
        if self.use_templates and key is not None:save_template(self,key)
        return self

    def run(self):
        pending={event.uid:len(event.deps) for event in self.events};children=defaultdict(list)
        for event in self.events:
            for parent in event.deps:children[parent].append(event.uid)
        finish={};seed_finish={};origin_finish={};clock=defaultdict(float,self.initial_issue_clock);queue=[];trace=[];demand=defaultdict(float)
        wave_clock=defaultdict(float,self.initial_wave_clock);wave_work={};peaks={}
        for event in self.events:
            if not pending[event.uid]:heapq.heappush(queue,(event.external_ready,event.uid))
        while queue:
            arrival,uid=heapq.heappop(queue);event=self.events[uid]
            start=max([arrival]+[clock[family] for family,quantity in event.demand.items() if quantity]+[wave_clock[key] for key,quantity in event.wave_demand.items() if quantity])
            # Reinsert delayed resource users so a different ready family can
            # overlap instead of being serialized by Python statement order.
            if queue and start>queue[0][0]:heapq.heappush(queue,(start,uid));continue
            finish[uid]=start+event.latency
            paths=merge_paths(event.external_seed_paths,*(origin_finish.get(parent,{}) for parent in event.deps))
            if paths:
                origin_finish[uid]=delay_paths(paths,event.latency)
                seed_finish[uid]=path_depth(origin_finish[uid])
            for family,quantity in event.demand.items():
                capacity=event.capacities.get(family,resource_capacity(family,self.program.warps))
                clock[family]=start+quantity/capacity;demand[family]+=quantity
            for key,quantity in event.wave_demand.items():
                if quantity:wave_clock[key]=start+quantity
            merge_work(wave_work,event.wave_demand)
            merge_work(peaks,event.wave_unknown_peak,alternative=True)
            trace.append({'event':uid,'operation':event.operation,'arrival':arrival,'start':start,'finish':finish[uid],
                          'wave_issue_work':work_rows(event.wave_demand)})
            for child in children[uid]:
                pending[child]-=1
                if not pending[child]:
                    e=self.events[child];time=max([e.external_ready]+[finish[parent] for parent in e.deps]);heapq.heappush(queue,(time,child))
        if len(finish)!=len(self.events):raise ValueError('Cyclic register-component dependency graph')
        ready={uid:max([finish[e] for e in endpoints.values()] or [self.initial.get(uid,0.)]) for uid,endpoints in self.ends.items()}
        seeded_ready={uid:max([seed_finish[event] for event in endpoints.values() if event in seed_finish] or [0.]) for uid,endpoints in self.ends.items() if any(event in seed_finish for event in endpoints.values())}
        result_paths={uid:merge_paths(*(origin_finish.get(event,{}) for event in endpoints.values())) for uid,endpoints in self.ends.items()}
        memory_store=dict(self.initial_memory_store);memory_paths=dict(self.initial_memory_paths)
        for base,events in self.last_writes.items():
            memory_store[base]=(max(finish[e] for e in events),self.memory_write_operations[base])
            memory_paths[base]=merge_paths(*(origin_finish.get(e,{}) for e in events))
        return PacketResult(max(finish.values() or [0.]),ready,seeded_ready,dict(demand),len(self.events),trace,dict(clock),result_paths,dict(wave_clock),wave_work,peaks,memory_store,memory_paths)
