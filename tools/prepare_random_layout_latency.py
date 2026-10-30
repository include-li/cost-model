#!/usr/bin/env python3
"""Bind existing random-layout measurements to independently re-lowered assets.

Preparation is performance-informed evaluation code, never a prediction import.
It records exclusions and duplicate ACTUAL TTGIR semantics, not source names.
"""
import argparse,gzip,json,shutil,ast
from pathlib import Path
from collections import defaultdict
from cost_model_mix.storage import digest,identity,write_json
from cost_model_mix.models.ttgir.ttgir_ir import read_program


def prepare(collection, output):
    collection=Path(collection).resolve();output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    producer=output/'producer.py';shutil.copyfile(__file__,producer)
    rows=json.loads((collection/'artifacts/ledger.json').read_text());grouped=defaultdict(list)
    for row in rows:grouped[row['kind'],row['workload']].append(row)
    originals={
        'attn':Path('/home/li/dcu/random-layout/attn/combine_topk_swa_indices/all_results.json.gz'),
        'cache':Path('/home/li/dcu/random-layout/cache_misc/reshape_and_cache/results.json')}
    raw={k:json.load(gzip.open(p,'rt') if p.suffix=='.gz' else p.open()) for k,p in originals.items()}
    groups=[];ledger=[]
    for (kind,wid),items in sorted(grouped.items()):
        operator='combine_topk_swa_indices' if kind=='attn' else 'reshape_and_cache'
        dest=output/(kind+'-'+wid);dest.mkdir();candidates=[];contracts={'ttgir':{},'isa':{}};versions={};seen={}
        instance=None
        for index,row in enumerate(items):
            item=dict(kind=kind,workload=wid,source=row['source_name'],status=row['status'])
            if row['status']!='prepared':item['error']=row.get('error');ledger.append(item);continue
            src=collection/kind/row['source_name'];assert digest(src)==row['source_sha256']
            cid=Path(row['source_name']).stem;target=dest/cid;target.mkdir()
            source=target/'kernel.py';shutil.copyfile(src,source)
            files={}
            for key,path in row['artifacts'].items():
                f=target/Path(path).name;shutil.copyfile(collection/'artifacts'/path,f);files[key]=str(f)
            program=read_program({'ttgir':files['ttgir']});fingerprint=program.semantic_key()
            if fingerprint in seen:
                item.update(status='duplicate_actual_ttgir_semantics',same_as=seen[fingerprint]);ledger.append(item);continue
            seen[fingerprint]=cid
            helper=next(n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==row['source_launch_helper'])
            call=next(n for n in ast.walk(helper) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='warmup')
            expr=next(k.value for k in call.keywords if k.arg=='grid');assert ast.unparse(expr)==row['source_launch_expression']
            sizes={n:v for n,v in zip(row['argument_formals'],row['arguments']) if type(v) in (int,float) and n not in ('W','T','K','S')}
            shapes={n:{'shape':v['shape'],'dtype':v['dtype']} for n,v in zip(row['argument_formals'],row['arguments']) if isinstance(v,dict) and 'shape' in v}
            current={'sizes':sizes,'tensor_shapes':shapes}
            if instance is None:instance=current
            elif current!=instance:raise ValueError('Different runtime instances cannot share a pool')
            launch={'op':'gpu.launch','kernel_symbol':row['kernel_symbol'],'grid':row['grid'],
                'arguments':row['arguments'],'argument_formals':row['argument_formals'],'ordinal':0,
                'grid_source_expression':row['source_launch_expression'],
                'argument_derivations':{str(i):{'derivation':'source allocator','source_sha256':digest(source),'source_expression':'actual tensor stride from source allocation/view'} for i,n in enumerate(row['argument_formals']) if 'stride' in n}}
            caller={'dialect':'symbolic_python_caller.v1','source':str(source),'source_sha256':digest(source),
                'producer':str(producer),'producer_sha256':digest(producer),'handwritten_callgraph':False,
                'gpu_body_execution':False,'tensor_values_available':False,'operator_timing_used':False,
                'runtime_grid_supplied':False,'bindings':sizes,
                'source_projection_proof':{'method':'single source-defined Gluon compile-helper launch; source AST plus shape-only argument trace',
                    'helper':row['source_launch_helper'],'grid_expression':row['source_launch_expression']},
                'operations':[launch],'launches':[0]}
            upper=target/'caller.json';write_json(upper,caller)
            candidates.append({'id':cid,'layout_identity':fingerprint,'layers':{
                'ttgir':{'kernels':[{'ttgir':files['ttgir']}],'upper_ir':str(upper)},
                'isa':{'kernels':[files],'upper_ir':str(upper)}}})
            for layer in contracts:
                allowed=[source,producer,upper,Path(files['ttgir'])]
                if layer=='isa':allowed += [Path(p) for k,p in files.items() if k!='ttgir']
                for f in allowed:contracts[layer][str(f)]=digest(f)
            if kind=='attn':
                original=next(c for c in raw[kind]['candidates'] if c['id']==cid)
                assert original['source_sha256']==digest(source)
                evidence=original['workloads'][wid];assert evidence['status']=='pass' and evidence['ir']['sha256']==row['original_ttgir_sha256']
                samples=evidence['timing']['round_us']
            else:
                assert raw[kind]['summary']['source_sha256'][cid]==digest(source)
                evidence=next(r for r in raw[kind]['exploration'] if r['candidate']==cid and r['workload']==wid)
                assert evidence['status']=='pass' and evidence['ir_sha256']==row['original_ttgir_sha256'];samples=evidence['rounds_us']
            versions[cid]={'samples_us':samples}
            item.update(status='ready',candidate_id=cid,semantic_identity=fingerprint,source_sha256=digest(source),
                original_ttgir_sha256=row['original_ttgir_sha256'],lowered_ttgir_sha256=row['ttgir_sha256'],
                location_normalized_ttgir_sha256=row['normalized_ttgir_sha256'],compiler_hash=row['compiler_hash'])
            ledger.append(item)
        if len(candidates)<11:raise ValueError('Insufficient distinct genuine candidates: '+str((kind,wid,len(candidates))))
        times=dest/'timings.json';write_json(times,{'cases':[{'versions':versions}],
            'source':str(originals[kind]),'source_sha256':digest(originals[kind]),
            'scope':'existing direct whole-entry graph rounds; not paired across every candidate'})
        gid=identity([operator,wid,[c['layout_identity'] for c in candidates]])
        request=dest/'request.json';write_json(request,{'schema':'mix-request.v1','id':gid,'instance':instance,
            'candidates':candidates,'read_contract':contracts,'comparison_kind':'layout_and_associated_configuration'})
        anchor=candidates[0]
        comparisons=[{'source_id':kind+'-'+wid+'-'+c['id'],
            'variant_ids':{'baseline':anchor['layout_identity'],'candidate':c['layout_identity']},
            'timing_source_hashes':{str(times):digest(times)},
            'validation':{'adapter':'sample_versions','source':str(times),'collection':'cases','index':0,
                'baseline':anchor['id'],'candidate':c['id'],'sample_container':'versions'}} for c in candidates[1:]]
        groups.append({'id':gid,'operator':operator,'scope_key':'random-layout/'+operator+'/'+wid,'status':'ready',
            'request':str(request),'request_sha256':digest(request),'candidate_ids':{c['layout_identity']:c['id'] for c in candidates},
            'original_candidate':anchor['id'],'comparisons':comparisons,'performance_informed_selection':True,
            'candidate_selection':'32 evenly spaced source-order candidates; no timing ranking; deduplicated actual TTGIR semantics',
            'candidate_count':len(candidates),'workload_id':wid})
    pool={'schema':'mix-evaluation-pool.v1','selection_strategy':'independent-score','groups':groups,
        'roots':[{'scope_key':g['scope_key'],'operator':g['operator'],'status':'available'} for g in groups],
        'records':ledger,'scope':'additional measured random-layout pools; not hard81-new coverage',
        'sources':{str(p):digest(p) for p in originals.values()}}
    write_json(output/'manifest.json',pool)
    return {'manifest':str(output/'manifest.json'),'groups':[(g['operator'],g['workload_id'],g['candidate_count']) for g in groups]}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--collection',required=True);p.add_argument('--output',required=True);a=p.parse_args();print(json.dumps(prepare(a.collection,a.output)))
