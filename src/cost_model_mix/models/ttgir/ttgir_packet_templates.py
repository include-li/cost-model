"""Immutable compile-visible packet topology with dynamic state rebinding.

This skips no coordinate obligations and no resource/RAW/memory execution.
The first build proves every coordinate dependency. Reuse requires the same
operation scope and exact prices/work/grouping. Execution reruns the ready
priority scheduler with current external SSA/clock/epoch state on every call.
"""
from copy import copy
from .ttgir_dependency_paths import merge_paths


def plan_key(plan):
    return (plan.latency,plan.component_latency,tuple(sorted(plan.demand.items())),
            tuple(sorted(plan.wave_demand.items())),tuple(sorted(plan.wave_unknown_peak.items())),
            tuple(sorted(plan.wave_coverage)),plan.reads,plan.writes,plan.memory_base,
            tuple((row.get('inferred_instructions_per_wave'),row.get('issued_waves'),
                   tuple(sorted(row.get('price',{}).items()))) for row in plan.lookups),
            tuple((g.get('register_group'),g.get('vector_elements')) for g in plan.geometry),
            tuple((p['register_group'],p['vector_elements'],plan_key(p['plan'])) for p in plan.issue_packets))


def template_key(hw,region,plans):
    if any(plan.unknown for plan in plans.values()):return None
    local=(hw.backend_scenario,tuple((op.uid,plan_key(plans[op.uid])) for op in region.operations))
    if not hw.eval.analysis_policy.get('runtime_data_estimates'):return local
    from .expression_reuse import memory_fact_key,physical_type_key
    keys=getattr(hw.p,'packet_ownership_keys',None)
    if keys is None:keys={};hw.p.packet_ownership_keys=keys
    arguments=getattr(region,'arguments',())
    segment=(tuple(op.uid for op in region.operations),tuple(v.uid for v in arguments))
    if segment not in keys:
        values={v.uid:v for op in region.operations for v in (*op.operands,*op.results)}
        values.update((v.uid,v) for v in arguments)
        keys[segment]=(memory_fact_key(hw.p),segment,hw.p.target,hw.p.wave_size,hw.p.warps,
            tuple((uid,physical_type_key(hw.p,value.typ)) for uid,value in sorted(values.items())))
    # Identical logical IR and actual ownership permit cross-candidate reuse.
    # Prices/work still bind the key; runtime readiness never does.
    return keys[segment],tuple(sorted(hw.eval.analysis_policy.items())),local


def save_template(engine,key):
    # Retain no runtime evaluator, incoming caches, RAW depths or memory times.
    events=[]
    for original in engine.events:
        event=copy(original);event.external_ready=0.;event.external_seed_paths={};event.seeded=False
        event.deps=frozenset(event.deps);event.external_refs=frozenset(event.external_refs)
        event.path_roots=frozenset(event.path_roots);event.memory_reads=frozenset(event.memory_reads)
        events.append(event)
    writers={base:identity[0] if engine.execution_epoch else identity for base,identity in engine.memory_write_operations.items()}
    template={'events':tuple(events),
        'ends':{uid:dict(outputs) for uid,outputs in engine.ends.items()},'aliases':{uid:op.uid for uid,op in engine.aliases.items()},
        'last_writes':{base:frozenset(ids) for base,ids in engine.last_writes.items()},'writer_operations':writers}
    engine.program.packet_template_cache[key]=template
    if engine.reuse_dependency_recipes and engine.hw.eval.analysis_policy.get('runtime_data_estimates'):
        from ...execution import packet_facts
        shared=packet_facts()
        if shared is not None:
            shared[key]=template;shared.move_to_end(key)
            while len(shared)>4096:shared.popitem(last=False)
    stats=getattr(engine.program,'packet_template_stats',None)
    if stats is None:stats={'builds':0,'restores':0};engine.program.packet_template_stats=stats
    stats['builds']+=1


def restore_template(engine,template):
    operations=getattr(engine.program,'packet_operation_ids',None)
    if operations is None:
        operations={op.uid:op for op in engine.program.operations};engine.program.packet_operation_ids=operations
    engine.ends=template['ends'];engine.aliases={uid:operations[op_uid] for uid,op_uid in template['aliases'].items()};engine.last_writes=template['last_writes']
    engine.memory_write_operations={base:(uid,engine.execution_epoch) if engine.execution_epoch else uid
                                    for base,uid in template['writer_operations'].items()}
    values=engine.program.values
    for original in template['events']:
        event=copy(original)
        times=[engine.initial.get(uid,engine.initial.get(initial,0.) if initial is not None else 0.) for uid,initial in event.external_refs]
        if event.guarded:times.append(engine.control_ready)
        paths=merge_paths(*(engine.external_paths(values[uid]) for uid in event.path_roots))
        for base in event.memory_reads:
            if base in engine.initial_memory_store:
                times.extend((engine.initial_memory_store[base][0],engine.initial_memory_fences.get(base,0.)))
                paths=merge_paths(paths,engine.initial_memory_paths.get(base,{}))
        event.external_ready=max(times,default=0.);event.external_seed_paths=paths;event.seeded=bool(paths)
        engine.events.append(event)
    stats=getattr(engine.program,'packet_template_stats',None)
    if stats is None:stats={'builds':0,'restores':0};engine.program.packet_template_stats=stats
    stats['restores']+=1
