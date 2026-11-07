"""Single-candidate TTGIR inference; no layout-pair comparator."""

from contextlib import contextmanager
from collections import defaultdict

from dataclasses import dataclass, field, asdict

from pathlib import Path

from types import SimpleNamespace

import hashlib

import json

import math

import re

from .model import TTGIRBaseModel, Region as CostRegion

from .safety import provenance_sha256, allowed_path, load_json, sha256, InputError

from .ttgir_ir import read_program, known, SSAValueBinding

from .ttgir_hardware import HardwareInference, Plan, ALIASES, CONTROL

from .ttgir_packets import RegisterPacketScheduler

from .ttgir_atomic_contracts import ttgir_calibration,resource_capacity

from .ttgir_dependency_paths import merge_paths, delay_paths, path_depth

from .ttgir_issue_scope import ensure_scope, merge_work, issue_capacity, service_bounds, work_rows

from .ttgir_value_paths import load_contract
from ...execution import evidence_enabled
from ...decision_facts import DecisionFacts


def decision_geometry(row):
    return bool(row.get('backend_choice') or row.get('analysis_approximation') or row.get('runtime_mask_estimate'))

@dataclass
class Schedule:
    critical: float = 0.
    demand: dict = field(default_factory=dict)
    ready: dict = field(default_factory=dict)
    seed_ready: dict = field(default_factory=dict)
    seed_paths: dict = field(default_factory=dict)
    lookups: list = field(default_factory=list)
    geometry: list = field(default_factory=list)
    decisions: DecisionFacts = field(default_factory=DecisionFacts)
    unknown: dict = field(default_factory=dict)
    loops: list = field(default_factory=list)
    issue_clock: dict = field(default_factory=dict)
    wave_clock: dict = field(default_factory=dict)
    wave_demand: dict = field(default_factory=dict)
    wave_unknown_peak: dict = field(default_factory=dict)
    memory_store: dict = field(default_factory=dict)
    memory_visible: dict = field(default_factory=dict)
    memory_fence_ready: dict = field(default_factory=dict)
    memory_store_atomic: dict = field(default_factory=dict)
    memory_store_paths: dict = field(default_factory=dict)
    control_ready: float = 0.

    def accumulate(self,other,multiplier=1):
        for key,value in other.demand.items(): self.demand[key] = self.demand.get(key,0.)+value*multiplier
        merge_work(self.wave_demand,other.wave_demand,multiplier)
        merge_work(self.wave_unknown_peak,other.wave_unknown_peak,alternative=True)
        for key,value in other.unknown.items(): self.unknown[key] = self.unknown.get(key,0.)+value*multiplier
        if evidence_enabled():
            for lookup in other.lookups:
                lookup = dict(lookup); lookup['executions'] = lookup.get('executions',1)*multiplier; self.lookups.append(lookup)
            self.geometry += other.geometry
        else:self.geometry.extend(row for row in other.geometry if decision_geometry(row))
        self.decisions.merge(other.decisions)
        self.loops += other.loops

class IRDependencyScheduler:
    def __init__(self,inference,component_scheduling=True):
        self.hw = inference; self.plan_cache = {}; self.component_scheduling = component_scheduling
        from .ttgir_finite_loops import TransferBudget
        self.transfer_budget=TransferBudget()

    def plan(self,op):
        if op.uid not in self.plan_cache: self.plan_cache[op.uid] = ensure_scope(self.hw,op,self.hw.plan(op))
        return self.plan_cache[op.uid]

    def schedule(self,region,initial=None,seeds=None,initial_state=None):
        if region is None: return Schedule()
        if len(region.blocks) > 1:
            return self.schedule_cfg(region,initial,seeds,initial_state)
        return self.schedule_linear(region,initial,seeds,initial_state)

    def execution_identity(self,op):
        epoch=self.hw.eval.evaluation_epoch
        return (op.uid,epoch) if epoch else op.uid

    @staticmethod
    def coarse_effect(op,plan):
        return (op.opcode.startswith('cf.') or bool(op.regions) or plan.unknown or
                plan.memory_base.startswith('shared:') or 'atomic' in op.opcode or
                any(value.typ.storage=='shared' for value in op.operands+op.results) or
                bool(plan.barriers) or bool(plan.scratch_bytes))

    def schedule_effect_segments(self,region,initial=None,seeds=None,initial_state=None):
        """Stream pure components around explicit memory/control islands.

        The island is still scheduled by the causal SSA/effect scheduler. No
        blanket drain or publication barrier is invented at segment cuts:
        resource clocks, SSA readiness, writer completion/version and origins
        cross the cut explicitly. Only the pure islands get packet scheduling.
        """
        chunks=[];pending=[]
        for op in region.operations:
            if self.coarse_effect(op,self.plan(op)):
                if pending:chunks.append((False,pending));pending=[]
                chunks.append((True,[op]))
            else:pending.append(op)
        if pending:chunks.append((False,pending))
        out=Schedule();state=initial_state;segments=[]
        for effect,operations in chunks:
            chunk=SimpleNamespace(operations=operations,arguments=region.arguments,
                                  blocks={'segment':operations})
            child=self.schedule_linear(chunk,initial,seeds,state)
            out.accumulate(child)
            out.critical=max(out.critical,child.critical)
            state=child
            if evidence_enabled():
                segments.append({'kind':'causal_effect_or_control' if effect else 'register_component_stream',
                                 'first_line':operations[0].source_line,'last_line':operations[-1].source_line,
                                 'operations':len(operations)})
        if state:
            for name in ('ready','seed_ready','seed_paths','issue_clock','wave_clock','memory_store',
                         'memory_visible','memory_fence_ready','memory_store_atomic','memory_store_paths','control_ready'):
                setattr(out,name,getattr(state,name))
        if evidence_enabled():
            out.geometry.append({'effect_aware_segments':segments,
                                 'rule':'Pure component islands; effect/control epochs retain original causal completion, publication and resource clocks; no extra segment drain.'})
        return out

    def schedule_linear(self,region,initial=None,seeds=None,initial_state=None):
        if self.component_scheduling:
            flags=[bool(self.coarse_effect(op,self.plan(op))) for op in region.operations]
            if any(flags) and not all(flags):
                return self.schedule_effect_segments(region,initial,seeds,initial_state)
        ready = dict(initial or {})
        paths = {}
        if initial_state:
            ready.update(initial_state.ready)
            paths={uid:dict(value) for uid,value in initial_state.seed_paths.items()}
            # Compatibility for explicitly supplied legacy scalar seed states.
            for uid,depth in initial_state.seed_ready.items():
                paths.setdefault(uid,{uid:depth})
        for uid in seeds or []:
            paths[uid]=merge_paths(paths.get(uid,{}),{uid:0.})
        seed={uid:path_depth(value) for uid,value in paths.items() if value}
        control_ready=getattr(initial_state,"control_ready",0.) if initial_state else 0.
        out = Schedule(ready=ready,seed_ready=seed,seed_paths=paths,control_ready=control_ready)
        def value_paths(value):
            return paths.get(value.uid,paths.get(value.initial.uid,{}) if value.initial else {})
        def set_paths(uid,value):
            if value:
                paths[uid]=dict(value);seed[uid]=path_depth(value)
            else:
                paths.pop(uid,None);seed.pop(uid,None)
        memory_store = dict(initial_state.memory_store) if initial_state else {}
        memory_visible = dict(initial_state.memory_visible) if initial_state else {}
        memory_fence_ready=dict(initial_state.memory_fence_ready) if initial_state else {}
        memory_store_atomic=dict(initial_state.memory_store_atomic) if initial_state else {}
        memory_store_paths={base:dict(value) for base,value in getattr(initial_state,"memory_store_paths",{}).items()} if initial_state else {}
        resource_clock = defaultdict(float,initial_state.issue_clock if initial_state else {})
        wave_clock = defaultdict(float,getattr(initial_state,"wave_clock",{}) if initial_state else {})
        for arg in region.arguments:
            ready.setdefault(arg.uid,ready.get(arg.initial.uid,0.) if arg.initial else 0.)
            if arg.initial:
                set_paths(arg.uid,merge_paths(paths.get(arg.uid,{}),value_paths(arg.initial)))
        def child_memory_state(origin,child_ready):
            return Schedule(ready=child_ready,
                seed_ready=dict(seed),seed_paths={uid:dict(value) for uid,value in paths.items()},
                memory_store={base:(max(0.,time-origin),uid) for base,(time,uid) in memory_store.items()},
                memory_visible=dict(memory_visible),
                memory_fence_ready={base:max(0.,time-origin) for base,time in memory_fence_ready.items()},
                memory_store_atomic=dict(memory_store_atomic),
                memory_store_paths={base:dict(value) for base,value in memory_store_paths.items()},
                control_ready=max(0.,control_ready-origin),
                issue_clock={family:max(0.,time-origin) for family,time in resource_clock.items()},
                wave_clock={key:max(0.,time-origin) for key,time in wave_clock.items()})
        def carry_memory_effects(child,origin,elapsed,repeat_shift=0.):
            # Structured regions share the same physical issue engines as the
            # surrounding block. Entering/leaving SCF does not reset capacity.
            # For a repeated body, translate its first-iteration issue clock to
            # the final iteration using the same recurrence/service interval.
            for family,time in child.issue_clock.items():
                # Imported idle engines are not re-issued by every iteration.
                # Preserve their original absolute clock; only a family with
                # actual child work receives the final-iteration translation.
                if child.demand.get(family,0.) > 0:
                    resource_clock[family]=max(resource_clock[family],origin+time+repeat_shift)
            for key,time in child.wave_clock.items():
                if child.wave_demand.get(key,0.) > 0:
                    wave_clock[key]=max(wave_clock[key],origin+time+repeat_shift)
            for base,(time,uid) in child.memory_store.items():
                old=memory_store.get(base)
                if old is None or old[1]!=uid:
                    memory_store[base]=(origin+elapsed,uid)
                    memory_store_atomic[base]=child.memory_store_atomic.get(base,False)
                    memory_store_paths[base]=delay_paths(child.memory_store_paths.get(base,{}),repeat_shift)
                if child.memory_visible.get(base)==uid:
                    memory_visible[base]=uid
                    memory_fence_ready[base]=origin+min(elapsed,child.memory_fence_ready.get(base,elapsed))
                else:memory_visible.pop(base,None)
        for op in region.operations:
            if op.opcode=='gpu.barrier':
                plan=self.plan(op)
                arrival=max([control_ready]+list(ready.values())+[time for time,_ in memory_store.values()]+list(resource_clock.values())+list(wave_clock.values()))
                finish=arrival+plan.latency
                out.critical=max(out.critical,finish);control_ready=finish
                for base,(_,version) in memory_store.items():
                    memory_visible[base]=version;memory_fence_ready[base]=finish
                if evidence_enabled():
                    out.lookups.extend({'ttgir_op':op.opcode,'ttgir_line':op.source_line,**row} for row in plan.lookups)
                    out.geometry.append({'explicit_workgroup_barrier':True,'ttgir_line':op.source_line,
                                         'publishes_current_shared_epochs':True})
                continue
            issue_operands,fallback_operands,can_read=load_contract(self.hw,op)
            arrivals = [ready.get(v.uid,ready.get(v.initial.uid,0.) if v.initial else 0.) for v in issue_operands]
            arrival = max([control_ready]+arrivals)
            fallback_ready=max([ready.get(v.uid,ready.get(v.initial.uid,0.) if v.initial else 0.) for v in fallback_operands] or [0.])
            fallback_paths=merge_paths(*(value_paths(value) for value in fallback_operands))
            input_paths=merge_paths(*(value_paths(value) for value in issue_operands))
            if op.opcode in ('scf.for','scf.while'):
                from .ttgir_finite_loops import classify_loop
                count,evidence = self.hw.eval.loop_count(op)
                if evidence.get('runtime_estimate'):
                    out.decisions.add({'kind':'runtime-data loop bound',**evidence},op.source_line)
                unresolved_count=count is None
                if count == 0 and op.opcode == 'scf.for':
                    # SCF yields the init arguments without entering a
                    # zero-trip body; no primitive or nested gap is executed.
                    for value,arg in zip(op.results,op.loop_arguments):
                        source=arg.initial
                        ready[value.uid]=ready.get(source.uid,0.) if source else arrival
                        set_paths(value.uid,value_paths(source) if source else {})
                    out.critical=max(out.critical,arrival)
                    out.loops.append({'op':op.opcode,'ttgir_line':op.source_line,'trip_count':0,
                        'bound_evidence':evidence,'first_iteration_tail':0.,'carried_recurrence':0.,
                        'iteration_resource_service':0.,'rule':'Zero-trip SCF loop forwards its init arguments; body not executed.'})
                    continue
                if count is not None and op.opcode=='scf.for' and count>0:
                    from .ttgir_finite_loops import classify_loop,exact_for_transfer
                    classification=classify_loop(self,op)
                    if classification['needs_transfer']:
                        incoming=Schedule(ready=dict(ready),seed_ready=dict(seed),seed_paths={uid:dict(value) for uid,value in paths.items()},
                                          issue_clock=dict(resource_clock),wave_clock=dict(wave_clock),
                                          memory_store=dict(memory_store),memory_store_atomic=dict(memory_store_atomic),
                                          memory_visible=dict(memory_visible),memory_fence_ready=dict(memory_fence_ready),
                                          memory_store_paths={base:dict(value) for base,value in memory_store_paths.items()},control_ready=arrival)
                        transfer,gap=exact_for_transfer(self,op,count,incoming,arrival,self.transfer_budget)
                        if transfer is not None:
                            child=transfer['schedule'];first=transfer['first_iteration']
                            out.accumulate(child)
                            resource_clock=defaultdict(float,child.issue_clock);wave_clock=defaultdict(float,child.wave_clock)
                            memory_store=dict(child.memory_store);memory_store_atomic=dict(child.memory_store_atomic)
                            memory_visible=dict(child.memory_visible);memory_fence_ready=dict(child.memory_fence_ready)
                            memory_store_paths={base:dict(value) for base,value in child.memory_store_paths.items()}
                            control_ready=max(control_ready,child.control_ready)
                            # New output bindings affect later address/mask/control
                            # evaluations, never compiler policies or emitted widths.
                            if transfer['result_bindings']:
                                self.hw.eval.bindings.update(transfer['result_bindings']);self.hw.eval.cache.clear()
                                self.plan_cache.clear()
                            for value in op.results:
                                ready[value.uid]=transfer['result_ready'][value.uid]
                                set_paths(value.uid,transfer['result_paths'][value.uid])
                            out.critical=max(out.critical,child.critical)
                            body=op.regions[0];yielded=next((x for x in reversed(body.operations) if x.opcode=='scf.yield'),None)
                            carry={v.uid for v in op.loop_arguments}|{v.uid for v in body.arguments}
                            recurrence=max([depth for value in yielded.operands for origin,depth in first.seed_paths.get(value.uid,{}).items() if origin in carry] or [0.]) if yielded else 0.
                            services=service_bounds(first.demand,first.wave_demand,first.wave_unknown_peak,self.hw.p.warps)
                            out.loops.append({'op':op.opcode,'ttgir_line':op.source_line,'trip_count':count,'bound_evidence':evidence,
                                              'first_iteration_tail':max(0.,first.critical-(0. if 'approximation' in transfer else arrival)),'carried_recurrence':recurrence,
                                              'iteration_resource_service':max(services.values(),default=0.),
                                              'iteration_service_by_resource':services,'wave_issue_work':work_rows(first.wave_demand),
                                              'finite_iteration_profiles':transfer['iteration_profiles'],
                                              'geometry_control_classification':classification['reason'],
                                              'geometry_sensitive_sites':classification['sites'],
                                              'exact_values_and_epochs_replayed':'approximation' not in transfer,
                                              **({'analysis_approximation':transfer['approximation']} if 'approximation' in transfer else {}),
                                              'timing_contract':'causal state transfer under the inferred scheduler; explicit phase summary when enabled',
                                              'rule':('First/interior/last phase summary with explicit recurrence/resource envelope and approximation evidence.' if 'approximation' in transfer else 'Known SSA induction and carried values are re-evaluated in every iteration; ready/issue/wave/memory completion/publication/origins cross the boundary, not first-iteration geometry times N.')})
                            continue
                        key='unqualified_finite_loop_transfer:'+self.hw.p.loop_semantic_key(op)+':'+gap
                        out.unknown[key]=out.unknown.get(key,0)+1
                body = op.regions[-1] if op.regions else None
                carry = [v.uid for v in op.loop_arguments]+[v.uid for v in (body.arguments if body else [])]
                child_initial = {uid:max(0.,time-arrival) for uid,time in ready.items()}
                child = self.schedule(body,initial=child_initial,seeds=carry,initial_state=child_memory_state(arrival,child_initial)) if body else Schedule()
                yields = next((o for o in reversed(body.operations) if o.opcode == 'scf.yield'),None) if body else None
                # Enclosing origins survive the child scope, but cannot be
                # mistaken for this inner loop's own carried recurrence.
                recurrence = max([depth for value in yields.operands
                    for origin,depth in child.seed_paths.get(value.uid,{}).items() if origin in carry] or [0.]) if yields else 0.
                services = service_bounds(child.demand,child.wave_demand,child.wave_unknown_peak,self.hw.p.warps)
                service = max(services.values(),default=0.)
                if count is None:
                    count = 1
                    # A one-iteration trace is diagnostic only. Unknown counts
                    # may cancel only for the same SSA loop contract AND the
                    # same inferred iteration costs. Counter equality or two
                    # lists containing None are not such a proof.
                    contract=self.hw.p.loop_semantic_key(op)
                    costs=(sorted(child.demand.items()),sorted(child.unknown.items()),child.critical,recurrence,service,sorted(child.wave_demand.items()),sorted(child.wave_unknown_peak.items()))
                    cost_key=hashlib.sha256(repr(costs).encode()).hexdigest()
                    key='uninstantiated_loop:'+op.opcode+':'+contract+':'+cost_key
                    out.unknown[key]=out.unknown.get(key,0)+1
                    evidence={**evidence,'loop_contract_sha256':contract,'iteration_cost_sha256':cost_key,
                              'cancellation_rule':'This is a diagnostic identity key only. Contextual gaps require complete-program equality or a universal symbolic/contextual interval certificate; a None bound is never runtime equality evidence.'}
                period=max(recurrence,service,child.control_ready)
                elapsed = child.critical+(count-1)*period if count else 0.
                out.accumulate(child,count)
                if count:carry_memory_effects(child,arrival,elapsed,max(0.,elapsed-child.critical))
                if count and child.control_ready:
                    control_ready=max(control_ready,arrival+child.control_ready+(count-1)*period)
                loop = {'op':op.opcode,'ttgir_line':op.source_line,'trip_count':None if unresolved_count else count,
                        'bound_evidence':evidence,'first_iteration_tail':child.critical,'carried_recurrence':recurrence,'iteration_resource_service':service,
                        'iteration_service_by_resource':services,'wave_issue_work':work_rows(child.wave_demand),'unassigned_operation_issue_peaks':child.wave_unknown_peak,
                        'issue_scope_rule':'max(CU resource service, logical-wave FIFO work, anonymous single-operation peak); idle waves cannot divide a real issue queue',
                        'carried_raw_paths':[{'body_argument':index,'yield_result':result_index,'dependent_cycles':child.seed_paths.get(value.uid,{}).get(uid)}
                            for index,uid in enumerate(dict.fromkeys(carry)) for result_index,value in enumerate(yields.operands if yields else [])
                            if uid in child.seed_paths.get(value.uid,{})],
                        'recurrence_evidence':'SSA RAW origins survive structured/packet scopes; only this loop body origins bound its recurrence. Enclosing captured origins are not inner recurrence.',
                        'geometry_control_invariance':classify_loop(self,op)['reason'] if count is not None and op.opcode=='scf.for' else 'unknown count: diagnostic one-iteration trace only',
                        'rule':'Stationary inferred envelope or explicit unqualified diagnostic: first tail + (trip_count-1)*max(RAW recurrence, service); not an exact native execution trace'}
                out.loops.append(loop)
                repeat_shift=max(0.,elapsed-child.critical)
                bound_paths=merge_paths(*(value_paths(value) for value in op.bounds))
                for index,value in enumerate(op.results):
                    ready[value.uid] = arrival+elapsed
                    yielded=yields.operands[index] if yields and index<len(yields.operands) else None
                    exported={origin:depth+repeat_shift for origin,depth in child.seed_paths.get(yielded.uid,{}).items() if origin not in carry} if yielded else {}
                    set_paths(value.uid,merge_paths(exported,delay_paths(bound_paths,elapsed)))
                out.critical = max(out.critical,arrival+elapsed)
                continue
            if op.opcode == 'scf.if':
                from .predicate_estimates import compile_literal
                condition = compile_literal(self.hw.eval,op.operands[0]) if op.operands else None
                child_initial = {uid:max(0.,time-arrival) for uid,time in ready.items()}
                children=op.regions if condition is None else op.regions[0:1] if condition else op.regions[1:2]
                from .runtime_estimates import runtime_dependent
                estimated_branch=(condition is None and op.operands and self.hw.eval.analysis_policy.get('runtime_data_estimates')
                                  and runtime_dependent(op.operands[0]))
                previous_control=getattr(self.hw,'runtime_data_control',False)
                self.hw.runtime_data_control=previous_control or bool(estimated_branch)
                try:
                    branches=[(child,self.schedule(child,initial=child_initial,initial_state=child_memory_state(arrival,child_initial))) for child in children]
                finally:self.hw.runtime_data_control=previous_control
                probability=self.hw.eval.analysis_policy.get('unknown_predicate_probability',0.5)
                alternatives=[state for _,state in branches]
                selected = Schedule()
                for branch_index,alternative in enumerate(alternatives):
                    weight=probability if branch_index==0 else 1.-probability
                    if estimated_branch:
                        selected.critical+=alternative.critical*weight
                        for family,value in alternative.demand.items():selected.demand[family]=selected.demand.get(family,0.)+value*weight
                        for key,value in alternative.unknown.items():selected.unknown[key]=selected.unknown.get(key,0.)+value*weight
                        merge_work(selected.wave_demand,alternative.wave_demand,weight)
                        merge_work(selected.wave_unknown_peak,alternative.wave_unknown_peak,weight)
                    else:
                        selected.critical = max(selected.critical,alternative.critical)
                        for family,value in alternative.demand.items(): selected.demand[family] = max(selected.demand.get(family,0.),value)
                        for key,value in alternative.unknown.items(): selected.unknown[key] = max(selected.unknown.get(key,0.),value)
                        merge_work(selected.wave_demand,alternative.wave_demand,alternative=True)
                        merge_work(selected.wave_unknown_peak,alternative.wave_unknown_peak,alternative=True)
                    selected.lookups += alternative.lookups; selected.geometry += alternative.geometry; selected.loops += alternative.loops
                    selected.decisions.merge(alternative.decisions)
                if estimated_branch:
                    assumption={'kind':'runtime-data branch probability','true_probability':probability,
                                'ttgir_line':op.source_line,'tensor_contents_observed':False}
                    selected.decisions.add(assumption)
                    if evidence_enabled():selected.geometry.append({'analysis_approximation':assumption})
                out.accumulate(selected)
                if alternatives:carry_memory_effects(self.merge_states(alternatives),arrival,selected.critical)
                if alternatives:control_ready=max(control_ready,arrival+max(state.control_ready for state in alternatives))
                for index,value in enumerate(op.results):
                    times=[];exported={}
                    for branch,state in branches:
                        yielded=next((o for o in reversed(branch.operations) if o.opcode=='scf.yield'),None)
                        source=yielded.operands[index] if yielded and index<len(yielded.operands) else None
                        time=state.ready.get(source.uid,0.) if source else state.critical
                        times.append(time)
                        exported=merge_paths(exported,state.seed_paths.get(source.uid,{}) if source else {},delay_paths(input_paths,time))
                    ready[value.uid]=arrival+max(times or [selected.critical])
                    set_paths(value.uid,exported)
                out.critical = max(out.critical,arrival+selected.critical)
                continue
            plan = self.plan(op);published_base=None;publication_latency=0.
            if plan.reads and can_read and plan.memory_base in memory_store:
                writer_time,writer_uid=memory_store[plan.memory_base]
                arrival = max(arrival,writer_time,memory_fence_ready.get(plan.memory_base,0.))
                input_paths=merge_paths(input_paths,memory_store_paths.get(plan.memory_base,{}))
                # A workgroup barrier publishes an LDS write epoch. It does
                # not need to be repeated before each independent read of the
                # same already-visible version. A fresh write invalidates it.
                # Atomic RMW ordering/completion is covered by the independently
                # calibrated atomic contract, not a CTA barrier per atomic.
                if plan.memory_base.startswith('shared:') and self.hw.p.warps > 1 and ('atomic' not in op.opcode or not memory_store_atomic.get(plan.memory_base,False)) and memory_visible.get(plan.memory_base)!=writer_uid:
                    barrier = self.hw.primitive('s_barrier','barrier')
                    published_base=plan.memory_base;publication_latency=barrier.latency
                    original_plan=plan
                    plan = Plan().add(barrier).add(original_plan)
                    plan.memory_base=original_plan.memory_base;plan.reads=original_plan.reads;plan.writes=original_plan.writes
                    memory_visible[published_base]=writer_uid
            # Per-wave issue availability is a distinct bound from other waves'
            # aggregate service occupancy. Never divide a real RAW chain by
            # resident waves. Different resource families can overlap.
            start = max([arrival]+[resource_clock[r] for r in plan.demand if plan.demand[r]]+[wave_clock[key] for key,work in plan.wave_demand.items() if work])
            finish = start+plan.latency
            if published_base:memory_fence_ready[published_base]=start+publication_latency
            for family,value in plan.demand.items():
                capacity = issue_capacity(plan,family,self.hw.p.warps)
                resource_clock[family] = start+value/capacity
                out.demand[family] = out.demand.get(family,0.)+value
            for key,work in plan.wave_demand.items():
                if work:wave_clock[key]=start+work
            merge_work(out.wave_demand,plan.wave_demand)
            merge_work(out.wave_unknown_peak,plan.wave_unknown_peak,alternative=True)
            result_finish=max(finish,fallback_ready)
            for value in op.results:
                ready[value.uid] = result_finish
                set_paths(value.uid,merge_paths(delay_paths(input_paths,plan.latency),fallback_paths))
            if plan.writes and plan.memory_base:
                memory_store[plan.memory_base] = (finish,self.execution_identity(op))
                memory_store_atomic[plan.memory_base]='atomic' in op.opcode
                memory_store_paths[plan.memory_base]=delay_paths(input_paths,plan.latency)
            out.critical = max(out.critical,result_finish)
            out.decisions.collect(plan.geometry,op.source_line)
            if evidence_enabled():
                out.lookups.extend({'ttgir_op':op.opcode,'ttgir_line':op.source_line,**item} for item in plan.lookups)
                out.geometry.extend({'ttgir_op':op.opcode,'ttgir_line':op.source_line,**item} for item in plan.geometry)
            else:
                out.geometry.extend({'ttgir_op':op.opcode,'ttgir_line':op.source_line,**item} for item in plan.geometry if decision_geometry(item))
            for key,value in plan.unknown.items(): out.unknown[key] = out.unknown.get(key,0.)+value
        # Straight SSA regions can stream independent register components.
        # Keep the coarse CFG/SCF machinery as boundary/control context, but
        # replace fictitious whole-tensor barriers inside a straight region.
        # Shared/atomic effects need explicit synchronization and stay on the
        # effect-aware path until their component memory SSA is expanded.
        if self.component_scheduling and not any(op.regions and op.opcode not in ('tt.reduce','tt.scan') or op.opcode.startswith('cf.') for op in region.operations):
            plans={op.uid:self.plan(op) for op in region.operations}
            has_shared_effect=any(self.coarse_effect(op,plans[op.uid]) for op in region.operations)
            if not has_shared_effect and not any(plan.unknown for plan in plans.values()):
                packet_initial=dict(initial or {})
                if initial_state:packet_initial.update(initial_state.ready)
                packet_clock=initial_state.issue_clock if initial_state else {}
                packets=RegisterPacketScheduler(self.hw).build(region,plans,packet_initial,seeds,issue_clock=packet_clock,
                    seed_paths=initial_state.seed_paths if initial_state else {},
                    wave_clock=getattr(initial_state,"wave_clock",{}) if initial_state else {},
                    memory_store=initial_state.memory_store if initial_state else {},
                    memory_store_paths=getattr(initial_state,"memory_store_paths",{}) if initial_state else {},
                    memory_fence_ready=initial_state.memory_fence_ready if initial_state else {},
                    execution_epoch=self.hw.eval.evaluation_epoch,control_ready=control_ready).run()
                resource_clock=defaultdict(float,packets.issue_clock)
                wave_clock=defaultdict(float,packets.wave_clock)
                out.wave_demand=dict(packets.wave_demand);out.wave_unknown_peak=dict(packets.wave_unknown_peak)
                out.critical=packets.critical
                memory_store=dict(packets.memory_store);memory_store_paths=dict(packets.memory_store_paths)
                for base,(_,writer_uid) in memory_store.items():
                    if memory_visible.get(base)!=writer_uid:memory_visible.pop(base,None)
                out.ready.update(packets.ready)
                for uid in packets.ready:set_paths(uid,packets.seed_paths.get(uid,{}))
                # Zero-copy aliases keep imported origins, with no new latency.
                for op in region.operations:
                    if op.results and not plans[op.uid].latency and not plans[op.uid].demand and op.operands:
                        for value in op.results:set_paths(value.uid,merge_paths(*(value_paths(v) for v in op.operands)))
                if evidence_enabled():out.geometry.append({'register_component_events':packets.event_count,'dependency_model':'TTGIR logical-component SSA events; zero-copy view coordinate mapping; resource issue versus RAW completion'})
        out.issue_clock = dict(resource_clock);out.wave_clock=dict(wave_clock); out.memory_store = memory_store;out.memory_visible=memory_visible;out.memory_fence_ready=memory_fence_ready;out.memory_store_atomic=memory_store_atomic;out.memory_store_paths=memory_store_paths
        out.control_ready=control_ready
        return out

    @staticmethod
    def merge_states(states):
        out = Schedule()
        for state in states:
            out.critical = max(out.critical,state.critical)
            out.control_ready=max(out.control_ready,state.control_ready)
            for attribute in ('demand','ready','seed_ready','issue_clock','wave_clock','wave_demand','wave_unknown_peak','unknown'):
                target = getattr(out,attribute)
                for key,value in getattr(state,attribute).items(): target[key] = max(target.get(key,0.),value)
            for uid,paths in state.seed_paths.items():
                out.seed_paths[uid]=merge_paths(out.seed_paths.get(uid,{}),paths)
            for key,value in state.memory_store.items():
                if key not in out.memory_store or value[0] > out.memory_store[key][0]:
                    out.memory_store[key] = value;out.memory_store_atomic[key]=state.memory_store_atomic.get(key,False)
                out.memory_store_paths[key]=merge_paths(out.memory_store_paths.get(key,{}),state.memory_store_paths.get(key,{}))
            out.lookups += state.lookups; out.geometry += state.geometry; out.loops += state.loops
            out.decisions.merge(state.decisions)
        # Visibility is a must-fact across alternative paths. A version is
        # visible at the join only if all incoming paths published that version.
        if states:
            common=set(states[0].memory_visible)
            for state in states[1:]:common.intersection_update(state.memory_visible)
            out.memory_visible={base:states[0].memory_visible[base] for base in common if all(state.memory_visible[base]==states[0].memory_visible[base] for state in states)}
        for base in out.memory_visible:
            out.memory_fence_ready[base]=max(state.memory_fence_ready.get(base,0.) for state in states)
        return out

    def schedule_cfg(self,region,initial=None,seeds=None,initial_state=None):
        """Schedule actual forward CFG alternatives, not printed block order.

        Known launch/shape predicates select one successor. An unknown branch
        joins path envelopes by max, never by adding mutually exclusive work.
        TTGIR memory/SSA readiness crosses block boundaries explicitly.
        """
        from .preflight import forward_cfg
        labels,successors,predecessors,reachable,ordered,remaining=forward_cfg(region,self.hw.eval)
        if remaining:
            # Unstructured recurrent control is not silently counted once.
            # Current SCF loops have explicit bound/recurrence handling above.
            gap = Schedule(unknown={'unmodeled_reachable_ttgir_cfg_cycle':1.})
            return gap
        states = {}; all_lookups = []; all_geometry = []; all_loops = []; all_decisions=DecisionFacts()
        for label in ordered:
            incoming = self.merge_states([states[parent] for parent in predecessors[label] if parent in states]) if predecessors[label] else initial_state
            block = SimpleNamespace(operations=region.blocks[label],arguments=region.arguments,blocks={label:region.blocks[label]})
            result = self.schedule_linear(block,initial,seeds,incoming)
            if incoming:
                for family,value in incoming.demand.items(): result.demand[family] = result.demand.get(family,0.)+value
                for key,value in incoming.unknown.items(): result.unknown[key] = result.unknown.get(key,0.)+value
                merge_work(result.wave_demand,incoming.wave_demand)
                merge_work(result.wave_unknown_peak,incoming.wave_unknown_peak,alternative=True)
                result.critical = max(result.critical,incoming.critical)
            states[label] = result
            all_lookups += result.lookups; all_geometry += result.geometry; all_loops += result.loops
            all_decisions.merge(result.decisions)
        terminals = [states[label] for label in ordered if not successors[label]]
        joined = self.merge_states(terminals or list(states.values()))
        joined.lookups = all_lookups; joined.geometry = all_geometry; joined.loops = all_loops
        joined.decisions=all_decisions
        if evidence_enabled():
            joined.geometry.append({'ttgir_cfg_blocks':len(labels),'reachable_blocks':ordered,'discarded_unreachable_blocks':[label for label in labels if label not in reachable],
                                    'proof':'TTGIR conditional branches and bound instance/caller expressions; unknown successors use a path maximum'})
        return joined

class TTGIRModel(TTGIRBaseModel):

    VERSION = 'ttgir-request-facts-and-reuse-v45'

    def __init__(self,calibration,backend_scenario='separate_dpp',assess_backend=True):
        super().__init__(ttgir_calibration(calibration)); self.program_cache = {};self.resource_cache={}
        self.backend_scenario=backend_scenario;self.assess_backend=assess_backend
        self.expression_families = {}
        self.logical_families = {}

    @contextmanager
    def analysis_scope(self):
        """Share mechanism facts within one candidate's backend assessments.

        The scope is discarded on success, failure AND cancellation. It never
        precomputes a candidate, copies final scores or survives a new query.
        """
        previous = getattr(self, 'analysis_facts', None)
        self.analysis_facts = {}
        try:
            yield
        finally:
            self.analysis_facts = previous

    def program(self,record):
        # No backend hash or cached native prediction participates in this key.
        key = repr((record.get('ttgir'),record.get('ttgir_stages')))
        if key not in self.program_cache:
            program = read_program(record)
            from .expression_reuse import expression_key, ExpressionFacts, acyclic_fact_graph
            family_key = expression_key(program)
            family = self.expression_families.get(family_key)
            if family is None:
                if len(self.expression_families) >= 8:
                    self.expression_families.pop(next(iter(self.expression_families)))
                family = ExpressionFacts(family_key)
                self.expression_families[family_key] = family
            program.expression_facts = family if acyclic_fact_graph(program) else None
            self.program_cache[key] = program
        self.program_cache[key].analysis_policy=getattr(self,'analysis_policy',{})
        from .runtime_estimates import prepare_dependencies
        from .expression_reuse import logical_fact_key,LogicalFacts
        program=self.program_cache[key]
        prepare_dependencies(program)
        if not hasattr(program,'logical_fact_identity'):program.logical_fact_identity=logical_fact_key(program)
        logical_key=(program.logical_fact_identity,repr(program.analysis_policy))
        if logical_key not in self.logical_families:
            if len(self.logical_families)>=8:self.logical_families.pop(next(iter(self.logical_families)))
            self.logical_families[logical_key]=LogicalFacts()
        program.logical_facts=self.logical_families[logical_key]
        return self.program_cache[key]

    def kernel(self,record,instance):
        program = self.program(record);key=repr((record.get('ttgir'),record.get('ttgir_stages')))
        # The typed-liveness/scratch estimate uses only compile-visible SSA and
        # layout facts. Runtime sizes, pids and the discrete DPP fusion witness
        # do not enter this resource estimate, so repeated instances can share
        # the same proof instead of redoing it at every domain representative.
        if key not in self.resource_cache:
            self.resource_cache[key]=HardwareInference(program,self.cal).resources()
        resources=json.loads(json.dumps(self.resource_cache[key]))
        return program,SimpleNamespace(resources=resources,metadata={},hashes=program.hashes,paths={})

    def check_caller(self, spec, instance):
        caller_path = spec.get('upper_ir')
        records = spec.get('kernels', [])
        count = len(records)
        if not caller_path:
            return 'Missing genuine caller IR.'
        try:
            ir = load_json(caller_path)
            dialect = ir.get('dialect')
            if dialect not in ('symbolic_python_caller.v1', 'host_ast_ssa.v1'):
                return 'Unsupported caller IR dialect.'
            if ir.get('handwritten_callgraph') is not False:
                return 'Caller graph must be automatically produced.'
            if dialect == 'symbolic_python_caller.v1' and (ir.get('gpu_body_execution') is not False or ir.get('tensor_values_available') is not False):
                return 'Caller must be shape-only compilation, not runtime tensor observation.'
            if provenance_sha256(ir['source'], ir.get('source_sha256')) != ir.get('source_sha256'):
                return 'Caller source hash changed.'
            if provenance_sha256(ir['producer'], ir.get('frontend_sha256', ir.get('producer_sha256'))) != ir.get('frontend_sha256', ir.get('producer_sha256')):
                return 'Caller producer hash changed.'
            for dep in ir.get('dependency_sources', []) + ir.get('automatic_module_bindings', []):
                if provenance_sha256(dep['source'], dep.get('source_sha256')) != dep.get('source_sha256'):
                    return 'Caller dependency changed.'
            if ir.get('source_projection_proof'):
                for key, value in ir.get('bindings', {}).items():
                    if instance.get('sizes', {}).get(key) != value:
                        return 'Source caller specialization differs from case dimensions.'
                if ir.get('runtime_grid_supplied') is not False:
                    return 'Runtime grid injection is not a source projection.'
            ops = ir['operations']
            launches = [ops[i] for i in ir['launches']] if dialect == 'symbolic_python_caller.v1' else [{op['result']: op for op in ops}[i] for i in ir['launches']]
            if len(launches) != count:
                return 'Caller/kernel stage coverage differs.'
            if any((launch.get('control_conditions') for launch in launches)):
                return 'Caller control requires source specialization.'
            mapping = {}
            alias = ir.get('native_callable_aliases')
            if alias:
                if provenance_sha256(alias['source'], alias.get('source_sha256')) != alias.get('source_sha256') or provenance_sha256(alias['resolver'], alias.get('resolver_sha256')) != alias.get('resolver_sha256'):
                    return 'Source callable alias proof changed.'
                mapping = alias['aliases']
            for record, launch in zip(records, launches):
                name = self.program(record).symbol
                symbol = launch['kernel_symbol']
                linked = name == symbol or name.startswith(symbol + '_') or any(((name == fn or name.startswith(fn + '_')) and symbol in originals for fn, originals in mapping.items()))
                if not linked:
                    return 'Caller/TTGIR symbol identity is not established.'
                proof = launch.get('argument_formals_provenance')
                if proof and provenance_sha256(proof['source'], proof.get('source_sha256')) != proof.get('source_sha256'):
                    return 'Frontend argument signature source changed.'
            projection = ir.get('automatic_scope_projection', {})
            effects = [op for op in ops if op.get('op') == 'host.opaque_gpu_effect']
            for effect in effects:
                if provenance_sha256(effect['source'], effect.get('source_sha256')) != effect.get('source_sha256'):
                    return 'Source-opaque effect source changed.'
            if effects and (not projection.get('serial_default_stream_required')):
                return 'Common opaque cancellation needs serial source ordering.'
            omitted = projection.get('omitted_ttgir_stages', [])
            if projection.get('omitted_native_stages') and (not omitted):
                return 'Common stage proof must be projected to TTGIR, not native metadata.'
            for proof in omitted:
                if sha256(proof['ttgir']) != proof['ttgir_sha256']:
                    return 'Common TTGIR stage changed.'
        except (KeyError, ValueError, OSError, TypeError) as exc:
            return 'Invalid caller IR: ' + str(exc)
        return None

    def caller_instance(self,record,instance,launch):
        derived = json.loads(json.dumps(instance)); program = self.program(record)
        formals = launch.get('argument_formals')
        if formals:
            supplied = dict(zip(formals,enumerate(launch.get('arguments',[]))))
        else:
            # Standalone frontends can attach actual runtime formals directly
            # to caller IR; a missing adapter is not a license to read LLVM ABI.
            supplied = {v.name.lstrip('%'):(i,x) for i,(v,x) in enumerate(zip(program.arguments,launch.get('arguments',[])))}
        for formal in program.arguments:
            name = formal.name.lstrip('%'); entry = supplied.get(name)
            if entry is None: continue
            index,value = entry
            if isinstance(value,dict) and 'shape' in value:
                derived.setdefault('tensor_shapes',{})[name] = {'shape':value['shape'],'source':'verified automatic caller argument shape'}
            elif isinstance(value,(int,float)) and not isinstance(value,bool):
                proof = launch.get('argument_derivations',{}).get(str(index))
                if 'stride' not in name or isinstance(proof,dict) and proof.get('derivation') in ('source allocator','source view/slice propagation','source entry assert contiguity contract'):
                    derived.setdefault('sizes',{})[name] = value
                    if 'stride' in name: derived.setdefault('provenance',{}).setdefault('strides_derived_from_verified_source_ir',{})[name] = proof
        return derived

    def regions(self,program,instance,context):
        if context.grid_shape and math.prod(context.grid_shape) == 0: return None,[]
        domain = context.grid_shape or (1,); grid = max(1,int(math.prod(domain)))
        points = [(0,1.)] if grid == 1 else [(0,1./grid),(grid-1,1./grid)]+([(grid//2,(grid-2.)/grid)] if grid > 2 else [])
        def coords(flat):
            dims = tuple(domain)+(1,)*(3-len(domain)); x = flat%dims[0]; flat //= dims[0]; y = flat%dims[1]; flat //= dims[1]; return x,y,flat%dims[2]
        schedules = []; symbolic_profiles = []; symbolic_schedulers = []
        for point,weight in points:
            hw = HardwareInference(program,self.cal,instance,coords(point),domain,backend_scenario=self.backend_scenario)
            hw.eval.tensor_shapes=instance.get('tensor_shapes',{})
            from .expression_reuse import acyclic_fact_graph
            scope = getattr(self, 'analysis_facts', None)
            hw.analysis_facts = scope if acyclic_fact_graph(program) else None
            hw.mechanism_facts=scope
            if scope is not None:
                from .runtime_facts import RuntimeFacts
                hw.runtime_facts = scope.setdefault(('runtime', id(program)), RuntimeFacts(share_witnesses=any(op.opcode=='tt.reduce' for op in program.operations)))
                hw.eval.runtime_facts = hw.runtime_facts
            scheduler = IRDependencyScheduler(hw)
            schedule = scheduler.schedule(program.root)
            if hw.eval.runtime_value_approximations:
                assumption={'kind':'runtime-data structural address/value abstraction',
                    'operations':sorted(hw.eval.runtime_value_approximations),
                    'coordinate_dependence_preserved':True,'compile_proven_integer_values_preserved':True,
                    'tensor_contents_observed':False}
                schedule.decisions.add(assumption)
                if evidence_enabled():schedule.geometry.append({'analysis_approximation':assumption})
            profile = None
            if any(key.startswith('uninstantiated_loop:') for key in schedule.unknown):
                from .ttgir_symbolic_loops import build_profile
                profile = build_profile(scheduler)
            schedules.append((schedule,weight,point))
            symbolic_profiles.append(profile)
            if profile is not None: symbolic_schedulers.append((scheduler,weight))
        demand = defaultdict(float); unknown = defaultdict(float); critical = 0.; lookups = []; geometry = []
        for schedule,weight,point in schedules:
            critical += schedule.critical*weight
            for key,value in schedule.demand.items(): demand[key] += value*weight
            for key,value in schedule.unknown.items(): unknown[key] += value*weight
            # Each representative keeps its weight. Raw primitive rows must not
            # be mistaken for unweighted additional operator measurements.
            if evidence_enabled():
                lookups.extend({'program_domain_point':point,'domain_weight':weight,**item} for item in schedule.lookups)
                geometry.extend({'program_domain_point':point,'domain_weight':weight,**item} for item in schedule.geometry)
            else:
                # DPP eligibility is a decision fact, not optional diagnostics.
                geometry.extend(item for item in schedule.geometry if item.get('backend_choice') or item.get('analysis_approximation') or item.get('runtime_mask_estimate'))
        scope=getattr(self,'analysis_facts',None)
        semantic_key=scope.get(('semantic-key',id(program))) if scope is not None else None
        if semantic_key is None:
            semantic_key=program.semantic_key()
            if scope is not None:scope['semantic-key',id(program)]=semantic_key
        fingerprint = hashlib.sha256(repr((semantic_key,dict(demand))).encode()).hexdigest()
        region = CostRegion(fingerprint,{},dict(demand),critical,0.,dict(unknown),lookups,geometry,program.warnings)
        region.decision_facts=DecisionFacts()
        for schedule,_,_ in schedules:region.decision_facts.merge(schedule.decisions)
        region.symbolic_schedulers = symbolic_schedulers
        region.symbolic_profiles = [(profile, weight) for profile, (_, weight, _) in zip(symbolic_profiles, schedules) if profile is not None]
        traces = [{'program_domain_point':point,'domain_weight':weight,'ttgir_dependency_tail':s.critical,'resource_demand':s.demand,'loops':s.loops,
                   **({'symbolic_loop_profile': profile.as_dict()} if profile is not None else {})}
                  for (s,weight,point),profile in zip(schedules,symbolic_profiles)]
        return region,traces
