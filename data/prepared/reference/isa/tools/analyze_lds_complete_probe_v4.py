#!/usr/bin/env python3
"""Complete native LDS burst + true RAW evidence, with explicit closure gates."""
import argparse,csv,json,re,statistics,hashlib
from pathlib import Path
from collections import Counter,defaultdict
from analyze_lds_native_burst import audit_assembly,stats

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def analyze(directory):
 d=Path(directory);protocol_path=d/'lds_native_complete_protocol.json';p=json.loads(protocol_path.read_text());issues=[];outputs=[]
 if sha(d/'probe.cpp')!=p['source_sha256']:issues.append('Native producer changed from fixed protocol')
 if p.get('independent_of_operator_timings') is not True or p.get('operator_timing_inputs'):issues.append('Not independent primitive protocol')
 for descriptor in p['descriptors']:
  op=descriptor['opcode']
  for degree in p['nominal_bank_degrees']:
   tag=op+'_c'+str(degree);local=[];cf=d/'results'/(tag+'.csv');af=d/'build'/(tag+'.s')
   for status in [d/'logs'/(tag+'.compile.exit_code'),d/'logs'/(tag+'.asm.exit_code'),d/'results'/(tag+'.exit_code')]:
    if not status.exists() or status.read_text().strip()!='0':local.append('Stage incomplete/nonzero: '+str(status))
   assembly=audit_assembly(af,op) if af.exists() else {'issues':['Native ISA missing']};local.extend(assembly['issues']);seen=Counter();groups=defaultdict(list)
   if cf.exists():
    with cf.open(newline='') as f:
     for row in csv.DictReader(f):
      try:
       n=int(row['N']);waves=int(row['waves']);rep=int(row['repeat']);wave=int(row['wave']);mode=row['mode']
       if row['opcode']!=op or int(row['degree'])!=degree or n not in p['batch_lengths'] or waves not in p['waves'] or not (0<=rep<p['repeats'] and 0<=wave<waves) or mode not in ('test','control'):local.append('Unexpected raw burst identity');continue
       if row['correct']!='1':local.append('Independent burst correctness failed')
       seen[n,waves,rep,wave,mode]+=1;groups[n,waves,wave,mode].append((int(row['issue_cycles']),int(row['completion_cycles'])))
      except (KeyError,ValueError):local.append('Malformed burst sample')
   else:local.append('Burst samples missing')
   expected={(n,waves,rep,wave,mode):1 for n in p['batch_lengths'] for waves in p['waves'] if waves*64<=p['max_threads_by_words'][str(descriptor['words'])] for rep in range(p['repeats']) for wave in range(waves) for mode in ('test','control')}
   if dict(seen)!=expected:local.append('Complete declared burst fixture closure failed')
   raw_file=d/'results'/(tag+'.raw.csv');raw={};raw_report=None
   if not descriptor['write']:
    if raw_file.exists():
     with raw_file.open(newline='') as f:
      for row in csv.DictReader(f):
       try:
        rep=int(row['repeat']);mode=row['mode']
        if row['opcode']!=op or int(row['degree'])!=degree or int(row['iterations'])!=p['raw_iterations'] or not 0<=rep<p['repeats'] or mode not in ('test','control'):local.append('Unexpected RAW identity');continue
        if row['correct']!='1':local.append('Dependent address/output correctness failed')
        if (rep,mode) in raw:local.append('Duplicate RAW sample')
        raw[rep,mode]=int(row['cycles'])
       except (KeyError,ValueError):local.append('Malformed RAW sample')
    else:local.append('Dependent RAW samples missing')
    expected_raw={(r,m) for r in range(p['repeats']) for m in ('test','control')}
    if set(raw)!=expected_raw:local.append('Complete dependent RAW sample closure failed')
    text=af.read_text() if af.exists() else ''
    reads=re.findall(r'CMOP_NATIVE_DS_RAW_READ_BEGIN(.*?)CMOP_NATIVE_DS_RAW_READ_END',text,re.S);controls=re.findall(r'CMOP_NATIVE_CTRL_XOR_BEGIN(.*?)CMOP_NATIVE_CTRL_XOR_END',text,re.S)
    read_ops=[re.findall(r'^\s*((?:ds|v|s)_[\w]+)\b',s,re.M) for s in reads];ctrl_ops=[re.findall(r'^\s*((?:ds|v|s)_[\w]+)\b',s,re.M) for s in controls]
    if read_ops!=[[op,'s_waitcnt']]:local.append('Exact one-load native RAW feedback body not verified: '+str(read_ops))
    if ctrl_ops!=[['v_xor_b32','v_xor_b32','s_waitcnt']]:local.append('Exact two-XOR dependent control not verified: '+str(ctrl_ops))
    deltas=[(raw[r,'test']-raw[r,'control'])/p['raw_iterations'] for r in range(p['repeats'])] if set(raw)==expected_raw else []
    raw_report={'csv':str(raw_file),'csv_sha256':sha(raw_file) if raw_file.exists() else None,'samples':len(raw),'native_read_ops':read_ops,'native_control_ops':ctrl_ops,'test_minus_control_per_load':stats(deltas) if deltas else None,'control_raw_latency_addition_required':2}
   summaries=[dict(N=n,waves=waves,wave=wave,mode=mode,issue=stats([x[0] for x in values]),completion=stats([x[1] for x in values])) for (n,waves,wave,mode),values in sorted(groups.items())]
   local=list(dict.fromkeys(local));outputs.append(dict(opcode=op,nominal_bank_degree=degree,fixture=tag,descriptor=descriptor,verified=not local,issues=local,raw_sha256=sha(cf) if cf.exists() else None,expected_sample_count=len(expected),actual_sample_count=sum(seen.values()),assembly=assembly,dependent_raw=raw_report,statistics=summaries));issues.extend(tag+': '+x for x in local)
 return dict(schema='bw1000-independent-native-complete-lds-evidence-v4',operator_timings_read=False,protocol_sha256=sha(protocol_path),producer_sha256=sha(d/'probe.cpp'),complete=not issues,issues=issues,ops=outputs,interpretation='Uniform issue/completion domains for every actual corpus DS read/write opcode. RAW = true load-address feedback minus two-XOR identity control plus separately measured XOR latency. Missing phase maps remain nominal scenes, never exact operator bank proofs.')
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--output',required=True);a=p.parse_args();data=analyze(a.root);Path(a.output).write_text(json.dumps(data,indent=2)+'\n');print(json.dumps({k:v for k,v in data.items() if k!='ops'},indent=2)[:3900]);return 0 if data['complete'] else 1
if __name__=='__main__':raise SystemExit(main())
