"""Bounded representative SSA transfers with explicit approximation evidence.

Only enabled by runtime_analysis. Integer/pointer carried addressing must have
an affine update. Floating carried values cannot control geometry. Affine predicate transitions and address residues define exact class sizes.
Unsupported partitions retain a mechanism gap; there is no sample tolerance.
"""
from .ttgir_ir import known
from .ttgir_dependency_paths import delay_paths,merge_paths,path_depth
from .ttgir_issue_scope import service_bounds


def _step(evaluator,arg,value):
    if value.uid==arg.uid:return 0
    op=value.producer
    if not op or op.opcode not in ('arith.addi','arith.subi','tt.addptr') or len(op.operands)!=2:return None
    choices=[(op.operands[0],op.operands[1],-1 if op.opcode=='arith.subi' else 1)]
    if op.opcode=='arith.addi':choices.append((op.operands[1],op.operands[0],1))
    for source,delta,sign in choices:
        number=known(evaluator.evaluate(delta))
        if source.uid==arg.uid and type(number) is int:return sign*number
    return None


def sample_transfer(scheduler,loop,count,incoming,origin,bounds,classification):
    policy=getattr(scheduler.hw.eval,'analysis_policy',{})
    if not policy.get('sample_loop_geometry') or count<=1:return None
    diagnostics=getattr(scheduler.hw.p,'loop_summary_diagnostics',None)
    if diagnostics is None:diagnostics={};scheduler.hw.p.loop_summary_diagnostics=diagnostics
    entry=diagnostics.setdefault(loop.uid,{'line':loop.source_line,'decisions':{}})
    def decline(reason,details=None):
        entry['decisions'][reason]=entry['decisions'].get(reason,0)+1
        if details is not None:entry['last_details']=details
        return None
    from .ttgir_model import Schedule,IRDependencyScheduler
    from .ttgir_finite_loops import descendants,geometry_values,dependency_ids
    from .runtime_facts import AffineBinding
    body=loop.regions[0]
    yielded=next((op for op in reversed(body.operations) if op.opcode=='scf.yield'),None)
    if yielded is None and not loop.loop_arguments and not loop.results:
        from types import SimpleNamespace
        yielded=SimpleNamespace(operands=[])
    if yielded is None or len(yielded.operands)!=len(loop.loop_arguments):return decline('yield_arity')
    sensitive=set()
    if loop.loop_arguments:
        geometry_roots=[]
        for op in descendants(body):
            values=geometry_values(scheduler,op)
            if values:geometry_roots.extend(values)
        sensitive=dependency_ids(geometry_roots)
        if -1 in sensitive:return decline('unproven_shared_payload')
    initial_eval=scheduler.hw.eval.fork()
    initial_bindings={arg.uid:initial_eval.snapshot_binding(arg.initial) for arg in loop.loop_arguments}
    steps={}
    for arg,value in zip(loop.loop_arguments,yielded.operands):
        if arg.uid in sensitive:
            step=_step(initial_eval,arg,value)
            if step is None:return decline('non_affine_sensitive_carry')
            steps[arg.uid]=step
    from ..grid_domain import iteration_classes,DomainError
    try:classes=iteration_classes(scheduler.hw,loop,bounds,count,steps)
    except DomainError:return decline('unproved_iteration_partition')
    indices=[row['first'] for row in classes]
    profiles=[];samples=[];last_hw=None
    relative={uid:max(0.,value-origin) for uid,value in incoming.ready.items()}
    static={uid:plan for uid,plan in scheduler.plan_cache.items() if uid not in classification['sensitive_operations']}
    carry={v.uid for v in loop.loop_arguments}|{v.uid for v in body.arguments}
    for index in indices:
        bindings=dict(initial_bindings)
        for uid,step in steps.items():
            value=bindings[uid]
            if hasattr(value,'resolve'):
                bindings[uid]=AffineBinding(value,index*step) if index*step else value
            elif type(value) in (int,float):bindings[uid]=value+index*step
            else:return decline('non_numeric_initial_carry')
        bindings[loop.induction.uid]=bounds[0]+index*bounds[2]
        hw=scheduler.hw.runtime_context(bindings,scheduler.hw.eval.evaluation_epoch+((loop.uid,index),))
        child=IRDependencyScheduler(hw,component_scheduling=scheduler.component_scheduling)
        child.transfer_budget=scheduler.transfer_budget;child.plan_cache=dict(static)
        paths={uid:dict(value) for uid,value in incoming.seed_paths.items()}
        # Entry-only waits (an invariant tensor produced before this loop,
        # outstanding prefix issue, or initialization publication) are paid
        # once by the first frame. Replaying those absolute timestamps in the
        # interior/last frame manufactures a recurrence of the prefix.
        steady=index!=0
        ready={uid:0. if steady else time for uid,time in relative.items()};ready[loop.induction.uid]=0.
        for arg in loop.loop_arguments:
            ready[arg.uid]=0. if steady else relative.get(arg.initial.uid,0.) if arg.initial else 0.
            paths[arg.uid]=merge_paths(paths.get(arg.initial.uid,{}) if arg.initial else {},{arg.uid:0.})
        before=Schedule(ready=ready,seed_paths=paths,seed_ready={uid:path_depth(value) for uid,value in paths.items() if value},
            issue_clock={k:0. if steady else max(0.,v-origin) for k,v in incoming.issue_clock.items()},
            wave_clock={k:0. if steady else max(0.,v-origin) for k,v in incoming.wave_clock.items()},
            memory_store={k:(0. if steady else max(0.,v[0]-origin),v[1]) for k,v in incoming.memory_store.items()},
            memory_store_atomic=dict(incoming.memory_store_atomic),memory_visible=dict(incoming.memory_visible),
            memory_fence_ready={k:0. if steady else max(0.,v-origin) for k,v in incoming.memory_fence_ready.items()},
            memory_store_paths=dict(incoming.memory_store_paths),control_ready=0.)
        result=child.schedule(body,initial=ready,initial_state=before)
        if result.unknown:return decline('unpriced_sample',dict(result.unknown))
        services=service_bounds(result.demand,result.wave_demand,result.wave_unknown_peak,hw.p.warps)
        recurrence=max([depth for value in yielded.operands for uid,depth in result.seed_paths.get(value.uid,{}).items() if uid in carry] or [0.])
        profiles.append({'iteration':index,'induction':bindings[loop.induction.uid],'dependency_tail':result.critical,
                         'resource_demand':dict(result.demand),'service_by_resource':services,'carried_recurrence':recurrence,
                         'class_cardinality':classes[len(profiles)]['cardinality'],
                         'instruction_issue_tail':max(result.issue_clock.values(),default=0.)})
        samples.append(result);last_hw=hw
    # Every representative has a proved affine/congruence class and its exact
    # cardinality. Equal costs at a few samples are never an invariance proof.
    aggregate=Schedule();weights=[row['cardinality'] for row in classes]
    entry['decisions']['accepted']=entry['decisions'].get('accepted',0)+1
    for sample,weight in zip(samples,weights):aggregate.accumulate(sample,weight)
    peak_service=max([v for p in profiles for v in p['service_by_resource'].values()] or [0.])
    recurrence=max(p['carried_recurrence'] for p in profiles)
    publication_step=max(sample.control_ready for sample in samples[1:])
    written=set();read_before_write=set()
    for operation in descendants(body):
        plan=child.plan_cache.get(operation.uid)
        if plan is None or not plan.memory_base:continue
        if plan.reads and not plan.writes and plan.memory_base not in written:read_before_write.add(plan.memory_base)
        if plan.writes:written.add(plan.memory_base)
    memory_step=max([samples[-1].memory_store[base][0] for base in written&read_before_write if base in samples[-1].memory_store] or [0.])
    periods=[max(profile['carried_recurrence'],max(profile['service_by_resource'].values(),default=0.),
                 profile['instruction_issue_tail'],sample.control_ready,memory_step)
             for profile,sample in zip(profiles,samples)]
    # A wave must issue the complete body before its backedge. This is separate
    # from SSA-carried RAW recurrence and never presumes cross-iteration software
    # pipelining. Count prefix periods analytically for every residue class.
    elapsed=0.
    for row,profile in zip(classes,profiles):
        before=sum(max(0,min(other['cardinality'],(row['last']-other['first']+other['step']-1)//other['step']))*period
                   for other,period in zip(classes,periods))
        elapsed=max(elapsed,before+profile['dependency_tail'])
    aggregate.critical=origin+elapsed
    final_index=max(range(len(classes)),key=lambda i:classes[i]['last'])
    last=samples[final_index];shift=origin+elapsed-last.critical
    aggregate.ready=dict(incoming.ready)
    aggregate.ready.update({uid:value+shift for uid,value in last.ready.items() if uid not in incoming.ready})
    aggregate.seed_paths={uid:(dict(incoming.seed_paths[uid]) if uid in incoming.ready and uid in incoming.seed_paths
                              else delay_paths(value,max(0.,elapsed-last.critical))) for uid,value in last.seed_paths.items()}
    aggregate.seed_ready={uid:path_depth(value) for uid,value in aggregate.seed_paths.items() if value}
    aggregate.issue_clock={k:max(incoming.issue_clock.get(k,0.),v+shift) for k,v in last.issue_clock.items()}
    aggregate.wave_clock={k:max(incoming.wave_clock.get(k,0.),v+shift) for k,v in last.wave_clock.items()}
    aggregate.memory_store={k:(v[0]+shift,v[1]) for k,v in last.memory_store.items()}
    aggregate.memory_visible=dict(last.memory_visible);aggregate.memory_store_atomic=dict(last.memory_store_atomic)
    aggregate.memory_fence_ready={k:v+shift for k,v in last.memory_fence_ready.items()}
    aggregate.memory_store_paths={k:delay_paths(v,max(0.,elapsed-last.critical)) for k,v in last.memory_store_paths.items()}
    aggregate.control_ready=max(incoming.control_ready,last.control_ready+shift if last.control_ready else 0.)
    result_ready={value.uid:last.ready.get(source.uid,last.critical)+shift for value,source in zip(loop.results,yielded.operands)}
    result_paths={value.uid:{uid:depth for uid,depth in aggregate.seed_paths.get(source.uid,{}).items() if uid not in carry}
                  for value,source in zip(loop.results,yielded.operands)}
    evidence={'kind':'bounded_loop_phase_summary','representative_iterations':indices,'iteration_classes':classes,'trip_count':count,
              'rule':'proved affine/congruence classes with exact cardinalities and wave backedge issue order',
              'control_publication_recurrence':publication_step,
              'memory_read_before_write_recurrence':memory_step,
              'entry_waits_paid_once':True,
              'not_exact_dynamic_unroll':True}
    aggregate.decisions.add(evidence,loop.source_line)
    from ...execution import evidence_enabled
    if evidence_enabled():aggregate.geometry.append({'analysis_approximation':evidence})
    return {'schedule':aggregate,'result_bindings':{value.uid:last_hw.eval.snapshot_binding(source) for value,source in zip(loop.results,yielded.operands) if value.typ.pointer or value.typ.element.startswith('i')},
            'result_ready':result_ready,'result_paths':result_paths,'first_iteration':samples[0],
            'iteration_profiles':profiles,'classification':classification,'approximation':evidence}
