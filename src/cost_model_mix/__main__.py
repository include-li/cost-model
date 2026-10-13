"""Public CLI. Benchmark modules are imported only by benchmark commands."""
import argparse, json, sys
from pathlib import Path
from .storage import read_json, write_json

def main():
    p=argparse.ArgumentParser(prog='cost-model-mix');sub=p.add_subparsers(dest='command',required=True)
    for name in ['build-candidate-pool','predict','evaluate','run-suite','predict-suite-group']:
        q=sub.add_parser(name);q.add_argument('--config',required=True);q.add_argument('--output',required=True)
        if name=='build-candidate-pool':q.add_argument('--limit',type=int)
        if name in ('predict','predict-suite-group'):q.add_argument('--request',required=True)
        if name=='predict':q.add_argument('--mode')
        if name=='predict-suite-group':q.add_argument('--modes',required=True)
        if name in ('evaluate','run-suite'):q.add_argument('--pool',required=True)
        if name=='evaluate':q.add_argument('--predictions',required=True)
        if name=='run-suite':q.add_argument('--modes')
    a=p.parse_args();config=read_json(a.config)
    if a.command=='build-candidate-pool':
        from .benchmark.pool import build
        result=build(config['data'],a.output,a.limit)
    elif a.command in ('predict','predict-suite-group'):
        from .api import Predictor
        predictor=Predictor(config['prediction']);request=read_json(a.request)
        if a.command=='predict':
            result=predictor.predict(request,a.mode);write_json(a.output,result)
            result={k:result[k] for k in ('request_id','mode','comparison_count','calls','best_candidate_set')}
        else:
            modes=a.modes.split(',');result={};failed=False
            for mode in modes:
                try:
                    prediction=predictor.predict(request,mode);write_json(Path(a.output)/mode/(request['id']+'.json'),prediction)
                    result[mode]={'calls':prediction['calls'],'comparisons':prediction['comparison_count']}
                except Exception as exc:
                    result[mode]={'error':str(exc)};failed=True
            print(json.dumps(result,ensure_ascii=False));return int(failed)
    elif a.command=='evaluate':
        from .benchmark.evaluate import evaluate
        result=evaluate(a.pool,a.predictions,a.output,config['evaluation'])
        result={'quality_targets_met':result['quality_targets_met'],'models':{k:{x:v[x] for x in ('macro_accuracy','macro_coverage','quality_targets_met')} for k,v in result['models'].items()},'data_preparation':result['data_preparation']}
    else:
        from .benchmark.suite import run
        result=run(a.pool,a.config,a.output,a.modes.split(',') if a.modes else None)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(a.command=='run-suite' and not result.get('successful',False))
if __name__=='__main__':sys.exit(main())
