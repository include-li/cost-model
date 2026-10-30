"""Source-proven applicability before expensive typed liveness/geometry.

A gap is a claim about the EXISTING model's possible paths, never a proof that
hardware executes an unresolved branch. No wall-clock/work budget is used.
"""
from collections import defaultdict
import math,re
from .ttgir_ir import Evaluator,known


def forward_cfg(region,evaluator):
    """The exact forward-CFG discovery used by the dependency scheduler."""
    labels=list(region.blocks);successors={};predecessors=defaultdict(list)
    for index,label in enumerate(labels):
        operations=region.blocks[label];terminal=operations[-1] if operations else None
        destinations=re.findall(r'\^[\w.$]+',terminal.text) if terminal else []
        if terminal and terminal.opcode=='cf.cond_br' and len(destinations)>=2:
            condition=known(evaluator.evaluate(terminal.operands[0])) if terminal.operands else None
            destinations=destinations[:2] if condition is None else [destinations[0 if condition else 1]]
        elif terminal and terminal.opcode=='cf.br':destinations=destinations[:1]
        elif terminal and terminal.opcode in ('tt.return','scf.yield','scf.condition'):destinations=[]
        else:destinations=[labels[index+1]] if index+1<len(labels) else []
        successors[label]=[d for d in destinations if d in region.blocks]
    reachable=set();stack=[labels[0]] if labels else []
    while stack:
        label=stack.pop()
        if label in reachable:continue
        reachable.add(label);stack.extend(successors[label])
    for label in reachable:
        for dest in successors[label]:predecessors[dest].append(label)
    ordered=[];remaining=set(reachable)
    while remaining:
        frontier=[label for label in labels if label in remaining and all(p not in remaining for p in predecessors[label])]
        if not frontier:break
        ordered.extend(frontier);remaining.difference_update(frontier)
    return labels,successors,predecessors,reachable,ordered,remaining


def unbound_root_loop(program,instance,grid=None):
    """Find an inevitable model-unknown, respecting guards and zero trips.

    Loop-result/induction dependencies may receive earlier finite transfer
    bindings. Do not make an early decision through them. Pure if-results are
    safe only when their condition AND every yielded dependency are stable.
    """
    if grid is not None and math.prod(grid)==0:return None
    stable_cache={}
    def stable(value,active=None):
        if value is None or value.initial is not None:return False
        if value.uid in stable_cache:return stable_cache[value.uid]
        active=set() if active is None else set(active)
        if value.uid in active:return False
        active.add(value.uid);op=value.producer
        if op is None:result=True
        elif op.opcode in ('scf.for','scf.while'):result=False
        else:
            deps=list(op.operands)
            if op.opcode=='scf.if':
                deps += [v for region in op.regions for terminal in region.operations
                         if terminal.opcode=='scf.yield' for v in terminal.operands]
            result=all(stable(v,active) for v in deps)
        stable_cache[value.uid]=result;return result
    domain=tuple(grid or (1,));extent=max(1,int(math.prod(domain)))
    points=[(0,1.)] if extent==1 else [(0,1./extent),(extent-1,1./extent)]+([(extent//2,(extent-2.)/extent)] if extent>2 else [])
    def coords(flat):
        dims=domain+(1,)*(3-len(domain));x=flat%dims[0];flat//=dims[0];y=flat%dims[1];flat//=dims[1]
        return x,y,flat%dims[2]
    def walk(region,evaluator,path):
        if len(region.blocks)>1:
            if any(op.opcode=='cf.cond_br' and op.operands and not stable(op.operands[0]) for op in region.operations):return None
            _,_,_,_,ordered,remaining=forward_cfg(region,evaluator)
            if remaining:return {'kind':'unmodeled_reachable_ttgir_cfg_cycle','region_path':path}
            operations=[op for label in ordered for op in region.blocks[label]]
        else:operations=region.operations
        for op in operations:
            if op.opcode=='scf.for' and len(op.bounds)==3:
                if not all(stable(v) for v in op.bounds):continue
                count,evidence=evaluator.loop_count(op)
                if count is None:return {'kind':'model_reachable_uninstantiated_loop','operation_uid':op.uid,
                    'ttgir_line':op.source_line,'region_path':path,'bound_evidence':evidence}
                if count<=0:continue
                for i,child in enumerate(op.regions):
                    gap=walk(child,evaluator,path+[(op.uid,i)])
                    if gap:return gap
            elif op.opcode=='scf.if':
                if not op.operands or not stable(op.operands[0]):continue
                condition=known(evaluator.evaluate(op.operands[0]))
                indices=range(len(op.regions)) if condition is None else [0 if condition else 1]
                for i in indices:
                    if i>=len(op.regions):continue
                    gap=walk(op.regions[i],evaluator,path+[(op.uid,i)])
                    if gap:return gap
        return None
    for point,weight in points:
        # The scorer discards unknown multiplicities <=1e-9. Do not claim a
        # boundary-only gap survives that existing numerical rule on huge grids.
        if weight<=1e-9:continue
        evaluator=Evaluator(program,instance.get('sizes',{}),coords(point),domain)
        try:
            gap=walk(program.root,evaluator,[])
        except (RecursionError,ArithmeticError,TypeError,KeyError,IndexError,ValueError):
            # An optional fast proof may fail to establish applicability.
            # Preserve full analysis; NEVER swallow the explicit timeout.
            return None
        if gap is not None:
            return dict(gap,representative_point=point,domain_weight=weight,
                artifact_hashes=program.hashes,no_iteration_cost_or_timeout_used=True,
                proof='Existing scheduler necessarily retains unknown work on this stable model-reachable path; unresolved if branches are both analyzed, not asserted executed on hardware')
    return None
