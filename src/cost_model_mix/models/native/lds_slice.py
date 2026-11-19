"""Conservative register liveness for native address/EXEC obligations.

The fixed point includes native backedges. Predicated vector definitions read
their old destination; implicit EXEC/VCC/SCC effects are retained. Payloads are
not guessed, and an unfamiliar instruction still uses the integer slice's
original unknown-result transfer when its destination can reach an address.
"""
from collections import deque
from .extract import registers


def address_instructions(cfg, vmem_addresses=None):
    vmem_addresses = vmem_addresses or {}
    facts={};roots={}
    for block in cfg.blocks:
        for inst in block.instructions:
            op=inst.opcode;parts=[p.strip() for p in inst.operands.split(';',1)[0].split(',')]
            uses=set(inst.uses);writes=set(inst.defs);root=set()
            def special(token):
                return {name for name in ('exec','vcc','scc') if name in token}
            if inst.kind in ('lds_load','lds_store'):
                index=0 if inst.kind=='lds_store' else 1
                if len(parts)>index:root.update(registers(parts[index]));root.update(special(parts[index]))
                root.add('exec')
            if inst.index in vmem_addresses:
                root.update(registers(vmem_addresses[inst.index][0]))
                root.add('exec')
            skipped=inst.kind in ('control','barrier','wait','instrumentation') or inst.kind.endswith('store')
            if not skipped and parts:
                writes.update(registers(parts[0]));writes.update(special(parts[0]))
                for part in parts[1:]:uses.update(registers(part));uses.update(special(part))
                if op.startswith('v_') or inst.kind.startswith(('vmem','lds_load')):
                    uses.add('exec');uses.update(writes)
                if op.startswith('v_cmpx'):writes.add('exec')
                if op.startswith('v_cndmask') and len(parts)==3:uses.add('vcc')
                if op.startswith('v_') and ('_co_' in op or op.startswith(('v_addc_','v_subb_'))):writes.add('vcc')
                if op in ('s_and_saveexec_b64','s_or_saveexec_b64','s_xor_saveexec_b64'):
                    uses.add('exec');writes.update(('exec','scc'))
                if op.startswith('s_cmp'):writes.add('scc')
                if op.startswith('s_') and not op.startswith(('s_mov','s_load','s_nop')):writes.add('scc')
                if parts[0] in ('exec_lo','exec_hi','vcc_lo','vcc_hi'):uses.update(special(parts[0]))
            facts[inst.index]=(frozenset(uses),frozenset(writes));roots[inst.index]=root
    live_in={block.id:set() for block in cfg.blocks};live_out={block.id:set() for block in cfg.blocks}
    queue=deque(block.id for block in cfg.blocks);queued=set(queue)
    while queue:
        bid=queue.popleft();queued.discard(bid);block=cfg.blocks[bid]
        outgoing=set().union(*(live_in[s] for s in block.successors))
        live=set(outgoing)
        for inst in reversed(block.instructions):
            live.update(roots[inst.index]);uses,writes=facts[inst.index]
            if writes&live:live.difference_update(writes);live.update(uses)
        if live!=live_in[bid]:
            live_in[bid]=live
            for parent in block.predecessors:
                if parent not in queued:queue.append(parent);queued.add(parent)
        live_out[bid]=outgoing
    selected=set()
    for block in cfg.blocks:
        live=set(live_out[block.id])
        for inst in reversed(block.instructions):
            live.update(roots[inst.index]);uses,writes=facts[inst.index]
            if writes&live:
                selected.add(inst.index);live.difference_update(writes);live.update(uses)
    return frozenset(selected)
