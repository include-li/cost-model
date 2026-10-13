"""Native control-flow and path-sensitive reaching definitions.

This is structural analysis of the emitted code. No operator outcomes, address
annotations or manually supplied dependence graph are inputs. Backedges are
identified by dominance, not assembly order (HCU commonly places bodies before
loop headers). Recurrences stay explicit; acyclic paths are not concatenated.
"""
from dataclasses import dataclass,field
from collections import defaultdict,deque
import re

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
    dominators:dict
    backedges:list
    topological:list
    dependencies:dict
    block_dependencies:dict
    loop_carried:list
    warnings:list


def build_cfg(instructions):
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
    dom={k:({0} if k==0 else set(reachable)) for k in reachable};changed=True
    while changed:
        changed=False
        for k in sorted(reachable-{0}):
            ps=[dom[x] for x in blocks[k].predecessors if x in reachable]
            new={k}|(set.intersection(*ps) if ps else set())
            if new!=dom[k]:dom[k]=new;changed=True
    backedges=[(k,s) for k in reachable for s in blocks[k].successors if s in dom[k]]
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
                if p!=head and p not in loopnodes and head in dom.get(p,set()):loopnodes.add(p);stack.append(p)
        loopnodes.add(head);written={r for n in loopnodes for x in blocks[n].instructions for r in x.defs}
        used_before_def=set();seen=set()
        for n in order:
            if n not in loopnodes:continue
            for x in blocks[n].instructions:
                used_before_def.update(set(x.uses)-seen);seen.update(x.defs)
        regs=sorted(written&used_before_def)
        carried.append({'header':head,'latch':latch,'blocks':sorted(loopnodes),'registers':regs,'definitions':{r:sorted(states.get(latch,{}).get(r,())) for r in regs}})
    return NativeCFG(blocks,instblocks,labelblocks,{k:sorted(v) for k,v in dom.items()},backedges,order,deps,block_dependencies,carried,warnings)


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
    value_ready={};ends={};states={};register_states={};pending_states={};rows={};instruction_times={};recurrences=[]
    selfloops={loop['header']:loop for loop in cfg.loop_carried if loop['header']==loop['latch'] and len(loop['blocks'])==1}
    warnings=list(cfg.warnings)
    for k in cfg.topological:
        parents=cfg.block_dependencies.get(k,[])
        pc=max([ends.get(p,0.) for p in parents] or [0.]);slots=defaultdict(float);registers=defaultdict(float);pending=defaultdict(list)
        for parent in parents:
            for resource,clock in states.get(parent,{}).items():slots[resource]=max(slots[resource],clock)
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
            begin_pc=pc
            for inst in instructions:
                price=prices.get(inst.index)
                if price is None:continue
                # Reaching values are path-specific, and loop-carried values
                # are the preceding iteration's actual physical definitions.
                operand=max([registers[reg] for reg in inst.uses] or [0.])
                if inst.kind=='wait':
                    for family,token in (('vmem','vmcnt'),('lgkm','lgkmcnt')):
                        match=re.search(r'\b'+token+r'\((\d+)\)',inst.operands)
                        if match:
                            keep=int(match[1]);drain=max(len(pending[family])-keep,0)
                            operand=max([operand]+[clock for _,clock in pending[family][:drain]])
                            pending[family]=pending[family][drain:]
                if inst.kind=='barrier':
                    operand=max([operand]+[clock for _,clock in pending['lgkm']]);pending['lgkm']=[]
                start=max(pc,operand,slots[price.resource]);latency=price.latency
                if inst.kind.startswith('vmem') and request_waves.get(inst.index,1)==0:latency=0.
                if issued_waves.get(inst.index,1)==0:latency=0.;interval=0.
                else:interval=price.interval
                complete=start+latency;value_ready[inst.index]=complete
                for reg in inst.defs:registers[reg]=complete
                slots[price.resource]=start+interval;pc=start
                if inst.kind in ('control','barrier','wait'):pc=complete
                if inst.kind.startswith(('vmem','scratch')) or inst.kind=='atomic':pending['vmem'].append((inst.index,complete))
                if inst.kind.startswith('lds') or inst.kind=='shuffle' and inst.opcode.startswith('ds_'):pending['lgkm'].append((inst.index,complete))
                instruction_times[inst.index]={'issue':start,'complete':complete,'resource':price.resource,'iteration':iteration}
            if k in selfloops and len(iterations)<8:iterations.append({'iteration':iteration,'issue_begin':begin_pc,'issue_end':pc})
        if k in selfloops:recurrences.append({'header':k,'repetitions':repetitions,'bound_source':'debug-location-matched compiler loop repetition','method':'exact physical-register/counter reissue across backedge','first_iterations':iterations})
        ends[k]=pc;states[k]=dict(slots);register_states[k]=dict(registers);pending_states[k]=dict(pending);rows[k]={'issue_end':pc,'resource_slots':dict(slots)}
    for loop in cfg.loop_carried:
        if loop['header'] not in selfloops:warnings.append('Multi-block loop recurrence retained; not flattened into a fictitious serial instruction list.')
    return max(value_ready.values() or [0.]),{'blocks':rows,'instruction_times':instruction_times,'loop_carried':cfg.loop_carried,'scheduled_recurrences':recurrences,'warnings':warnings}
