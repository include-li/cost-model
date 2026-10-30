#!/usr/bin/env python3
"""Freeze accepted hard81-new GLU cases without rerunning or relabeling data.

Caller IR is a static specialization of the exact saved harness's invoke():
kernel[grid](*values, **launch). Kernel selection/argument order/grid are proven
from that AST, neutral input capture and saved entries; no handwritten graph.
"""
import ast,json,shutil
from pathlib import Path
from cost_model_mix.storage import read_json,write_json,digest,identity
from cost_model_mix.models.ttgir.ttgir_ir import read_program
from cost_model_mix.models.native.extract import extract_kernel


def prepare(dest):
    src=Path('/home/li/dcu/hard81-new');root=src/'validation';results=root/'results/basic/glu';dest=Path(dest).resolve();dest.mkdir(parents=True,exist_ok=False)
    run=read_json(results/'run-identity.json');snapshot=results/'execution-snapshot';records=[];groups=[]
    shared=dest/'provenance';shared.mkdir();producer=shared/'producer.py';shutil.copyfile(__file__,producer)
    driver_rel='validation/tools/run_phase1.py';driver_src=snapshot/driver_rel
    assert digest(driver_src)==run['source_files'][driver_rel]['sha256']
    driver=shared/'actual_driver.py';shutil.copyfile(driver_src,driver)
    tree=ast.parse(driver.read_text());execute=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='execute')
    invoke=next(n for n in ast.walk(execute) if isinstance(n,ast.FunctionDef) and n.name=='invoke')
    launches=[n for n in ast.walk(invoke) if isinstance(n,ast.Call) and isinstance(n.func,ast.Subscript)]
    assert len(launches)==1 and ast.unparse(launches[0].func)=='kernel[grid]'
    assert ast.unparse(launches[0])=='kernel[grid](*values, **launch)'
    assert any(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='grid' for t in n.targets) and ast.unparse(n.value)=="tuple(cap['grid'])" for n in ast.walk(execute))
    assert any(isinstance(n,ast.Call) and ast.unparse(n)=="getattr(modules[version], entry['kernel'])" for n in ast.walk(execute))
    assert any(isinstance(n,ast.ListComp) and ast.unparse(n)=='[args[n] for n in kernel.arg_names]' for n in ast.walk(execute))
    entries=read_json(root/'inputs/glu-entries.json')
    for path in sorted(results.glob('glu-*.json')):
        raw=read_json(path);assert raw['status']=='passed' and raw['runner_sha256']==digest(driver)
        case=raw['case'];cap=raw['input_case']['capture'];folder=dest/case;folder.mkdir()
        neutral=folder/'semantic-input.json';write_json(neutral,{'case_id':case,'shape':raw['input_case']['shape'],'dtype':raw['input_case']['dtype'],
            'arguments':cap['arguments'],'grid':cap['grid'],'constexpr':cap['constexpr'],'options':cap['options']})
        casespec=read_json(neutral);sizes={n:v for n,v in cap['arguments'].items() if type(v) in (int,float)}
        tensors={n:{'shape':v['shape'],'dtype':v['dtype']} for n,v in cap['arguments'].items() if isinstance(v,dict) and v.get('kind')=='tensor'}
        candidates=[];contracts={'ttgir':{},'isa':{}};seen={};versions={}
        for index,version in enumerate(('gluon_baseline','gluon_optimized')):
            meta_path=root/'artifacts/basic/glu'/case/(version+'.json');meta=read_json(meta_path)
            assert raw['versions'][version]['correctness']=='passed'
            assert meta['source_sha256']==run['source_files'][meta['source']]['sha256']
            actual_source=snapshot/meta['source']
            if not actual_source.exists():actual_source=src/meta['source']
            assert digest(actual_source)==meta['source_sha256']
            fn=next(n for n in ast.parse(actual_source.read_text()).body if isinstance(n,ast.FunctionDef) and n.name==entries[case][version]['kernel'])
            formals=[n.arg for n in fn.args.posonlyargs+fn.args.args]
            assert all(n in cap['arguments'] for n in formals)
            assert meta['kernel']==fn.name and meta['grid']==cap['grid']==raw['versions'][version]['grid']
            assert meta['launch']['num_warps']==entries[case][version]['warps']
            assert all(cap['options'].get(k)==v for k,v in meta['launch'].items() if k!='num_warps')
            assert all(cap['constexpr'].get(k)==v for k,v in meta['constexpr'].items())
            cid='c'+str(index).zfill(3);target=folder/cid;target.mkdir();files={}
            for kind in ('ttgir','llir','amdgcn'):
                original=root/'artifacts/basic/glu'/case/(version+'.'+kind)
                assert digest(original)==meta['sha256'][kind]==raw['versions'][version]['compiled_sha256'][kind]
                out=target/('kernel.'+kind);shutil.copyfile(original,out);files[kind]=str(out)
            metadata=target/'metadata.json';write_json(metadata,meta['metadata']);files['metadata']=str(metadata)
            program=read_program({'ttgir':files['ttgir']})
            native=extract_kernel(files,{'sizes':sizes})
            native_identity=identity([native.resources,[(i.opcode,i.operands,i.loop_weight) for i in native.instructions]])
            fingerprint=identity([program.semantic_key(),native_identity])
            if fingerprint in seen:
                records.append({'case':case,'version':version,'status':'duplicate_actual_semantics','same_as':seen[fingerprint],
                    'source_sha256':meta['source_sha256'],'original_result_sha256':digest(path)})
                continue
            seen[fingerprint]=cid
            kernel=target/'kernel.py';shutil.copyfile(actual_source,kernel)
            args=[]
            for n in formals:
                v=cap['arguments'][n]
                args.append({'shape':v['shape'],'strides':v['stride'],'dtype':v['dtype'],'storage_offset':v.get('storage_offset',0)} if isinstance(v,dict) else v)
            entry_path=target/'source-entry.json';write_json(entry_path,{'kernel':fn.name,'warps':entries[case][version]['warps'],'case_id':case})
            launch={'op':'gpu.launch','kernel_symbol':meta['kernel'],'grid':meta['grid'],'arguments':args,'argument_formals':formals,'ordinal':0,
                'argument_derivations':{str(i):{'derivation':'source view/slice propagation','source_sha256':digest(driver),'source_expression':"torch.as_strided buffers using captured shape/stride/storage_offset"} for i,n in enumerate(formals) if 'stride' in n}}
            upper=target/'caller.json';write_json(upper,{'dialect':'symbolic_python_caller.v1','source':str(driver),'source_sha256':digest(driver),
                'producer':str(producer),'producer_sha256':digest(producer),'handwritten_callgraph':False,
                'gpu_body_execution':False,'tensor_values_available':False,'operator_timing_used':False,
                'runtime_grid_supplied':False,'bindings':sizes,
                'dependency_sources':[{'source':str(p),'source_sha256':digest(p)} for p in (neutral,kernel,entry_path)],
                'source_projection_proof':{'method':'static AST specialization of saved execute/invoke source, not execution of the measurement harness',
                    'entry_call':ast.unparse(launches[0]),'kernel_resolution':"entries[name][version]['kernel'] -> module attribute",
                    'grid_resolution':"tuple(case['capture']['grid'])",'argument_resolution':'args[n] for n in kernel.arg_names; explicit source formals checked'},
                'operations':[launch],'launches':[0]})
            candidates.append({'id':cid,'layout_identity':fingerprint,'layers':{'ttgir':{'kernels':[{'ttgir':files['ttgir']}],'upper_ir':str(upper)},'isa':{'kernels':[files],'upper_ir':str(upper)}}})
            for layer in contracts:
                allowed=[producer,driver,neutral,kernel,entry_path,upper,Path(files['ttgir'])]
                if layer=='isa':allowed += [Path(p) for k,p in files.items() if k!='ttgir']
                for p in allowed:contracts[layer][str(p)]=digest(p)
            rounds=raw['performance'][version]['rounds'];samples=[v for r in rounds for v in r['samples_us']]
            assert len(samples)==100 and len(rounds)==2
            versions[cid]={'samples_us':samples}
            records.append({'case':case,'version':version,'candidate':cid,'status':'ready','original_result_sha256':digest(path),
                'original_metadata_sha256':digest(meta_path),'source_sha256':meta['source_sha256'],'actual_artifact_hashes':meta['sha256']})
        gid=identity(['hard81-new','basic/glu',case,[c['layout_identity'] for c in candidates]])
        request=folder/'request.json';write_json(request,{'schema':'mix-request.v1','id':gid,'instance':{'sizes':sizes,'tensor_shapes':tensors},
            'candidates':candidates,'read_contract':contracts,'comparison_kind':'layout_and_associated_configuration'})
        timing=folder/'timings.json';write_json(timing,{'cases':[{'versions':versions}],'original_result':str(path),'original_result_sha256':digest(path)})
        # Evaluation needs an identity-bearing comparison even for deduplicated
        # singletons. Do not count these trivial cases as multi-layout quality.
        anchor=candidates[0];pairs=candidates[1:] or [anchor]
        comparisons=[{'source_id':'hard81-new-glu-'+case+'-'+c['id'],'variant_ids':{'baseline':anchor['layout_identity'],'candidate':c['layout_identity']},
            'timing_source_hashes':{str(timing):digest(timing)},'validation':{'adapter':'sample_versions','source':str(timing),'collection':'cases','index':0,
                'baseline':anchor['id'],'candidate':c['id'],'sample_container':'versions'}} for c in pairs]
        groups.append({'id':gid,'operator':'glu','scope_key':'hard81-new/basic/glu/'+case,'status':'ready','request':str(request),'request_sha256':digest(request),
            'candidate_ids':{c['layout_identity']:c['id'] for c in candidates},'candidate_count':len(candidates),'original_candidate':anchor['id'],
            'workload_id':case,'comparisons':comparisons,'performance_informed_selection':True})
    pool={'schema':'mix-evaluation-pool.v1','selection_strategy':'independent-score','groups':groups,
        'roots':[{'scope_key':g['scope_key'],'operator':'glu','status':'available'} for g in groups],'records':records,
        'scope':'hard81-new accepted GLU only: 12 cases; singleton duplicates disclosed separately; not all 826 cases'}
    write_json(dest/'manifest.json',pool)
    return {'manifest':str(dest/'manifest.json'),'cases':len(groups),'actual_multi_candidate_cases':sum(g['candidate_count']>1 for g in groups)}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();print(json.dumps(prepare(a.output)))
