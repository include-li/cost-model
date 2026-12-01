"""Audit source-only initializer/control bindings before full pool scoring."""
import argparse
import json
from pathlib import Path

from cost_model_ttgir.api import Predictor
from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.budget import analysis_budget
from cost_model_ttgir.scoring import _caller
from cost_model_ttgir.core.source import check_control
from cost_model_ttgir.models.static_memory import bind
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator
from cost_model_ttgir.models.grid_domain import coordinates
from cost_model_ttgir.models.ttgir.abstract_addresses import evaluate

parser=argparse.ArgumentParser();parser.add_argument('facts',type=Path);parser.add_argument('--pools',type=Path,required=True);args=parser.parse_args()
pools=args.pools
index={row['operator']:row for row in json.loads((pools/'index.json').read_text())}
manifest=json.loads((args.facts/'manifest.json').read_text());predictor=Predictor(prediction_config())
for name,entry in manifest['operators'].items():
    facts=json.loads(Path(entry['path']).read_text())
    if not facts['buffers']:continue
    request=json.loads((pools/'requests'/(name+'.json')).read_text())
    candidate=next(row for row in request['candidates'] if row['id']==index[name]['baseline_id'])
    instance=dict(request['instance'],source_constant_buffers=facts['buffers'])
    result={'operator':name,'buffers':list(facts['buffers']),'stages':[]}
    try:
        with analysis_budget(8):
            model=predictor.model;stages,_,_=_caller(model,candidate['ttgir'],instance)
            for record,bound,grid in stages:
                program=model.program(record)
                row={'constant_arguments':list(bound.get('constant_arguments',{}))}
                result['stages'].append(row)
                ev=Evaluator(program,bound.get('sizes',{}),coordinates(None,grid),grid,static_memory=bind(bound))
                row['loops']=[{'line':op.source_line,'count':ev.loop_count(op)[0],
                    'bounds':[{'name':v.name,'strict':str(ev.evaluate(v))[:160],'structural':str(evaluate(ev,v))[:160]} for v in op.bounds]}
                    for op in program.operations if op.opcode in ('scf.for','scf.while')]
                check_control(program,bound,grid)
                row['control']='accepted'
    except Exception as error:result['gap']=type(error).__name__+': '+str(error)
    print(json.dumps(result),flush=True)
