"""Measured, shape-qualified same-bank b64 dual-store cohort service."""
from dataclasses import dataclass
import csv
import json
import re
from statistics import median


@dataclass(frozen=True)
class DualService:
    # Shared CU service for one extra dual packet PER participating wave.
    service_ticks: float
    tail_ticks: float
    max_requests: int
    source: str


def load_b64_dual(root, device, hashes, sha256, error):
    """Validate raw controls and emitted immediate counts before use.

    Do not infer a wave-1 slope from the irregular-startup sample, and
    never inherit a failed ST64 or different-spacing cohort.
    """
    path=root/'manifest.json'
    if not path.is_file() or str(device.get('gcnArchName','gfx936')).split(':',1)[0]!='gfx936':
        return {}
    m=json.loads(path.read_text())
    if (m.get('schema')!='gfx936-qualified-same-bank-dual-store-v1' or m.get('operator_timing_inputs')!=[]
            or m.get('gfx_arch')!='gfx936' or m.get('wave_lanes')!=64
            or m.get('opcode')!='ds_write2_b64' or m.get('offset_gap_bytes')!=128
            or m.get('bank_route')!='b64_full_32_banks_each_phase'
            or set(m.get('inputs_sha256',{}))!={'probe.cpp','samples.csv','emitted.s'}):
        raise error('Unsupported DS2 physical probe contract')
    for name, expected in m['inputs_sha256'].items():
        got=sha256(root/name)
        if got!=expected:
            raise error('DS2 source/assembly/sample mismatch: '+name)
        hashes['qualified_b64_dual/'+name]=got
    hashes['qualified_b64_dual/manifest']=sha256(path)
    assembly=(root/'emitted.s').read_text()
    timed=re.findall(r'CMOP_NATIVE_DS_BURST_BEGIN(.*?)CMOP_NATIVE_DS_BURST_END',assembly,re.S)
    counts=[]
    for t in timed:
        rows=re.findall(r'ds_write2_b64\s+[^\r\n]*?offset0:(\d+)\s+offset1:(\d+)',t)
        if not rows or any(int(b)-int(a)!=16 for a,b in rows):
            raise error('A qualified DS2 burst is not the expected same-bank immediate sequence')
        counts.append(len(rows))
    if not {1,4,8}.issubset(set(counts)):
        raise error('DS2 emitted burst domain incomplete')
    table={}
    waves=(1,2,4); sizes=(1,4,8); reps=12
    if (m.get('waves')!=list(waves) or m.get('requests')!=list(sizes)
            or m.get('qualified_waves')!=[2,4] or m.get('repeats')!=reps):
        raise error('Wrong DS2 wave/length/paired-control domain')
    with (root/'samples.csv').open(newline='') as f:
        for row in csv.DictReader(f):
            if (row['opcode']!='ds_write2_b64' or row['degree']!='1' or row['correct']!='1'):
                raise error('Unverified sample in DS2 probe')
            k=tuple(int(row[n]) for n in ('waves','N','repeat','wave'))+(row['mode'],)
            if k in table:
                raise error('Repeated DS2 sample coordinates')
            table[k]=int(row['completion_cycles'])
    expected={(w,n,r,i,mode) for w in waves for n in sizes for r in range(reps)
              for i in range(w) for mode in ('test','control')}
    if table.keys()!=expected:
        raise error('Incomplete paired samples for same-bank b64 dual store')
    results={}
    for w in (2,4):
        times=[max(median(table[w,n,r,i,'test']-table[w,n,r,i,'control'] for r in range(reps))
                   for i in range(w)) for n in sizes]
        first=(times[1]-times[0])/3
        second=(times[2]-times[1])/4
        if first!=second or first<=0 or times[0]<first:
            raise error('Qualified DS2 measured control-subtracted service is not affine')
        results[('ds_write2_b64',1,128,w)] = DualService(first,times[0]-first,8,
            'lds_dual_b64/samples.csv:matched-waves='+str(w))
    return results
