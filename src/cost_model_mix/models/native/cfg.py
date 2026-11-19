"""Native control-flow and path-sensitive reaching definitions.

This is structural analysis of the emitted code. No operator outcomes, address
annotations or manually supplied dependence graph are inputs. Backedges are
identified by dominance, not assembly order (HCU commonly places bodies before
loop headers). Recurrences stay explicit; acyclic paths are not concatenated.
"""
from dataclasses import dataclass,field
from collections import defaultdict,deque
import re
from ...core.hardware_contract import GFX936

@dataclass
class Block:
    id:int
    instructions:list
    successors:list=field(default_factory=list)
    predecessors:list=field(default_factory=list)

@dataclass
class NativeCFG:
    blocks:list
    instruction_blocks:dict
    labels:dict
    immediate_dominators:dict
    backedges:list
    topological:list
    dependencies:dict
    block_dependencies:dict
    loop_carried:list
    warnings:list


def dominance(blocks):
    """Immediate dominators in reverse postorder and exact tree intervals.

    Keeping every ancestor set needs quadratic space even for a straight-line
    CFG. The tree is linear in its blocks; interval containment answers the
    same dominance queries without materializing those sets.
    """
    seen={0};post=[];stack=[(0,iter(blocks[0].successors))]
    while stack:
        node,children=stack[-1]
        child=next(children,None)
        if child is None:post.append(node);stack.pop()
        elif child not in seen:seen.add(child);stack.append((child,iter(blocks[child].successors)))
    order=list(reversed(post));rank={node:i for i,node in enumerate(order)}
    parents={0:0}
    def intersect(left,right):
        while left!=right:
            while rank[left]>rank[right]:left=parents[left]
            while rank[right]>rank[left]:right=parents[right]
        return left
    changed=True
    while changed:
        changed=False
        for node in order[1:]:
            incoming=[p for p in blocks[node].predecessors if p in parents]
            if not incoming:continue
            parent=incoming[0]
            for other in incoming[1:]:parent=intersect(parent,other)
            if parents.get(node)!=parent:parents[node]=parent;changed=True
    children=defaultdict(list)
    for node,parent in parents.items():
        if node!=0:children[parent].append(node)
    enter={};leave={};events=[(0,False)];clock=0
    while events:
        node,exit=events.pop()
        if exit:leave[node]=clock
        else:
            enter[node]=clock;clock+=1;events.append((node,True))
            events.extend((child,False) for child in reversed(children[node]))
    return parents,enter,leave


def _build_cfg(instructions):
    if not instructions:return NativeCFG([],{}, {},{},[],[],{}, {},[],[])
    byindex={x.index:x for x in instructions};positions={x.index:j for j,x in enumerate(instructions)}
    leaders={0};labels={}
    for j,x in enumerate(instructions):
        if x.block not in labels:labels[x.block]=j;leaders.add(j)
        if x.opcode.startswith('s_cbranch') or x.opcode in ('s_branch','s_endpgm','s_setpc_b64'):
            if j+1<len(instructions):leaders.add(j+1)
    starts=sorted(leaders);blocks=[];instblocks={};posblocks={}
    for k,start in enumerate(starts):
        end=starts[k+1] if k+1<len(starts) else len(instructions)
        b=Block(k,instructions[start:end]);blocks.append(b)
        for j in range(start,end):instblocks[instructions[j].index]=k;posblocks[j]=k
    labelblocks={name:posblocks[pos] for name,pos in labels.items()}
    for k,b in enumerate(blocks):
        last=b.instructions[-1];target=re.search(r'\.LBB[\w_]+',last.operands)
        dest=labelblocks.get(target.group(0)) if target else None
        if last.opcode=='s_branch':succ=[dest] if dest is not None else []
        elif last.opcode.startswith('s_cbranch'):succ=([dest] if dest is not None else [])+([k+1] if k+1<len(blocks) else [])
        elif last.opcode in ('s_endpgm','s_setpc_b64'):succ=[]
        else:succ=[k+1] if k+1<len(blocks) else []
        b.successors=list(dict.fromkeys(succ))
        for s in b.successors:blocks[s].predecessors.append(k)
    reachable=set();q=[0]
    while q:
        k=q.pop()
        if k in reachable:continue
        reachable.add(k);q.extend(blocks[k].successors)
    dom,enter,leave=dominance(blocks)
    def dominates(ancestor,node):return enter[ancestor]<=enter[node]<leave[ancestor]
    backedges=[(k,s) for k in reachable for s in blocks[k].successors if dominates(s,k)]
    back=set(backedges);incoming={k:sum(p in reachable and (p,k) not in back for p in blocks[k].predecessors) for k in reachable}
    ready=deque(sorted(k for k,n in incoming.items() if n==0));order=[]
    while ready:
        k=ready.popleft();order.append(k)
        for s in blocks[k].successors:
            if s in incoming and (k,s) not in back:
                incoming[s]-=1
                if incoming[s]==0:ready.append(s)
    warnings=[]
    if len(order)!=len(reachable):warnings.append('Irreducible native cycle: a recurrence-aware fallback is required.');order+=sorted(reachable-set(order))
    # A forward reaching-definition graph. Different mutually exclusive paths
    # produce phi-like sets, never false WAW chains through assembly layout.
    states={};deps={};control={};memory_states={};block_dependencies={}
    for k in order:
        b=blocks[k];parents=[p for p in b.predecessors if p in states and (p,k) not in back]
        defs=defaultdict(set);pending=defaultdict(set)
        for p in parents:
            for reg,ids in states[p].items():defs[reg].update(ids)
            for family,ids in memory_states[p].items():pending[family].update(ids)
        block_dependencies[k]=parents
        for x in b.instructions:
            d=set()
            for reg in x.uses:d.update(defs.get(reg,()))
            # WAW completion is not a true value dependency. Native program
            # issue order handles output anti-dependencies separately.
            if x.kind=='wait':
                if 'vmcnt(0)' in x.operands:d.update(pending['vmem']);pending['vmem'].clear()
                if 'lgkmcnt(0)' in x.operands:d.update(pending['lgkm']);pending['lgkm'].clear()
            if x.kind=='barrier':d.update(pending['lgkm']);pending['lgkm'].clear()
            deps[x.index]=tuple(sorted(d))
            for reg in x.defs:defs[reg]={x.index}
            if x.kind.startswith(('vmem','scratch')) or x.kind=='atomic':pending['vmem'].add(x.index)
            if x.kind.startswith('lds') or x.kind=='shuffle' and x.opcode.startswith('ds_'):pending['lgkm'].add(x.index)
        states[k]={r:set(v) for r,v in defs.items()};memory_states[k]={r:set(v) for r,v in pending.items()}
    carried=[]
    for latch,head in backedges:
        # Record loop-carried reaching definitions separately. They must not
        # contaminate the acyclic critical path with a static infinite cycle.
        loopnodes={latch};stack=[] if latch==head else [latch]
        while stack:
            n=stack.pop()
            for p in blocks[n].predecessors:
                if p!=head and p not in loopnodes and p in dom and dominates(head,p):loopnodes.add(p);stack.append(p)
        loopnodes.add(head);written={r for n in loopnodes for x in blocks[n].instructions for r in x.defs}
        used_before_def=set();seen=set()
        for n in order:
            if n not in loopnodes:continue
            for x in blocks[n].instructions:
                used_before_def.update(set(x.uses)-seen);seen.update(x.defs)
        regs=sorted(written&used_before_def)
        carried.append({'header':head,'latch':latch,'blocks':sorted(loopnodes),'registers':regs,'definitions':{r:sorted(states.get(latch,{}).get(r,())) for r in regs}})
    return NativeCFG(blocks,instblocks,labelblocks,dom,backedges,order,deps,block_dependencies,carried,warnings)



# Rebinding is essential: recurrence proofs replace loop weights but not the
# structural graph. Never return cached Instruction objects with old weights.
from collections import OrderedDict
_CFG_TEMPLATES = OrderedDict()


def build_cfg(instructions):
    key = tuple((x.index, x.opcode, x.operands, x.block, tuple(x.defs), tuple(x.uses), x.kind)
                for x in instructions)
    graph = _CFG_TEMPLATES.get(key)
    if graph is None:
        graph = _build_cfg(instructions)
        _CFG_TEMPLATES[key] = graph
        while len(_CFG_TEMPLATES) > 8: _CFG_TEMPLATES.popitem(last=False)
    else:
        _CFG_TEMPLATES.move_to_end(key)
    byindex = {x.index: x for x in instructions}
    return NativeCFG(
        [Block(b.id, [byindex[x.index] for x in b.instructions], list(b.successors), list(b.predecessors)) for b in graph.blocks],
        dict(graph.instruction_blocks), dict(graph.labels), dict(graph.immediate_dominators),
        list(graph.backedges), list(graph.topological), dict(graph.dependencies),
        {k: list(v) for k, v in graph.block_dependencies.items()},
        [dict(v, blocks=list(v['blocks']), registers=list(v['registers']),
              definitions={k: list(x) for k, x in v['definitions'].items()}) for v in graph.loop_carried],
        list(graph.warnings))

def path_critical_latency(cfg,latencies,selected=None):
    """Per-path RAW/issue-order latency envelope, with explicit CFG joins."""
    selected=set(latencies) if selected is None else set(selected)
    value_ready={};block_end={};details={}
    for k in cfg.topological:
        b=cfg.blocks[k];parents=cfg.block_dependencies.get(k,[])
        arrival=max([block_end.get(p,0.) for p in parents] or [0.])
        # Only ordering/control cost crosses basic-block boundaries. Operand
        # readiness follows def-use edges; control joins select the max path.
        local_end=arrival
        for x in b.instructions:
            if x.index not in selected:continue
            operand=max([value_ready.get(p,0.) for p in cfg.dependencies.get(x.index,())] or [arrival])
            start=max(arrival,operand);finish=start+latencies.get(x.index,0.)
            value_ready[x.index]=finish;local_end=max(local_end,finish)
        block_end[k]=local_end;details[k]={'start':arrival,'end':local_end}
    return max(block_end.values() or [0.]),{'blocks':details,'backedges':cfg.backedges,'loop_carried':cfg.loop_carried,'warnings':cfg.warnings}


def schedule_paths(cfg,prices,issued_waves=None,request_waves=None):
    """Native path issue/RAW/counter schedule, including bounded self loops.

    Forward alternatives merge by max, not assembly-order concatenation. A
    source-mapped single-block loop is actually reissued: physical register
    readiness and pending memory carry across its backedge. Its dependent
    load-wait-accumulate chain therefore cannot be paid only once, while an
    independent outstanding load without a wait can overlap later iterations.
    Weighted service demand remains separate; latency is NOT multiplied for
    every instruction. Multi-block/nested recurrence remains disclosed.
    """
    issued_waves=issued_waves or {};request_waves=request_waves or {}
    value_ready={};ends={};states={};service_states={};register_states={};pending_states={};rows={};instruction_times={};recurrences=[]
    selfloops={loop['header']:loop for loop in cfg.loop_carried if loop['header']==loop['latch'] and len(loop['blocks'])==1}
    warnings=list(cfg.warnings)
    for k in cfg.topological:
        parents=cfg.block_dependencies.get(k,[])
        pc=max([ends.get(p,0.) for p in parents] or [0.]);slots=defaultdict(float);service_slots=defaultdict(float);registers=defaultdict(float);pending=defaultdict(list)
        for parent in parents:
            for resource,clock in states.get(parent,{}).items():slots[resource]=max(slots[resource],clock)
            for resource,clock in service_states.get(parent,{}).items():service_slots[resource]=max(service_slots[resource],clock)
            for reg,clock in register_states.get(parent,{}).items():registers[reg]=max(registers[reg],clock)
            # Requests on alternative predecessor paths do not add traffic.
            # Completion clocks may safely merge by maximum per producer.
            for family,requests in pending_states.get(parent,{}).items():
                merged=dict(pending[family])
                for producer,clock in requests:merged[producer]=max(merged.get(producer,0.),clock)
                pending[family]=list(merged.items())
        instructions=cfg.blocks[k].instructions;repetitions=1
        if k in selfloops:
            weights={inst.loop_weight for inst in instructions}
            if len(weights)==1:
                count=next(iter(weights))
                if float(count).is_integer() and 0<=count<=4096:repetitions=int(count)
                elif count>4096:warnings.append('Known self-loop exceeds exact scheduling limit; recurrence bound remains explicit.')
            else:warnings.append('Nested/mixed repetition weights cannot be treated as a single self-loop bound.')
        iterations=[]
        for iteration in range(repetitions):
            begin_pc=pc;burst_key=None;burst_count=0;burst_begin=0.
            for inst in instructions:
                price=prices.get(inst.index)
                if price is None:continue
                if issued_waves.get(inst.index,1)==0 and inst.kind not in ('salu','control','wait','barrier'):
                    instruction_times[inst.index]={'issue':pc,'complete':pc,'resource':price.resource,'iteration':iteration,'skipped_static_inactive_vector':True}
                    continue
                # Reaching values are path-specific, and loop-carried values
                # are the preceding iteration's actual physical definitions.
                operand=max([registers[reg] for reg in inst.uses] or [0.])
                if inst.kind=='wait':
                    for family,token in (('vmem','vmcnt'),('lgkm','lgkmcnt')):
                        match=re.search(r'\b'+token+r'\((\d+)\)',inst.operands)
                        if match:
                            keep=min(GFX936.counter_limit(family),int(match[1]));drain=max(len(pending[family])-keep,0)
                            operand=max([operand]+[clock for _,clock in pending[family][:drain]])
                            pending[family]=pending[family][drain:]
                if inst.kind=='barrier':
                    operand=max([operand]+[clock for _,clock in pending['lgkm']]);pending['lgkm']=[]
                start=max(pc,operand,slots[price.resource]);latency=price.latency
                key=(inst.opcode,price.source) if price.issue_batch_cycles and inst.kind in ('lds_load','lds_store') else None
                if key is not None and key==burst_key:burst_count+=1
                else:burst_key=key;burst_count=1;burst_begin=start
                profile_bound=None
                if key is not None and issued_waves.get(inst.index,1)>0:
                    points=price.issue_batch_cycles
                    # Directly measured endpoints, linear interpolation only
                    # between measured batch lengths; no unlimited queue fit.
                    if burst_count<=points[-1][0]:
                        value=points[0][1]
                        for (lo,a),(hi,b) in zip(points,points[1:]):
                            if lo<=burst_count<=hi:value=a+(b-a)*(burst_count-lo)/(hi-lo);break
                        profile_bound=burst_begin+value-points[0][1]
                        start=max(start,profile_bound)

                if inst.kind.startswith('vmem') and request_waves.get(inst.index,1)==0:latency=0.
                if issued_waves.get(inst.index,1)==0:latency=0.;interval=0.
                else:interval=price.interval
                service_interval=price.service_interval if price.service_interval is not None else interval
                if issued_waves.get(inst.index,1)==0:service_interval=0.
                service_resource=price.service_resource or price.resource
                service_begin=max(start,service_slots[service_resource]) if service_interval>0 else start
                complete=service_begin+latency;value_ready[inst.index]=complete
                service_slots[service_resource]=service_begin+service_interval

                for reg in inst.defs:registers[reg]=complete
                slots[price.resource]=start+interval;pc=start
                if inst.kind in ('control','barrier','wait'):pc=complete
                if inst.kind.startswith(('vmem','scratch')) or inst.kind=='atomic':pending['vmem'].append((inst.index,complete))
                if inst.kind.startswith('lds') or inst.kind=='shuffle' and inst.opcode.startswith('ds_'):pending['lgkm'].append((inst.index,complete))
                instruction_times[inst.index]={'issue':start,'service_begin':service_begin,'complete':complete,'resource':price.resource,'service_resource':service_resource,'iteration':iteration,'finite_issue_batch_bound':profile_bound}
            if k in selfloops and len(iterations)<8:iterations.append({'iteration':iteration,'issue_begin':begin_pc,'issue_end':pc})
        if k in selfloops:recurrences.append({'header':k,'repetitions':repetitions,'bound_source':'debug-location-matched compiler loop repetition','method':'exact physical-register/counter reissue across backedge','first_iterations':iterations})
        ends[k]=pc;states[k]=dict(slots);service_states[k]=dict(service_slots);register_states[k]=dict(registers);pending_states[k]=dict(pending);rows[k]={'issue_end':pc,'resource_slots':dict(slots)}
    for loop in cfg.loop_carried:
        if loop['header'] not in selfloops:warnings.append('Multi-block loop recurrence retained; not flattened into a fictitious serial instruction list.')
    return max(value_ready.values() or [0.]),{'blocks':rows,'instruction_times':instruction_times,'loop_carried':cfg.loop_carried,'scheduled_recurrences':recurrences,'warnings':warnings}
