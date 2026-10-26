#!/usr/bin/env python3
"""Freeze actual Gluon benchmark artifacts and an automatically extracted caller.

This is preparation/evaluation code, not imported by prediction. The source AST
and static layout enumeration, rather than timing/winner labels, determine the
caller. Original results remain separate from timing-free prediction inputs.
"""
import argparse
import ast
import hashlib
import itertools
import json
from pathlib import Path
import shutil
import statistics
from cost_model_mix.storage import digest,identity,read_json,write_json
from cost_model_mix.benchmark.pool import variant_identity


def shape_caller(source_text, layout, shape):
    tree=ast.parse(source_text)
    kernels=[n for n in tree.body if isinstance(n,ast.FunctionDef) and any(
        isinstance(d,ast.Attribute) and isinstance(d.value,ast.Name) and d.value.id=='g' and d.attr=='jit'
        for d in n.decorator_list)]
    if len(kernels)!=1:raise ValueError('Need exactly one genuine source-defined Gluon kernel')
    fn=kernels[0]
    calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Subscript)
           and isinstance(n.func.value,ast.Name) and n.func.value.id==fn.name]
    if len(calls)!=1:raise ValueError('Need one source-defined launch site')
    configs=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Assign) and
                 any(isinstance(t,ast.Name) and t.id=='configs' for t in n.targets))
    product=configs.args[0]
    if not isinstance(product,ast.Call) or not isinstance(product.func,ast.Attribute) or product.func.attr!='product':
        raise ValueError('Layout family is not a static source product')
    family=list(itertools.product(*(ast.literal_eval(a) for a in product.args)))
    s0,s1=layout['size_per_thread'];t0,t1=layout['threads_per_warp'];w0,w1=layout['warps_per_cta']
    if ((s0,s1),t0,w0) not in family or t0*t1!=64 or w0*w1!=4 or layout['order']!=[1,0]:
        raise ValueError('Candidate is outside the fixed source layout family')
    bindings={'m':shape[0],'n':shape[1],'s0':s0,'s1':s1,'t0':t0,'w0':w0}
    source_shape=next(ast.literal_eval(n.value) for n in ast.walk(tree) if isinstance(n,ast.Assign)
                      and any(isinstance(t,ast.Tuple) and [x.id for x in t.elts]==['m','n'] for t in n.targets))
    if list(source_shape)!=list(shape):raise ValueError('Source/instance shape mismatch')
    def value(node):
        if isinstance(node,ast.Name):return bindings[node.id]
        if isinstance(node,ast.Constant) and isinstance(node.value,int):return node.value
        if isinstance(node,ast.Tuple):return [value(x) for x in node.elts]
        if isinstance(node,ast.BinOp) and isinstance(node.op,ast.FloorDiv):return value(node.left)//value(node.right)
        raise ValueError('Unproven source grid/scalar expression: '+ast.dump(node))
    call=calls[0];grid=value(call.func.slice)
    arguments=[]
    for node in call.args:
        if isinstance(node,ast.Name) and node.id in ('x','y'):
            arguments.append({'value':'%input:'+node.id,'shape':list(shape),'dtype':'float32'})
        else:arguments.append(value(node))
    return {'op':'gpu.launch','kernel_symbol':fn.name,'grid':grid,'arguments':arguments,
            'argument_formals':[a.arg for a in fn.args.args],'ordinal':0,
            'grid_source_expression':ast.unparse(call.func.slice)},bindings


def prepare(raw_path,dest):
    raw_path=Path(raw_path).resolve();raw=read_json(raw_path);dest=Path(dest).resolve()
    if dest.exists():raise ValueError('Immutable destination exists')
    if raw.get('schema')!='gluon-layout-score60.v1':raise ValueError('Unexpected benchmark schema')
    if raw.get('status')!='finished':raise ValueError('Benchmark did not finish; partial compilations are not performance evidence')
    if raw.get('compute_units') not in (None,80):raise ValueError('Existing primitive profile requires an 80-CU device')
    if len(raw['variants'])>60:raise ValueError('Small-test candidate budget exceeded')
    source_name=raw.get('source_basename','gluon_affine60.py')
    if Path(source_name).name!=source_name:raise ValueError('Unsafe source filename')
    source=raw_path.parent.parent/source_name
    if not source.is_file():source=next(raw_path.parent.glob('*/kernel.py'))
    if digest(source)!=raw['source_sha256']:raise ValueError('Executed source identity mismatch')
    if raw.get('bridge_sha256'):
        bridge=raw_path.parent.parent/'non_matrix_gluon_bridge.py'
        if not bridge.is_file() or digest(bridge)!=raw['bridge_sha256']:raise ValueError('Process-local bridge identity mismatch')
    dest.mkdir(parents=True);inputs=dest/'inputs';inputs.mkdir()
    frozen_source=inputs/'caller_source.py';shutil.copyfile(source,frozen_source)
    producer=inputs/'caller_producer.py';shutil.copyfile(__file__,producer)
    candidates=[];labels={};versions={};records=[];read_contract={'ttgir':{},'isa':{}}
    for row in raw['variants']:
        record={'source_variant':row['id'],'correctness':row.get('correctness'), 'status':'failed_source_variant'};records.append(record)
        if not row.get('correctness') or row.get('status')!='sampled' or not row.get('samples_us'):continue
        if len(row['samples_us'])!=30:raise ValueError('Incomplete declared device sample count')
        if any(not isinstance(x,(int,float)) or isinstance(x,bool) or x<=0 for x in row['samples_us']):raise ValueError('Invalid actual device samples')
        folder=raw_path.parent/row['id']
        native={k:str(folder/('metadata.json' if k=='metadata' else 'kernel.'+k)) for k in ('ttgir','llir','amdgcn','metadata')}
        if any(not Path(p).is_file() for p in native.values()):record['status']='missing_artifacts';continue
        if any(digest(native[k])!=row['artifact_sha256'][k] for k in native):raise ValueError('Measured artifact changed')
        if read_json(native['metadata']).get('hash')!=row['compiler_hash']:raise ValueError('Compiler binding changed')
        if read_json(native['metadata']).get('arch')!='gfx936':raise ValueError('Existing primitive calibration is gfx936-only')
        launch,bindings=shape_caller(frozen_source.read_text(),row['layout'],raw['shape'])
        if launch['grid']!=raw['grid']:raise ValueError('Observed launch disagrees with automatic source AST')
        fingerprint=variant_identity({'kernels':[native]})
        if fingerprint in labels:record.update(status='duplicate_artifact_identity',same_as=labels[fingerprint]);continue
        cid='c'+str(len(candidates)).zfill(3);labels[fingerprint]=cid
        target=inputs/cid;target.mkdir();files={}
        for kind,path in native.items():
            out=target/Path(path).name;shutil.copyfile(path,out);files[kind]=str(out)
        shutil.copyfile(frozen_source,target/'kernel.py')
        ir={'dialect':'symbolic_python_caller.v1','source':str(frozen_source),'source_sha256':digest(frozen_source),
            'producer':str(producer),'producer_sha256':digest(producer),'gpu_body_execution':False,
            'tensor_values_available':False,'handwritten_callgraph':False,'operator_timing_used':False,
            'source_projection_proof':{'method':'static AST launch and source-defined Cartesian layout enumeration'},
            'runtime_grid_supplied':False,'bindings':{k:bindings[k] for k in ('m','n')},
            'operations':[launch],'launches':[0]}
        upper=target/'caller.json';write_json(upper,ir)
        candidate={'id':cid,'layout_identity':fingerprint,'layers':{
            'ttgir':{'kernels':[{'ttgir':files['ttgir']}],'upper_ir':str(upper)},
            'isa':{'kernels':[files],'upper_ir':str(upper)}}}
        candidates.append(candidate)
        for layer in read_contract:
            allowed=[frozen_source,producer,upper,Path(files['ttgir'])]
            if layer=='isa':allowed += [Path(p) for k,p in files.items() if k!='ttgir']+[target/'kernel.py']
            for path in allowed:read_contract[layer][str(path)]=digest(path)
        versions[cid]={'samples_us':row['samples_us'],'median_us':statistics.median(row['samples_us'])}
        record.update(status='prepared',candidate_id=cid,layout_identity=fingerprint)
    if len(candidates)<2:raise ValueError('No comparable actual candidate pool; preserved preparation ledger in raw input')
    times=dest/'timings.json';write_json(times,{'source':str(raw_path),'source_sha256':digest(raw_path),'cases':[{'versions':versions}]})
    gid=identity([digest(raw_path),[c['layout_identity'] for c in candidates]])
    req={'schema':'mix-request.v1','id':gid,'instance':{'sizes':{'m':raw['shape'][0],'n':raw['shape'][1],'M':raw['shape'][0],'N':raw['shape'][1]},
        'tensor_shapes':{'X':{'shape':raw['shape'],'dtype':'float32'},'Y':{'shape':raw['shape'],'dtype':'float32'}}},
        'candidates':candidates,'read_contract':read_contract,'comparison_kind':'layout_and_associated_configuration'}
    request_path=dest/'request.json';write_json(request_path,req)
    comparisons=[]
    for cid in list(versions)[1:]:
        comparisons.append({'source_id':'affine60-'+cid,'variant_ids':{'baseline':candidates[0]['layout_identity'],
            'candidate':next(c['layout_identity'] for c in candidates if c['id']==cid)},
            'timing_source_hashes':{str(times):digest(times),str(raw_path):digest(raw_path)},
            'validation':{'adapter':'sample_versions','source':str(times),'collection':'cases','index':0,
                          'baseline':candidates[0]['id'],'candidate':cid,'sample_container':'versions'}})
    group={'id':gid,'operator':raw['operator'],'scope_key':'supplement/'+raw['operator'],'status':'ready',
        'request':str(request_path),'request_sha256':digest(request_path),'candidate_ids':{c['layout_identity']:c['id'] for c in candidates},
        'comparisons':comparisons,'original_candidate':candidates[0]['id'],'performance_informed_selection':False}
    pool={'schema':'mix-evaluation-pool.v1','selection_strategy':'independent-score','groups':[group],
          'roots':[{'scope_key':group['scope_key'],'operator':group['operator'],'status':'available'}],
          'records':records,'source':str(raw_path),'source_sha256':digest(raw_path),'scope':'small genuine Gluon supplement; not hard81 main scope'}
    write_json(dest/'manifest.json',pool)
    return {'manifest':str(dest/'manifest.json'),'actual_distinct_correct_candidates':len(candidates),
            'source_candidate_configurations':len(raw['variants']),'real_sixty_candidates':len(candidates)>=60}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--raw',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args();print(json.dumps(prepare(args.raw,args.output),indent=2))
