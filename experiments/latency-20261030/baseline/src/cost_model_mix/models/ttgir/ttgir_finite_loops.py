"""Legal finite SCF value/geometry transfers, not first-iteration replication.

Known varying bounds/masks/addresses are instantiated from SSA induction and
carried values. Unknown trip counts are never guessed. Large unresolved transfer
complexity is an explicit gap, not a fabricated stationary geometry. Compiler
facts/vector choices remain compile-symbolic, independent of these bindings.
"""
from dataclasses import dataclass
from types import SimpleNamespace
from .ttgir_ir import known,SSAValueBinding
from .ttgir_issue_scope import service_bounds,work_rows
from .ttgir_dependency_paths import merge_paths,path_depth

# An analysis work budget, not a performance parameter. Exhaustion rejects a
# transfer certificate and keeps an unpriced gap; no iterations/cases are dropped.
FINITE_TRANSFER_BUDGET=4096


@dataclass
class TransferBudget:
    remaining: int = FINITE_TRANSFER_BUDGET


def descendants(region):
    for op in region.operations:
        yield op
        for child in op.regions:
            yield from descendants(child)


def dependency_ids(values):
    seen=set();stack=list(values)
    while stack:
        value=stack.pop()
        if value is None or value.uid in seen:continue
        seen.add(value.uid)
        if value.producer is not None:
            # Allocator descriptors encode a typed layout/base, not payload
            # values. Runtime write data does not change the address map.
            if not (value.typ.storage=="shared" and value.producer.opcode=="ttg.local_alloc"):
                stack.extend(value.producer.operands)
        if value.initial is not None:stack.append(value.initial)
    return seen


def geometry_values(scheduler,op):
    if op.opcode in ('tt.load','tt.store','tt.atomic_rmw','hcug.buffer_load','hcug.buffer_store','hcug.buffer_atomic_rmw'):
        _,pointer,mask,_,_=scheduler.hw._memory_spec(op)
        return [value for value in pointer if value is not None]+([mask] if mask is not None else [])
    if op.opcode=='ttg.local_alloc':return op.results
    if op.opcode=='ttg.local_load':return op.operands[:1]
    if op.opcode=='ttg.local_store':return op.operands[1:2]
    if op.opcode=='ttg.memdesc_index':return op.operands
    if op.opcode in ('scf.for','scf.while'):return op.bounds+op.operands
    if op.opcode in ('scf.if','cf.cond_br','scf.condition'):return op.operands[:1]
    return None


def classify_loop(scheduler,loop):
    """Sufficient geometry/control invariance, separate from inferred timing."""
    body=loop.regions[0] if loop.regions else None
    if body is None:return {'needs_transfer':True,'reason':'missing_loop_body','sensitive_operations':set()}
    roots={v.uid for v in loop.loop_arguments}
    if loop.induction:roots.add(loop.induction.uid)
    sites=[];sensitive=set();mutable=False
    for op in descendants(body):
        if op.opcode in ('tt.store','hcug.buffer_store','tt.atomic_rmw','hcug.buffer_atomic_rmw','ttg.local_store','ttg.local_alloc'):
            mutable=True
        values=geometry_values(scheduler,op)
        if values is None:continue
        if roots&dependency_ids(values):
            sites.append({'opcode':op.opcode,'line':op.source_line});sensitive.add(op.uid)
    # An integer/pointer result can expose a new address, mask or nested bound
    # after the loop; evaluate it rather than leave the initial value in scope.
    observable=any(v.typ.pointer or v.typ.element.startswith('i') for v in loop.results)
    # Loads have a fresh execution identity even at an identical address.
    # Propagate that taint to dependent memory/control planning as well.
    tainted=set(roots)
    for op in descendants(body):
        if op.induction is not None:tainted.add(op.induction.uid)
        tainted.update(v.uid for v in op.loop_arguments)
    for op in descendants(body):
        if op.opcode=='ttg.local_alloc':continue
        if op.opcode in ('tt.load','hcug.buffer_load','tt.atomic_rmw','hcug.buffer_atomic_rmw') or any(v.uid in tainted for v in op.operands):
            tainted.update(v.uid for v in op.results)
    for op in descendants(body):
        values=geometry_values(scheduler,op)
        if values is not None and any(v.uid in tainted for v in values):sensitive.add(op.uid)
    return {'needs_transfer':bool(sites or mutable or observable),
            'reason':'induction/carried-dependent geometry/control, mutable epochs or observable scalar/pointer result' if sites or mutable or observable else 'SSA proof: geometry/control invariant; existing stationary timing envelope retained, not claimed as exact unroll',
            'sites':sites,'sensitive_operations':sensitive}


def exact_for_transfer(scheduler,loop,count,incoming,origin,budget):
    """Iterate actual known SSA frames while preserving causal scheduler state."""
    from .ttgir_model import Schedule,IRDependencyScheduler
    body=loop.regions[0] if len(loop.regions)==1 else None
    if body is None or loop.induction is None or len(loop.bounds)!=3:
        return None,'unsupported_finite_for_structure'
    bounds=[known(scheduler.hw.eval.evaluate(v)) for v in loop.bounds]
    if not all(isinstance(v,int) and not isinstance(v,bool) for v in bounds) or bounds[2]<=0:
        return None,'finite_integer_induction_not_instantiated'
    if count>budget.remaining:return None,'finite_transfer_analysis_budget_exhausted'
    budget.remaining-=count
    classification=classify_loop(scheduler,loop)
    yields=next((op for op in reversed(body.operations) if op.opcode=='scf.yield'),None)
    if yields is None and not loop.loop_arguments and not loop.results:
        # Pinned SCF ForOp parsing inserts this zero-result terminator.
        yields=SimpleNamespace(operands=[])
    if yields is None or len(yields.operands)!=len(loop.loop_arguments) or len(loop.results)!=len(loop.loop_arguments):
        return None,'finite_carried_state_arity_unproved'
    aggregate=Schedule();state=incoming;initial_eval=scheduler.hw.eval.fork()
    carry_bindings={arg.uid:initial_eval.snapshot_binding(arg.initial) for arg in loop.loop_arguments}
    carry_ids={arg.uid for arg in loop.loop_arguments}|{arg.uid for arg in body.arguments}
    first=None;profiles=[];last_eval=None
    static_plans={uid:plan for uid,plan in scheduler.plan_cache.items() if uid not in classification["sensitive_operations"]}
    for iteration in range(count):
        induction=bounds[0]+iteration*bounds[2]
        bindings=dict(carry_bindings);bindings[loop.induction.uid]=induction
        epoch=scheduler.hw.eval.evaluation_epoch+((loop.uid,iteration),)
        hw=scheduler.hw.runtime_context(bindings,epoch)
        child=IRDependencyScheduler(hw,component_scheduling=scheduler.component_scheduling)
        child.transfer_budget=budget
        # Reuse only compile/static plans. Runtime-dependent memory, bounds
        # and control must be replanned in this iteration's exact value context.
        child.plan_cache=dict(static_plans)
        ready=dict(state.ready);paths={uid:dict(value) for uid,value in state.seed_paths.items()}
        ready[loop.induction.uid]=origin
        paths[loop.induction.uid]=dict(incoming.seed_paths.get(loop.bounds[0].uid,{}))
        for arg in loop.loop_arguments:
            if iteration==0:
                source=arg.initial;ready[arg.uid]=ready.get(source.uid,origin) if source else origin
                paths[arg.uid]=merge_paths(paths.get(source.uid,{}) if source else {},{arg.uid:0.})
        before=Schedule(ready=ready,seed_paths=paths,
                       seed_ready={uid:path_depth(value) for uid,value in paths.items() if value},
                       issue_clock=dict(state.issue_clock),wave_clock=dict(state.wave_clock),
                       memory_store=dict(state.memory_store),memory_store_atomic=dict(state.memory_store_atomic),
                       memory_visible=dict(state.memory_visible),memory_fence_ready=dict(state.memory_fence_ready),
                       memory_store_paths={base:dict(value) for base,value in state.memory_store_paths.items()},
                       control_ready=max(origin,state.control_ready))
        result=child.schedule(body,initial=ready,initial_state=before)
        static_plans.update({uid:plan for uid,plan in child.plan_cache.items() if uid not in classification["sensitive_operations"]})
        aggregate.accumulate(result);aggregate.critical=max(aggregate.critical,result.critical)
        if first is None:first=result
        services=service_bounds(result.demand,result.wave_demand,result.wave_unknown_peak,hw.p.warps)
        profiles.append({'iteration':iteration,'induction':induction,'dependency_tail':result.critical,
                         'resource_demand':result.demand,'service_by_resource':services})
        next_ready=dict(result.ready);next_paths={uid:dict(value) for uid,value in result.seed_paths.items()}
        next_bindings={}
        for arg,value in zip(loop.loop_arguments,yields.operands):
            next_ready[arg.uid]=result.ready.get(value.uid,result.critical)
            next_paths[arg.uid]=dict(result.seed_paths.get(value.uid,{}))
            next_bindings[arg.uid]=hw.eval.snapshot_binding(value)
        state=result;state.ready=next_ready;state.seed_paths=next_paths
        state.seed_ready={uid:path_depth(value) for uid,value in next_paths.items() if value}
        carry_bindings=next_bindings;last_eval=hw.eval
    if first is None:return None,'zero_transfer_is_handled_by_SCF_forwarding'
    for name in ('ready','seed_paths','seed_ready','issue_clock','wave_clock','memory_store','memory_store_atomic',
                 'memory_visible','memory_fence_ready','memory_store_paths'):
        setattr(aggregate,name,getattr(state,name))
    values={result.uid:last_eval.snapshot_binding(source) for result,source in zip(loop.results,yields.operands)}
    result_ready={result.uid:state.ready.get(source.uid,aggregate.critical) for result,source in zip(loop.results,yields.operands)}
    result_paths={result.uid:{uid:depth for uid,depth in state.seed_paths.get(source.uid,{}).items() if uid not in carry_ids}
                  for result,source in zip(loop.results,yields.operands)}
    return {'schedule':aggregate,'result_bindings':values,'result_ready':result_ready,'result_paths':result_paths,
            'first_iteration':first,'iteration_profiles':profiles,'classification':classification},None
