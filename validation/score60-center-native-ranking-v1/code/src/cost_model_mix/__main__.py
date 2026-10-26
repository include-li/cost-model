"""Public CLI. Benchmark modules are imported only by benchmark commands."""
import argparse, json, sys
from pathlib import Path
from .storage import read_json, write_json
from .configuration import STRATEGIES, resolve_strategy, validate_modes

def main():
    p=argparse.ArgumentParser(prog='cost-model-mix');sub=p.add_subparsers(dest='command',required=True)
    for name in ['build-candidate-pool','predict','evaluate','run-suite','predict-suite-group']:
        q=sub.add_parser(name);q.add_argument('--config',required=True);q.add_argument('--output',required=True)
        q.add_argument('--selection-strategy',choices=STRATEGIES,help='explicit legacy pairwise / independent candidate scoring switch')
        if name=='build-candidate-pool':q.add_argument('--limit',type=int)
        if name in ('predict','predict-suite-group'):q.add_argument('--request',required=True)
        if name=='predict':q.add_argument('--mode')
        if name=='predict-suite-group':q.add_argument('--modes',required=True)
        if name in ('evaluate','run-suite'):q.add_argument('--pool',required=True)
        if name=='evaluate':q.add_argument('--predictions',required=True)
        if name=='run-suite':q.add_argument('--modes')
    a=p.parse_args();config=read_json(a.config)
    if a.selection_strategy:config['prediction']['selection_strategy']=a.selection_strategy
    strategy=resolve_strategy(config['prediction'],a.selection_strategy)
    if a.command=='build-candidate-pool':
        from .benchmark.pool import build
        result=build(config['data'],a.output,a.limit,selection_strategy=strategy)
    elif a.command in ('predict','predict-suite-group'):
        from .api import Predictor
        predictor=Predictor(config['prediction']);request=read_json(a.request)
        if a.command=='predict':
            result=predictor.predict(request,a.mode);write_json(a.output,result)
            keys=('request_id','mode','selection_strategy','comparison_count','calls','best_candidate_set')
            if strategy=='independent-score':keys+=('selected_candidate','selection_layer')
            result={k:result[k] for k in keys}
        else:
            modes=validate_modes(a.modes,strategy);result={};failed=False
            for mode in modes:
                try:
                    prediction=predictor.predict(request,mode);write_json(Path(a.output)/mode/(request['id']+'.json'),prediction)
                    result[mode]={'calls':prediction['calls'],'comparisons':prediction['comparison_count']}
                except Exception as exc:
                    result[mode]={'error':str(exc)};failed=True
            print(json.dumps(result,ensure_ascii=False));return int(failed)
    elif a.command=='evaluate':
        if strategy=='independent-score':
            from .benchmark.selection_evaluate import evaluate
        else:
            from .benchmark.evaluate import evaluate
        result=evaluate(a.pool,a.predictions,a.output,config['evaluation'])
        if strategy=='pairwise':
            result={'quality_targets_met':result['quality_targets_met'],'models':{k:{x:v[x] for x in ('macro_accuracy','macro_coverage','quality_targets_met')} for k,v in result['models'].items()},'data_preparation':result['data_preparation']}
        else:result={k:result[k] for k in ('quality_targets_met','models','data_preparation')}
    else:
        from .benchmark.suite import run
        result=run(a.pool,a.config,a.output,validate_modes(a.modes,strategy) if a.modes else None,selection_strategy=a.selection_strategy)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return int(a.command=='run-suite' and not result.get('successful',False))
if __name__=='__main__':sys.exit(main())
