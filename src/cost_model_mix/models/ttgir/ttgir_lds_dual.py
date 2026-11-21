"""Proofs for b64 additive-offset LDS store pairs, independent of candidate ISA.

LowerLdSt moves proven additive register columns to immediate-offset groups.
Only pair consecutive packets within one such group. Never merge distinct
XOR base groups or overlapping lane addresses. Bank-degree alone does not
identify dual-instruction measurements: exact offset spacing and the full
bank-phase pattern must also agree with a controlled probe.
"""
from collections import Counter, defaultdict
from dataclasses import replace
from functools import lru_cache
from types import SimpleNamespace


_PAIR_FOR_GAP = {128: 'ds_write2_b64', 4096: 'ds_write2st64_b64'}
_PHASES = tuple(tuple(range(begin, begin+16)) for begin in range(0,64,16))


@lru_cache(maxsize=512)
def additive_groups(layout, mapping, registers, element_bytes):
    """Group (register, byte-immediate) only for directly additive columns."""
    varying = 0
    for axes in layout.bases[1:]:
        for column in axes:
            varying |= mapping.offset(column)
    cols = [mapping.offset(col) for col in layout.bases[0] if any(col)]
    additive = 0
    for i,col in enumerate(cols):
        if not (col & varying) and all(not (col & other) for j,other in enumerate(cols) if i != j):
            additive |= col
    groups = defaultdict(list)
    for register in registers:
        offset = mapping.offset(layout.apply(register))
        groups[offset & ~additive].append((register,(offset & additive)*element_bytes))
    return tuple(tuple(g) for g in groups.values())


def dual_store_opcode(a, b):
    """No base legalization or packet swapping is inferred."""
    coarse = _PAIR_FOR_GAP.get(abs(b-a))
    unit = 512 if coarse == 'ds_write2st64_b64' else 8
    if coarse is None or any(x < 0 or x % unit or x//unit >= 256 for x in (a,b)):
        return None
    return coarse


def b64_bank_route(addresses, phases):
    """Qualify the exact full-bank or interleaved half-bank probe class.

    A group of 16 lanes contributes two different dwords per lane. For
    degree two the same half-bank set must be used in all groups and waves;
    an unknown inter-wave rotation of subsets is not this measurement.
    """
    if phases != _PHASES or not addresses or len(addresses)%64 or any(a%8 for a in addresses):
        return None
    shape = None
    for base in range(0,len(addresses),64):
        for phase in phases:
            hist=[0]*32
            for lane in phase:
                word=(addresses[base+lane]//4)%32
                hist[word]+=1
                hist[(word+1)%32]+=1
            hist=tuple(hist)
            if shape is not None and hist != shape:
                return None
            shape=hist
    if shape == (1,)*32:
        return 1
    if shape == (2,2,0,0)*8:
        return 2
    return None


@lru_cache(maxsize=512)
def b64_pairs(layout, mapping, possible, element_bytes, waves, phases):
    """One (opcode, bank route, gap) per proved pair plus the unmerged count."""
    grouped = additive_groups(layout,mapping,possible,element_bytes)
    pairs = []
    single = 0
    addresses = {}

    def at(r):
        if r not in addresses:
            addresses[r]=tuple(mapping.offset(layout.apply(r,l,w))*element_bytes
                               for w in range(waves) for l in range(64))
        return addresses[r]

    for group in grouped:
        i = 0
        while i<len(group):
            r,a=group[i]
            if i+1<len(group):
                t,b=group[i+1]
                opcode=dual_store_opcode(a,b)
                if opcode:
                    left,right=at(r),at(t)
                    if (all(y-x == b-a for x,y in zip(left,right))
                            and len(set(left + right)) == len(left) + len(right)):
                        route=b64_bank_route(left,phases)
                        if route is not None:
                            pairs.append((opcode,route,abs(b-a)))
                            i+=2
                            continue
            i+=1
            single+=1
    return tuple(pairs),single


def qualified_stores(hw, layout, mapping, registers, element_bytes):
    """Price only probe-matched pairs; send every other packet to singles."""
    import json
    from ..bank_conflicts import phase_rows
    from .ttgir_hardware import Plan
    from .ttgir_issue_scope import assign_work

    available=getattr(hw.cal,'lds_b64_dual',{})
    waves=hw.p.warps
    if not any(k[-1]==waves for k in available):
        return Plan(),len(registers)
    rows,_=phase_rows(hw.cal,'ds_write_b64')
    phases=tuple(tuple(row) for row in json.loads(rows[0]['phase_groups'])) if rows else ()
    pairs,single=b64_pairs(layout,mapping,registers,element_bytes,waves,phases)
    out=Plan()
    for (opcode,degree,gap), count in Counter(pairs).items():
        measured=available.get((opcode,degree,gap,waves))
        if measured is None or count>measured.max_requests:
            single+=2*count
            continue
        # Use the identical independently measured opcode's per-wave front
        # issue price; its old bank/spacing service is NOT reused here.
        inst=SimpleNamespace(opcode=opcode,kind='lds_store',width=16,operands='')
        issue=hw.cal.price(inst,conflict=degree)
        if issue is None:
            single+=2*count
            continue
        service=count*measured.service_ticks
        enqueues=count*waves*issue.interval
        evidence=replace(issue,latency=measured.tail_ticks+measured.service_ticks,
             service_interval=measured.service_ticks/waves,source=measured.source,
             evidence='qualified_b64_dual_store',
             notes='Same-bank 128 B gap, full bank phase in each Wave64; measured coherent cohort; independent opcode issue.')
        plan=Plan(latency=max(service+measured.tail_ticks,count*issue.interval),
                  demand={'LGKM':enqueues,'LDS_MEMORY':service},issue_demand={'LGKM':enqueues},
                  issue_scope='simd_issue',service_scope='cu_shared',counter='lgkm',
                  lds_completion_tail=measured.tail_ticks)
        plan.lookups.append({'primitive':opcode,'kind':'lds_store','inferred_instructions_per_wave':count,
                             'issued_waves':waves,'price':evidence.as_dict(),
                             'inference':'TTGIR-proven additive two-address packet; not candidate ISA',
                             'notes':evidence.notes})
        plan.geometry.append({'qualified_lds_dual':{'gap_bytes':gap,'wave_count':waves,
             'physical_bank_degree':degree,'requests_per_wave':count,'cu_service_ticks':service,
             'reference':measured.source}})
        assign_work(plan,{w:1. for w in range(waves)})
        out.add(plan,serial=False)
    out._issue_scope_ready=True
    return out,single
