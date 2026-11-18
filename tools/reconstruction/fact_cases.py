"""Serial mechanism diagnostics on frozen B0/selected/observed-best artifacts.

The diagnostic driver chooses identities outside prediction. No measured
latency or role is supplied to score_candidate or used to alter a price.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import time
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

parser=argparse.ArgumentParser();parser.add_argument('cases',type=Path);parser.add_argument('output',type=Path)
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
config=prediction_config();config['analysis_timeouts_by_layer']={'ttgir':180,'isa':180}
predictor=Predictor(config);rows=[]
pool=Path('/work/full-layout-e2e-20261113/cost-reconstruction-pools55/requests')
for case in json.loads(args.cases.read_text()):
    request=json.loads((pool/(case['operator']+'.json')).read_text())
    candidate=next(row for row in request['candidates'] if row['id']==case['candidate'])
    record=dict(case,code_hash=predictor.code_hash);started=time.monotonic()
    for layer in ('ttgir','isa'):
        result=predictor.score_candidate(request,candidate,layer,output_mode='fast')
        record[layer]=result
        if result.get('reason_code')=='runtime_data_dependent_control':break
    record['seconds']=time.monotonic()-started;rows.append(record)
    with gzip.open(args.output/'scores.json.gz','wt') as stream:json.dump(rows,stream)
    print(json.dumps({'operator':case['operator'],'role':case['role'],'seconds':record['seconds'],
        **{layer:{key:record.get(layer,{}).get(key) for key in ('status','score','reason_code','reason')}
           for layer in ('ttgir','isa')}}),flush=True)
(args.output/'complete.json').write_text(json.dumps({'cases':len(rows),'code_hash':predictor.code_hash,
    'execution_failures':sum(result.get('execution_status')=='failed' for row in rows for layer in ('ttgir','isa')
                             for result in [row.get(layer,{})])}))
