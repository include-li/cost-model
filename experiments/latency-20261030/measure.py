import argparse,json,time,cProfile,resource
from pathlib import Path
from cost_model_mix.api import Predictor
p=argparse.ArgumentParser();p.add_argument('--request',required=True);p.add_argument('--output',required=True);p.add_argument('--limit',type=int);p.add_argument('--profile',action='store_true');p.add_argument('--mode',default='mix');a=p.parse_args()
out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
config=json.load(open('/home/li/dcu/cost-model-mix/configs/native-ranking-v1.json'))['prediction']
r=json.load(open(a.request))
if a.limit:r['candidates']=r['candidates'][:a.limit]
t=time.perf_counter();model=Predictor(config);init=time.perf_counter()-t
with (out/'events.jsonl').open('w') as events:
 def observe(e):
  events.write(json.dumps(dict(e,t=time.perf_counter()-start))+'\n');events.flush()
 model.score_observer=observe
 prof=cProfile.Profile();start=time.perf_counter()
 if a.profile:prof.enable()
 result=model.predict(r,a.mode)
 if a.profile:prof.disable();prof.dump_stats(str(out/'profile.pstats'))
 elapsed=time.perf_counter()-start
model.score_observer=None
t=time.perf_counter();(out/'prediction.json').write_text(json.dumps(result));serialization=time.perf_counter()-t
summary={k:result.get(k) for k in ('selected_candidate','candidate_count','calls','analysis_counts','status')}
summary.update(end_to_end_seconds=elapsed,initialization_seconds=init,serialization_seconds=serialization,maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,profiled=a.profile)
(out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary),flush=True)
