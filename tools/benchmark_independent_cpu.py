#!/usr/bin/env python3
"""60 *distinct synthetic native artifacts*: CPU capacity, not GPU quality.

The legacy baseline uses unchanged pairwise prediction on every two-candidate
subrequest. This avoids weakening its default 2..5 input contract and cannot
mislabel a mocked 60-ID list as 60 real operator measurements.
"""
import argparse
import itertools
import json
from pathlib import Path
import time
from cost_model_mix.api import Predictor
from cost_model_mix.storage import read_json,write_json,digest,identity
from cost_model_mix.ranking import derive


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--count',type=int,default=60)
    parser.add_argument('--legacy-pairwise',action='store_true');args=parser.parse_args()
    if args.count<1:raise ValueError('positive candidate count required')
    root=Path(args.output).resolve();root.mkdir(parents=True,exist_ok=False)
    contract={};candidates=[]
    for i in range(args.count):
        folder=root/'inputs'/str(i);folder.mkdir(parents=True)
        asm=folder/'kernel.amdgcn';asm.write_text('v_add_f32 v0, v0, v1\n'*(i+1)+'s_endpgm\n')
        tt=folder/'kernel.ttgir';tt.write_text('module attributes {"ttg.num-warps" = 4 : i32} {}')
        md=folder/'metadata.json';write_json(md,{'name':'synthetic','num_warps':4,'shared':0,'n_regs':8})
        spec={'kernels':[{'amdgcn':str(asm),'ttgir':str(tt),'metadata':str(md)}]}
        candidates.append({'id':str(i),'layout_identity':digest(asm),'layers':{'isa':spec}})
        for path in (asm,tt,md):contract[str(path)]=digest(path)
    request={'schema':'mix-request.v1','id':'synthetic-native-'+str(args.count),'instance':{'sizes':{'N':64}},
             'candidates':candidates,'read_contract':{'isa':contract}}
    write_json(root/'request.json',request)
    config=read_json('configs/independent-score-v1.json')['prediction']
    p=Predictor(config)
    start=time.monotonic();cold=p.predict(request,'isa-only','independent-score');cold_time=time.monotonic()-start
    start=time.monotonic();warm=p.predict(request,'isa-only','independent-score');warm_time=time.monotonic()-start
    write_json(root/'cold.json',cold);write_json(root/'warm.json',warm)
    assert cold['selected_candidate']==warm['selected_candidate']
    assert all(r['status']=='scored' for r in cold['candidate_scores']['isa'].values())
    assert all(r['cache_hit'] for r in warm['candidate_scores']['isa'].values())
    report={'schema':'cpu-synthetic-layout-capacity.v1','scope':'synthetic instruction streams, NOT actual GPU layout performance',
            'candidate_count':args.count,'distinct_artifact_hashes':len({c['layout_identity'] for c in candidates}),
            'independent_calls':cold['calls'],'cold_seconds':cold_time,'warm_seconds':warm_time,
            'selected_candidate':cold['selected_candidate'],'initialization_excluded':True,
            'pairwise_baseline':None}
    if args.legacy_pairwise:
        old=Predictor(dict(config,selection_strategy='pairwise'))
        start=time.monotonic();relations=[];calls=0
        for a,b in itertools.combinations(candidates,2):
            files={}
            for c in (a,b):
                for path in c['layers']['isa']['kernels'][0].values():files[path]=contract[path]
            pair=dict(request,id=identity([request['id'],a['id'],b['id']]),candidates=[a,b],read_contract={'isa':files})
            result=old.predict(pair,'isa-only','pairwise')
            relation=result['pairwise_relations'][0];relations.append({'left':a['id'],'right':b['id'],'relation':relation['relation']})
            calls+=result['calls']['isa']
        elapsed=time.monotonic()-start
        best=derive([c['id'] for c in candidates],relations)['best_candidate_set']
        report['pairwise_baseline']={'calls':calls,'seconds':elapsed,'best_candidate_set':best,
                                    'same_calibration':True,'full_original_pairwise_comparisons':True}
        write_json(root/'legacy-relations.json',relations)
    write_json(root/'metrics.json',report)
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
