#!/usr/bin/env python3
"""Independent first-selection latency: resident calibration, new candidate set.

One fresh model per group; no other mode or candidate-specific analysis warms
it. Request bytes/hash, validation, all analysis, selection and minimal JSON
return are timed. Detailed result serialization/write is measured separately.
"""
import argparse,hashlib,json,time,resource,gc,traceback,sys
from pathlib import Path
from cost_model_mix.api import Predictor


def minimal_evidence(result):
    out={k:v for k,v in result.items() if k not in ('candidate_scores','calibration_hashes')}
    out['candidate_scores']={layer:{cid:{k:row[k] for k in (
        'layer','status','score','execution_status','reason_code','reason','comparability_key',
        'witness_scores','cache_hit','analysis_invoked','analysis_source','model_conditions') if k in row}
        | {'stage_artifacts':[s.get('artifact_hashes',{}) for s in row.get('stages',[])]}
        for cid,row in rows.items()} for layer,rows in result['candidate_scores'].items()}
    out['calibration_identity']=hashlib.sha256(json.dumps(result.get('calibration_hashes',{}),sort_keys=True).encode()).hexdigest()
    return out


def main():
    p=argparse.ArgumentParser();p.add_argument('--pool',action='append',required=True);p.add_argument('--output',required=True)
    p.add_argument('--config',default='/home/li/dcu/cost-model-mix/configs/native-ranking-v1.json');p.add_argument('--mode',default='mix')
    a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    config=json.loads(Path(a.config).read_text())['prediction'];summary=[];failed=False
    for pool_name in a.pool:
        pool=json.loads(Path(pool_name).read_text())
        for group in pool['groups']:
            if group['status']!='ready':continue
            dest=out/group['id'];dest.mkdir()
            row={'pool':str(Path(pool_name).resolve()),'group_id':group['id'],'operator':group['operator'],
                 'workload':group.get('workload_id'),'mode':a.mode}
            try:
                t=time.perf_counter();model=Predictor(config);row['initialization_seconds']=time.perf_counter()-t
                # No candidate/layout-specific work from a previous group may
                # warm this first query. Keep resident calibration, clear only
                # pure ownership/exchange template LRU functions.
                cleared=set()
                for name,module in list(sys.modules.items()):
                    if not name.startswith('cost_model_mix.models.') or module is None:continue
                    if 'calibration' in name:continue
                    for obj in list(vars(module).values()):
                        if callable(obj) and hasattr(obj,'cache_clear') and id(obj) not in cleared:
                            obj.cache_clear();cleared.add(id(obj))
                row['cross_group_template_prewarming']=False
                from cost_model_mix.storage import digest, identity
                calibration_files={layer:{path:digest(path) for path in paths} for layer,paths in model.initialization_reads.items()}
                (dest/'calibration-files.json').write_text(json.dumps(calibration_files,sort_keys=True))
                row['calibration_read_identity']=identity(calibration_files)


                with (dest/'events.jsonl').open('w') as events:
                    def observer(e):events.write(json.dumps(dict(e,t=time.perf_counter()-start))+'\n');events.flush()
                    model.score_observer=observer
                    start=time.perf_counter();raw=Path(group['request']).read_bytes()
                    if hashlib.sha256(raw).hexdigest()!=group['request_sha256']:raise ValueError('Changed request bytes')
                    request=json.loads(raw);result=model.predict(request,a.mode)
                    returned=json.dumps(minimal_evidence(result),sort_keys=True,allow_nan=False)
                    row['end_to_end_seconds']=time.perf_counter()-start
                row.update({k:result[k] for k in ('candidate_count','selected_candidate','calls','analysis_counts')})
                row.update(status='completed',code_hash=model.code_hash,minimal_output_bytes=len(returned.encode()))
                t=time.perf_counter();(dest/'prediction.json').write_text(json.dumps(result,allow_nan=False))
                row['detailed_serialization_seconds']=time.perf_counter()-t
                row['maxrss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                row['timing_scope']='request read/hash + validation + first analysis + selection + minimal JSON; detailed diagnostic construction still included'
                del model,result;gc.collect()
            except Exception as exc:
                row.update(status='failed',error=repr(exc),traceback=traceback.format_exc());failed=True
            (dest/'summary.json').write_text(json.dumps(row,indent=2));summary.append(row)
            (out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(row),flush=True)
    if failed:raise SystemExit(1)

if __name__=='__main__':main()
