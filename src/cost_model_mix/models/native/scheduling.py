"""Coherent physical state on a CFG, with monotone dominance at joins.

Only states with the same ordered counter-queue lengths can dominate each
other. Registers are projected to actual future uses. No queues are unioned,
no path is sampled and no branch probability enters the transfer.
"""
from dataclasses import dataclass,field
from collections import defaultdict
import re


class StateBudget(ValueError):
    pass


# Same precision budget as the forward-path enumeration in native_ranking.
# A branchy acyclic CFG whose distinct pending-queue lengths block monotone
# dominance retains one coherent state per alternative; the refinement must
# fall back to the conservative bound instead of enumerating an unbounded
# state space. Exceeding the bound raises: nothing is silently truncated.
MAX_RETAINED_STATES = 128


@dataclass
class State:
    pc: float=0.
    critical: float=0.
    slots: dict=field(default_factory=dict)
    service_slots: dict=field(default_factory=dict)
    registers: dict=field(default_factory=dict)
    pending: dict=field(default_factory=lambda:{'vmem':[],'lgkm':[]})
    maximum_pending: dict=field(default_factory=lambda:{'vmem':0,'lgkm':0})
    drains: list=field(default_factory=list)
    raw: dict=field(default_factory=dict)
    service: dict=field(default_factory=dict)
    events: int=0
    path: tuple=()

    def copy(self):
        return State(self.pc,self.critical,dict(self.slots),dict(self.service_slots),dict(self.registers),
            {k:list(v) for k,v in self.pending.items()},dict(self.maximum_pending),list(self.drains),
            dict(self.raw),dict(self.service),self.events,self.path)


def advance(state,instructions,prices,issued,requested,services,repetitions,budget):
    state=state.copy()
    for iteration in range(repetitions):
        burst_key=None;burst_count=0;burst_begin=0.
        for inst in instructions:
            budget[0]-=1
            if budget[0]<0:raise StateBudget('coherent native issue-event budget')
            state.events+=1
            price=prices[inst.index];active=issued.get(inst.index,1.)
            if active==0 and inst.kind not in ('salu','control','wait','barrier'):continue
            operand=max((state.registers.get(reg,0.) for reg in inst.uses),default=0.)
            if inst.kind=='wait':
                for family,token in [('vmem','vmcnt'),('lgkm','lgkmcnt')]:
                    match=re.search(r'\b'+token+r'\((\d+)\)',inst.operands)
                    if match:
                        keep=int(match[1]);queue=state.pending[family];count=max(0,len(queue)-keep)
                        operand=max([operand]+queue[:count]);state.pending[family]=queue[count:]
                        if len(state.drains)<32:state.drains.append(dict(instruction=inst.index,iteration=iteration,
                            family=family,outstanding=len(queue),kept=keep,drained=count))
            if inst.kind=='barrier':
                operand=max([operand]+state.pending['lgkm']);state.pending['lgkm']=[]
            start=max(state.pc,operand,state.slots.get(price.resource,0.))
            key=(inst.opcode,price.source) if price.issue_batch_cycles and inst.kind in ('lds_load','lds_store') else None
            if key is not None and key==burst_key:burst_count+=1
            else:burst_key,burst_count,burst_begin=key,1,start
            if key is not None and active>0 and burst_count<=price.issue_batch_cycles[-1][0]:
                points=price.issue_batch_cycles;value=points[0][1]
                for (lo,a),(hi,b) in zip(points,points[1:]):
                    if lo<=burst_count<=hi:value=a+(b-a)*(burst_count-lo)/(hi-lo);break
                start=max(start,burst_begin+value-points[0][1])
            interval=price.interval if active else 0.
            latency=price.latency if active else 0.
            if inst.kind.startswith('vmem') and requested.get(inst.index,1.)==0:latency=0.
            work=(price.service_interval if price.service_interval is not None else interval) if active else 0.
            resource=price.service_resource or price.resource
            begin=max(start,state.service_slots.get(resource,0.)) if work>0 else start
            complete=begin+latency
            state.critical=max(state.critical,complete);state.service_slots[resource]=begin+work
            state.slots[price.resource]=start+interval
            for reg in inst.defs:state.registers[reg]=complete
            state.pc=complete if inst.kind in ('control','barrier','wait') else start
            if inst.kind.startswith(('vmem','scratch')) or inst.kind=='atomic':state.pending['vmem'].append(complete)
            if inst.kind.startswith('lds') or inst.kind=='shuffle' and inst.opcode.startswith('ds_'):state.pending['lgkm'].append(complete)
            for family in state.pending:state.maximum_pending[family]=max(state.maximum_pending[family],len(state.pending[family]))
            if services is not None:
                raw,normalized=services[inst.index]
                divisor=repetitions if repetitions>1 else 1
                for family,quantity in raw.items():state.raw[family]=state.raw.get(family,0.)+quantity/divisor
                for family,quantity in normalized.items():state.service[family]=state.service.get(family,0.)+quantity/divisor
    return state


def dominates(left,right):
    if any(len(left.pending[k])!=len(right.pending[k]) for k in left.pending):return False
    if left.pc<right.pc or left.critical<right.critical:return False
    for name in ('slots','service_slots','registers','raw','service'):
        a,b=getattr(left,name),getattr(right,name)
        if any(a.get(key,0.)<quantity for key,quantity in b.items()):return False
    return all(all(a>=b for a,b in zip(left.pending[key],right.pending[key])) for key in left.pending)


def liveness(cfg):
    after={};before={}
    back=set(cfg.backedges)
    for node in reversed(cfg.topological):
        live=set().union(*(before.get(child,set()) for child in cfg.blocks[node].successors if (node,child) not in back))
        after[node]=set(live)
        for inst in reversed(cfg.blocks[node].instructions):live.difference_update(inst.defs);live.update(inst.uses)
        before[node]=live
    return before,after


def run(cfg,prices,issued=None,requested=None,services=None,event_budget=200000):
    issued=issued or {};requested=requested or {};budget=[event_budget]
    _,live=liveness(cfg);states={};path_counts={};joins=0
    selfloops={loop['header'] for loop in cfg.loop_carried if loop['header']==loop['latch'] and len(loop['blocks'])==1}
    issued_total=0;comparison_total=0
    for node in cfg.topological:
        parents=cfg.block_dependencies.get(node,[])
        incoming=[state for parent in parents for state in states.get(parent,())] if parents else ([State()] if node==0 else [])
        path_counts[node]=sum(path_counts.get(parent,0) for parent in parents) if parents else int(node==0)
        count=1
        if node in selfloops:
            weights={inst.loop_weight for inst in cfg.blocks[node].instructions}
            if len(weights)!=1 or not float(next(iter(weights))).is_integer():raise StateBudget('unbound native self-loop count')
            count=int(next(iter(weights)))
        frontier=[]
        for parent in incoming:
            before=parent.events
            state=advance(parent,cfg.blocks[node].instructions,prices,issued,requested,services,count,budget)
            issued_total+=state.events-before
            state.path=parent.path+(node,)
            state.registers={reg:value for reg,value in state.registers.items() if reg in live[node]}
            # Dominance tests are scheduler work too: issue events alone let a
            # wide frontier drive an unbounded quadratic comparison storm
            # inside the same budget. Reserve the worst-case test group cost
            # before running it, so the budget bounds real analysis work.
            budget[0]-=len(frontier);comparison_total+=len(frontier)
            if budget[0]<0:raise StateBudget('coherent native state-comparison budget')
            if any(dominates(other,state) for other in frontier):joins+=1;continue
            budget[0]-=len(frontier);comparison_total+=len(frontier)
            if budget[0]<0:raise StateBudget('coherent native state-comparison budget')
            kept=[other for other in frontier if not dominates(state,other)]
            joins+=len(frontier)-len(kept)
            if len(kept)>=MAX_RETAINED_STATES:
                raise StateBudget('retained coherent states exceed the forward-path precision budget')
            kept.append(state);frontier=kept
        states[node]=frontier
    terminals=[node for node in cfg.topological if not any((node,child) not in set(cfg.backedges) for child in cfg.blocks[node].successors)]
    return [state for node in terminals for state in states.get(node,())],dict(
        forward_paths=sum(path_counts.get(node,0) for node in terminals),
        issued_instruction_events=issued_total,state_comparison_reserves=comparison_total,
        dominance_joins=joins,
        retained_terminal_states=sum(len(states.get(node,())) for node in terminals),
        contract='Monotone dominance of live physical registers, ports, work and ordered counter completions; no path union or probability')
