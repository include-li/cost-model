#!/usr/bin/env python3
"""All actual native LDS kinds: independent issue/service/RAW price types."""
import csv,json,statistics,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];D=ROOT/'calibration/lds-native-complete-885788';E=ROOT/'calibration/lds_native_complete_evidence-885788.json'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def slope(xs,ys):
 xm=statistics.mean(xs);ym=statistics.mean(ys)
 return sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/sum((x-xm)**2 for x in xs)
def main():
 evidence=json.loads(E.read_text());assert evidence['complete'] and not evidence['operator_timings_read'];control_path=ROOT/'calibration/lds-native-complete-v2/raw_control_price.json';control=json.loads(control_path.read_text());assert control['independent_of_operator_timings'] and sha(control['source_table'])==control['source_table_sha256'];add=2*control['price']['latency'];ops={}
 for record in evidence['ops']:
  op=record['opcode'];degree=record['nominal_bank_degree'];tag=record['fixture'];csv_path=D/'results'/(tag+'.csv');assert sha(csv_path)==record['raw_sha256'];raw={}
  with csv_path.open(newline='') as f:
   for r in csv.DictReader(f):
    if r['waves']=='1':raw[int(r['N']),int(r['repeat']),r['mode']]=(int(r['issue_cycles']),int(r['completion_cycles']))
  delta={n:[(raw[n,k,'test'][0]-raw[n,k,'control'][0],raw[n,k,'test'][1]-raw[n,k,'control'][1]) for k in range(48)] for n in (1,2,4,8,16)}
  issue=statistics.median(slope([1,2,4],[delta[n][k][0] for n in (1,2,4)]) for k in range(48));service=statistics.median(slope([4,8,16],[delta[n][k][1] for n in (4,8,16)]) for k in range(48));assert issue>0 and service>0,(tag,issue,service)
  curve=[[n,statistics.median(x[0] for x in delta[n])] for n in (1,2,4,8,16)];monotone=all(b[1]>=a[1] for a,b in zip(curve,curve[1:]));dependent=record['dependent_raw']
  latency=dependent['test_minus_control_per_load']['median']+add if dependent else statistics.median(x[1] for x in delta[1]);assert latency>0,(tag,latency)
  row=dict(latency=latency,latency_metric='true_native_load_wait_address_feedback_increment_plus_measured_control' if dependent else 'single_request_native_store_completion',issue_interval=issue,completion_service_interval=service,issue_batch_cycles=curve if monotone else [],raw_issue_batch_cycles=curve,completion_batch_cycles=[[n,statistics.median(x[1] for x in delta[n])] for n in (1,2,4,8,16)],bank_conflict=degree,waves_measured=1,source=str(csv_path),source_sha256=sha(csv_path),native_asm=record['assembly']['path'],native_asm_sha256=record['assembly']['sha256'],notes='Exact corpus opcode, fixed predeclared native metric domains and all 48 paired repeats. Mandatory RAW waits, poisoned output checks, register-feasible launch bounds and complete fixture gates. Core phases proven; absent byte/dual/b96 maps remain nominal scenes, not observed operator routing.')
  if dependent:row.update(raw_source=dependent['csv'],raw_source_sha256=dependent['csv_sha256'])
  ops.setdefault(op,{'bank_profiles':{}})['bank_profiles'][str(degree)]=row
 inventory_path=ROOT/'calibration/lds_domain_full_corpus_inventory.json';inventory=json.loads(inventory_path.read_text());assert set(ops)==set(inventory['opcode_counts']);assert all(set(v['bank_profiles'])=={'1','2','4','8'} for v in ops.values())
 sources={'evidence':E,'producer':Path(__file__).resolve(),'analyzer':ROOT/'tools/analyze_lds_complete_probe_v4.py','protocol':D/'lds_native_complete_protocol.json','measurement_source':D/'probe.cpp','raw_control':control_path,'raw_control_measurements':Path(control['source_table']),'opcode_inventory':inventory_path}
 output={'schema':'bw1000-independent-native-lds-price-v3','independent_of_operator_timings':True,'job_id':885788,'derivation':'Every actual corpus DS opcode. Uniform paired issue N=1/2/4 and completion service N=4/8/16 fits; load RAW from verified native load/wait/address feedback minus two-XOR control plus separately measured register XOR RAW. Store latency from native single-request completion. No operator results loaded.','ops':ops}
 for field,p in sources.items():output[field]=str(p);output[field+'_sha256']=sha(p)
 destination=ROOT/'calibration/lds_native_burst_prices.json';previous=ROOT/'calibration/lds-native-conflict-885703/prices-seven-opcodes-v14.json'
 if not previous.exists():previous.write_bytes(destination.read_bytes())
 destination.write_text(json.dumps(output,indent=2)+'\n')
 print(json.dumps({'opcode_count':len(ops),'profiles':sum(len(x['bank_profiles']) for x in ops.values()),'native_burst_rows':sum(r['actual_sample_count'] for r in evidence['ops']),'native_raw_rows':sum(r['dependent_raw']['samples'] for r in evidence['ops'] if r['dependent_raw']),'measured_control_latency_per_iteration':add,'operator_timings_read':False},indent=2))
if __name__=='__main__':main()
