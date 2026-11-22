"""Serial frozen-pool evaluation, with a real process-group wall deadline.

The worker never opens truth/measurement files. An interrupted score remains
incomplete, and an outer timeout stops the queue for renewed analysis.
"""
import argparse
import faulthandler
import gzip
import json
import os
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time


CASES=[
    ('gdn_m45','d575e7d4f36446835781e5e734144d9c9c8b35b688739e6cc93e49836a3ec996'),
    ('hc_head_s09','4621fb51cfb971d97626c74507affedd36ed66d4ef382e158223ee6eb4eb0b0d'),
    ('rwkv_k4096','c81b2b64e8f5934e16c83f259dfda9cdbc62616647888537d45b7d8e00a6e74e'),
    ('rwkv_k16384','4af698a17a68a4acaf95e62cb0ee0ffc5c12b0ca36fb91c39073b62c617d4ebd'),
    ('decode_full4','6dec88fe725af5bee067590f35d46701d1ce55235e2506ead829779efac3f846'),
    ('prefill_full32','bf9658de16bef82a861e2a2598c223964d1933cee7e75f01683e77de5a32509c'),
]


def dump(path,value):
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False))
    temporary.replace(path)


def program_diagnostics(predictor,opened=None):
    opened=set(opened) if opened is not None else None
    rows=[]
    for program in predictor.models['ttgir'].program_cache.values():
        if opened is not None and not any(str(path) in opened for path in program.paths):continue
        rows.append({'symbol':program.symbol,'hashes':program.hashes,
            'compile_analysis':getattr(program,'compile_analysis_stats',{}),
            'physical_mechanisms':getattr(program,'physical_mechanism_stats',{}),
            'compile_proofs':getattr(program,'compile_proof_stats',{}),
            'runtime_geometry':getattr(program,'runtime_geometry_stats',{}),
            'coordinate_dependencies':getattr(program,'coordinate_dependency_stats',{}),
            'packet_templates':getattr(program,'packet_template_stats',{}),
            'loop_summaries':getattr(program,'loop_summary_diagnostics',{})})
    return rows


def worker(args):
    model_root=args.root/'model';sys.path.insert(0,str(model_root/'src'))
    before=time.perf_counter()
    from cost_model_mix.api import Predictor
    from cost_model_mix._resources import prediction_config
    import cost_model_mix.core.source as scoring
    original_stage=scoring.score_stage
    def traced_stage(*values,**options):
        try:return original_stage(*values,**options)
        except Exception as error:
            # Formatting source lines would make linecache read this
            # diagnostic tool under the model's input firewall. Stack
            # metadata is already in memory and needs no additional reads.
            frames=[];frame=sys.exc_info()[2]
            while frame is not None:
                code=frame.tb_frame.f_code
                frames.append({'file':code.co_filename,'line':frame.tb_lineno,'function':code.co_name})
                frame=frame.tb_next
            print('analysis_exception',json.dumps({'type':type(error).__name__,'reason':str(error),'frames':frames}),file=sys.stderr,flush=True)
            model=values[0] if values else None
            for program in getattr(model,'program_cache',{}).values():
                diagnostics=getattr(program,'loop_summary_diagnostics',None)
                if diagnostics:print('loop_summary_diagnostics',json.dumps(diagnostics,sort_keys=True),file=sys.stderr,flush=True)
            raise
    scoring.score_stage=traced_stage
    imported=time.perf_counter()
    destination=args.root/'results'/args.case/args.output_mode
    destination.mkdir(parents=True,exist_ok=False)
    scores=(destination/'scores.jsonl').open('w')
    events=(destination/'events.jsonl').open('w')
    profiles=(destination/'profiles.jsonl').open('w')
    stack_log=(destination/'analysis-stacks.log').open('w')
    faulthandler.enable(file=stack_log,all_threads=True)
    # The external observer signals only at its five-minute checkpoint. Avoid
    # a watchdog C thread traversing rapidly changing Python 3.10 frames.
    # unregister restores the previous handler. A checkpoint can race result
    # export, so its previous disposition must ignore late diagnostic signals.
    signal.signal(signal.SIGUSR1,signal.SIG_IGN)
    faulthandler.register(signal.SIGUSR1,file=stack_log,all_threads=False)
    class Observed(Predictor):
        def _score_candidate(self,request,candidate,layer,**kwargs):
            row=super()._score_candidate(request,candidate,layer,**kwargs)
            scores.write(json.dumps({'candidate':candidate['id'],'layer':layer,'row':row},allow_nan=False)+'\n');scores.flush()
            if layer=='ttgir':
                profiles.write(json.dumps({'candidate':candidate['id'],'programs':program_diagnostics(self,row.get('opened_files',[]))},allow_nan=False)+'\n');profiles.flush()
            if row.get('reason_code') in ('execution_failure','execution_timeout','input_firewall_rejected'):
                raise RuntimeError('Representative stopped for analysis after model execution failure: '+str(row.get('reason')))
            return row
    predictor=Observed(prediction_config())
    initialized=time.perf_counter()
    dump(destination/'identity.json',{'code_hash':predictor.code_hash,'config_hash':predictor.config_hash,
        'config':predictor.config,'pid':os.getpid(),'import_seconds':imported-before,
        'initialization_seconds':initialized-imported,'started_unix':time.time(),
        'stack_dump_trigger':'SIGUSR1 main-thread snapshot'})
    def observe(event):
        events.write(json.dumps(dict(event,at_seconds=time.perf_counter()-initialized))+'\n');events.flush()
    predictor.score_observer=observe
    request=json.loads((args.inputs/'pools'/dict(CASES)[args.case]/'request.json').read_text())
    try:
        result=predictor.predict(request,mode='mix',output_mode=args.output_mode)
    finally:
        faulthandler.unregister(signal.SIGUSR1);faulthandler.disable();stack_log.close()
    selected=time.perf_counter()
    dump(destination/'analysis-diagnostics.json',program_diagnostics(predictor))
    with gzip.open(destination/'prediction.json.gz','wt') as f:json.dump(result,f,allow_nan=False)
    scores.close();events.close();profiles.close()
    summary={k:result.get(k) for k in ['selected_candidate','best_candidate_set','selection_layer','calls','analysis_counts',
        'unjudged_layouts','full_pool_optimality_supported','code_hash','config_hash','analysis_seconds']}
    summary.update(status='completed',case=args.case,pool=dict(CASES)[args.case],output_mode=args.output_mode,
        first_selection_seconds=selected-initialized,outer_worker_seconds=time.perf_counter()-before,
        maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,candidate_count=len(request['candidates']))
    dump(destination/'summary.json',summary)
    print(json.dumps(summary),flush=True)


def controller(args):
    args.root.mkdir(exist_ok=True,parents=True)
    results=[];chosen=list(dict.fromkeys(args.cases.split(','))) if args.cases else [name for name,_ in CASES]
    for name in chosen:
        pool=dict(CASES)[name]
        destination=args.root/'results'/name/args.output_mode
        if (destination/'summary.json').exists():
            raise RuntimeError('Refusing to overwrite completed evaluation '+str(destination))
        logs=args.root/'logs';logs.mkdir(exist_ok=True)
        command=[sys.executable,__file__,'--worker','--root',str(args.root),'--inputs',str(args.inputs),
                 '--case',name,'--output-mode',args.output_mode]
        start=time.monotonic()
        with (logs/(name+'-'+args.output_mode+'.log')).open('w') as log:
            process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            dump(args.root/'active.json',dict(case=name,pool=pool,pid=process.pid,output_mode=args.output_mode,started_unix=time.time(),deadline_seconds=args.timeout))
            timed_out=False
            try:code=process.wait(timeout=args.timeout)
            except subprocess.TimeoutExpired:
                timed_out=True
                os.killpg(process.pid,signal.SIGTERM)
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()
                code=process.returncode
        result=dict(case=name,pool=pool,exit_code=code,timed_out=timed_out,outer_seconds=time.monotonic()-start)
        if (destination/'summary.json').exists():result['summary']=json.loads((destination/'summary.json').read_text())
        results.append(result);dump(args.root/('run-results-'+args.output_mode+'.json'),results)
        if timed_out:break
    status='stopped_for_timeout_analysis' if any(r['timed_out'] for r in results) else 'execution_failed' if any(r['exit_code'] for r in results) else 'completed'
    dump(args.root/('terminal-'+args.output_mode+'.json'),dict(status=status,results=results))
    if status!='completed':raise SystemExit(1)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--inputs',type=Path,default=Path('/work/random-layout-cost-model-20261105'))
    parser.add_argument('--output-mode',choices=('fast','evidence'),default='fast')
    parser.add_argument('--timeout',type=int,default=1800)
    parser.add_argument('--cases',default='')
    parser.add_argument('--worker',action='store_true');parser.add_argument('--case')
    args=parser.parse_args()
    if not 0<args.timeout<=1800:parser.error('Each case must be bounded by at most 1800 seconds')
    if args.worker:worker(args)
    else:controller(args)
