"""Bounded CPU profile of one already-frozen candidate, not a new quality run."""
import cProfile
import json
from pathlib import Path
import pstats
import time
from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config

name='conv2d'
root=Path('/work/full-layout-e2e-20261113')
prediction=json.loads((root/'cost-reconstruction-r7/campaign'/name/'prediction.json').read_text())
request=json.loads((root/'cost-reconstruction-pools55/requests'/f'{name}.json').read_text())
candidate=next(c for c in request['candidates'] if c['id']==prediction['selected_candidate'])
config=prediction_config();config['analysis_timeouts_by_layer']={'ttgir':20,'isa':20}
predictor=Predictor(config)
profile=cProfile.Profile();started=time.monotonic()
profile.enable()
result=predictor.score_candidate(request,candidate,'isa',output_mode='fast')
profile.disable()
stats=pstats.Stats(profile)
items=[]
for (file,line,function),(cc,nc,total,cumulative,callers) in stats.stats.items():
    if 'cost_model_mix' in file:
        items.append({'file':file.split('/src/')[-1],'line':line,'function':function,
                      'calls':nc,'self_seconds':total,'cumulative_seconds':cumulative})
out={'operator':name,'candidate':candidate['id'],'diagnostic_budget_seconds':20,
     'wall_seconds':time.monotonic()-started,'status':result['status'],
     'execution_status':result.get('execution_status'),'reason':result.get('reason'),
     'by_self':sorted(items,key=lambda r:-r['self_seconds'])[:12],
     'by_cumulative':sorted(items,key=lambda r:-r['cumulative_seconds'])[:16]}
print(json.dumps(out))
