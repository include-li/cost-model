"""Legal finite SCF value/geometry transfers, not first-iteration replication.

Known varying bounds/masks/addresses are instantiated from SSA induction and
carried values. Unknown trip counts are never guessed. Large unresolved transfer
complexity is an explicit gap, not a fabricated stationary geometry. Compiler
facts/vector choices remain compile-symbolic, independent of these bindings.
"""
from dataclasses import dataclass
from types import SimpleNamespace
from collections import defaultdict,deque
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


def shared_value_edges(program):
    """May-reaching payload dependencies; descriptors remain address-only.

    Include every writer to the same logical allocation, including backedges.
    This is deliberately a dependency closure, not a claim that any stored
    payload is a known numerical value or that a particular store executes.
    """
    if getattr(program,'shared_value_edges_prepared',False):return
    bases={};arguments={value.uid for value in program.arguments}
    def base(value,active=None):
        if value is None:return None
        if value.uid in bases:return bases[value.uid]
        active=set() if active is None else active
        if value.uid in active:return None
        active.add(value.uid);operation=value.producer;answer=None
        if operation and operation.opcode=='ttg.local_alloc':answer=value.uid
        elif operation and operation.operands and (operation.opcode in ('tt.addptr','tt.splat','tt.broadcast','tt.reshape','tt.trans','tt.bitcast','tle.local_pointers') or operation.opcode.startswith('ttg.memdesc')):
            answer=base(operation.operands[0],active)
        elif value.initial is not None:answer=base(value.initial,active)
        elif value.uid in arguments and value.typ.pointer:answer=('argument',value.uid)
        active.remove(value.uid);bases[value.uid]=answer;return answer
    stores=defaultdict(dict);loads=[]
    for operation in program.operations:
        code=operation.opcode
        if code=='ttg.local_alloc' and operation.operands:
            target=operation.results[0].uid;payloads=operation.operands
        elif code=='ttg.local_store' and len(operation.operands)>1:
            target=base(operation.operands[1]);payloads=operation.operands[:1]
        elif code in ('tt.store','tt.atomic_rmw') and len(operation.operands)>1:
            target=base(operation.operands[0]);payloads=operation.operands
        else:target=None;payloads=[]
        if target is not None:
            for value in payloads:stores[target][value.uid]=value
        if code in ('ttg.local_load','tt.load','tt.atomic_rmw') and operation.operands:
            target=base(operation.operands[0])
            if target is not None:loads.append((operation,target))
            elif code=='ttg.local_load' or ', 3>' in operation.operands[0].typ.element:
                for result in operation.results:result.unproven_shared_payload=True
    for operation,target in loads:
        for result in operation.results:result.shared_value_sources=tuple(stores[target].values())
    program.shared_value_edges_prepared=True


def dependency_ids(values):
    seen=set();stack=list(values)
    while stack:
        value=stack.pop()
        if value is None or value.uid in seen:continue
        seen.add(value.uid)
        if getattr(value,'unproven_shared_payload',False):seen.add(-1)
        stack.extend(getattr(value,'shared_value_sources',()))
        if value.producer is not None:
            # Allocator descriptors encode a typed layout/base, not payload
            # values. Runtime write data does not change the address map.
            if not (value.typ.storage=="shared" and value.producer.opcode=="ttg.local_alloc"):
                stack.extend(value.producer.operands)
                for child in value.producer.regions:
                    for terminal in child.operations:
                        if terminal.opcode in ('scf.yield','scf.condition','tt.reduce.return','tt.scan.return'):
                            stack.extend(terminal.operands)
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
    cached=getattr(loop,'geometry_classification',None)
    if cached is not None:return cached
    shared_value_edges(scheduler.hw.p)
    operations=tuple(descendants(body));reverse=defaultdict(set)
    def edge(value,result):
        reverse[value.uid].add(result.uid)
        if value.initial is not None:reverse[value.initial.uid].add(value.uid)
    for operation in operations:
        inputs=list(operation.operands)
        inputs.extend(value for child in operation.regions for terminal in child.operations
                      if terminal.opcode in ('scf.yield','scf.condition','tt.reduce.return','tt.scan.return') for value in terminal.operands)
        for result in operation.results:
            if result.typ.storage=='shared' and operation.opcode=='ttg.local_alloc':continue
            for value in inputs+list(getattr(result,'shared_value_sources',())):edge(value,result)
        if operation.induction is not None:
            for value in operation.bounds:edge(value,operation.induction)
        for argument in operation.loop_arguments:
            if argument.initial is not None:edge(argument.initial,argument)
    def closure(seeds):
        seen=set(seeds);queue=deque(seen)
        while queue:
            uid=queue.popleft()
            for consumer in reverse[uid]:
                if consumer not in seen:seen.add(consumer);queue.append(consumer)
        return seen
    roots={v.uid for v in loop.loop_arguments}
    if loop.induction:roots.add(loop.induction.uid)
    rooted=closure(roots)
    loads={'tt.load','hcug.buffer_load','ttg.local_load','tt.atomic_rmw','hcug.buffer_atomic_rmw'}
    tainted=closure(roots|{value.uid for operation in operations if operation.opcode in loads for value in operation.results})
    sites=[];sensitive=set();mutable=False
    for op in operations:
        if op.opcode in ('tt.store','hcug.buffer_store','tt.atomic_rmw','hcug.buffer_atomic_rmw','ttg.local_store','ttg.local_alloc','gpu.barrier'):
            mutable=True
        values=geometry_values(scheduler,op)
        if values is None:continue
        if any(value.uid in rooted for value in values):
            sites.append({'opcode':op.opcode,'line':op.source_line});sensitive.add(op.uid)
        if any(value.uid in tainted for value in values):sensitive.add(op.uid)
    # An integer/pointer result can expose a new address, mask or nested bound
    # after the loop; evaluate it rather than leave the initial value in scope.
    observable=any(v.typ.pointer or v.typ.element.startswith('i') for v in loop.results)
    # Loads have a fresh execution identity even at an identical address.
    # Propagate that taint to dependent memory/control planning as well.
    result={'needs_transfer':bool(sites or mutable or observable),
            'reason':'induction/carried-dependent geometry/control, mutable epochs or observable scalar/pointer result' if sites or mutable or observable else 'SSA proof: geometry/control invariant; existing stationary timing envelope retained, not claimed as exact unroll',
            'sites':sites,'sensitive_operations':sensitive}
    loop.geometry_classification=result
    return result


def exact_for_transfer(scheduler,loop,count,incoming,origin,budget):
    """Iterate actual known SSA frames while preserving causal scheduler state."""
    from .ttgir_model import Schedule,IRDependencyScheduler
    body=loop.regions[0] if len(loop.regions)==1 else None
    if body is None or loop.induction is None or len(loop.bounds)!=3:
        return None,'unsupported_finite_for_structure'
    from .abstract_addresses import evaluate as structural_value
    bounds=[known(structural_value(scheduler.hw.eval,v)) for v in loop.bounds]
    if any(v is None for v in bounds):
        estimated_count,evidence=scheduler.hw.eval.loop_count(loop)
        if estimated_count==count and evidence.get('runtime_estimate'):bounds=evidence['bounds']
    if not all(isinstance(v,int) and not isinstance(v,bool) for v in bounds) or bounds[2]<=0:
        return None,'finite_integer_induction_not_instantiated'
    classification=classify_loop(scheduler,loop)
    from .loop_summary import sample_transfer
    summarized=sample_transfer(scheduler,loop,count,incoming,origin,bounds,classification)
    if summarized is not None:return summarized,None
    if count>budget.remaining:return None,'finite_transfer_analysis_budget_exhausted'
    budget.remaining-=count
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
                 'memory_visible','memory_fence_ready','memory_store_paths','control_ready'):
        setattr(aggregate,name,getattr(state,name))
    values={result.uid:last_eval.snapshot_binding(source) for result,source in zip(loop.results,yields.operands)}
    result_ready={result.uid:state.ready.get(source.uid,aggregate.critical) for result,source in zip(loop.results,yields.operands)}
    result_paths={result.uid:{uid:depth for uid,depth in state.seed_paths.get(source.uid,{}).items() if uid not in carry_ids}
                  for result,source in zip(loop.results,yields.operands)}
    return {'schedule':aggregate,'result_bindings':values,'result_ready':result_ready,'result_paths':result_paths,
            'first_iteration':first,'iteration_profiles':profiles,'classification':classification},None
