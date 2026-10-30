import os,json,time
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json
print(json.dumps({'pid':os.getpid()}),flush=True)
pool=read_json('data/prepared/pools/hard81-restored-v2/manifest.json');gid='00b58a2c5dec66103ae37a36b4bc91b4cb09bfb5fd408c9795f86023c4b3de94'
g=next(g for g in pool['groups'] if g['id']==gid);r=read_json(g['request'])
old=read_json('predictions/latency-20261030-hard81-mix-v9/predictions/mix/'+gid+'.json')
m=Predictor(read_json('configs/native-ranking-v1.json')['prediction'])
start=time.perf_counter();new=m.score_candidate(r,r['candidates'][0],'isa');elapsed=time.perf_counter()-start
before=old['candidate_scores']['isa'][r['candidates'][0]['id']]
print(json.dumps({'seconds':elapsed,'old_seconds':before.get('analysis_seconds'),'old_status':before['status'],'new_status':new['status'],'old_score':before['score'],'new_score':new['score'],'reason':new.get('reason')}),flush=True)
assert before['status']==new['status'] and before['score']==new['score'] and before.get('comparability_key')==new.get('comparability_key')
