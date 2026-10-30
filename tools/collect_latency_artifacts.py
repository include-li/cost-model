#!/usr/bin/env python3
"""Re-lower standalone Gluon sources; never measure or tune a candidate.

Runs in the existing official gfx936 environment. Launch geometry is obtained
from the source-defined compile helper, with its AST/provenance retained.
"""
import argparse,ast,hashlib,importlib.util,json,re,traceback
from pathlib import Path

def normalized_ir(text):
    # Location filenames alone change when an identical source is relocated.
    return re.sub(r'loc\("[^"\n]+"', 'loc("<source>"', text)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def arguments(values):
    out=[]
    for value in values:
        if hasattr(value,'shape') and hasattr(value,'stride'):
            out.append({'shape':list(value.shape),'strides':list(value.stride()),'dtype':str(value.dtype)})
        elif isinstance(value,(int,float,bool)):out.append(value)
        else:out.append({'compile_time_layout':repr(value)})
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--spec',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    import torch,triton
    import triton._C.libtriton as native
    expected='d595ac09880229a3016fc415c0e6f9b813220e09242c20350b5b6ebfeb5c0114'
    assert sha(Path(native.__file__).read_bytes())==expected,'Compiler identity drift'
    assert torch.cuda.device_count()==1
    spec=json.loads(Path(a.spec).read_text());out=Path(a.output);out.mkdir(exist_ok=False,parents=True)
    ledger=[]
    for family in spec:
        base=Path(a.spec).parent/family['directory'];first=load(base/family['sources'][0],'source_base_'+family['kind'])
        if family['kind']=='attn':workloads={w['id']:w for w in first.make_workloads() if w['id'] in family['workloads']}
        else:workloads={w['id']:{'workload':w,'data':first.make_inputs(w)} for w in first.matrix() if w['id'] in family['workloads']}
        for index,name in enumerate(family['sources']):
            source=base/name;module=load(source,'candidate_'+family['kind']+'_'+str(index))
            for wid,w in workloads.items():
                row={'kind':family['kind'],'source':str(source),'source_name':name,'source_sha256':sha(source.read_bytes()),'workload':wid}
                try:
                    if family['kind']=='attn':
                        _,packed,kw,grid=module.allocate_and_pack(w['args']);jit=module.combine_kernel
                        compiled=jit.warmup(*packed,grid=grid,**kw);metadata=w['metadata'];argvalues=list(packed)
                        argvalues += [kw[n] for n in jit.arg_names[len(packed):]]
                        helper='compile_only'
                    else:
                        mw=w['workload'];data=w['data'];compiled,_=module.compile_kernel(mw,data);jit=module.reshape_kernel
                        _,layouts=module.layouts(mw);argvalues=list(data['args'])+list(layouts);grid=(mw['tokens'],);metadata=mw;helper='compile_kernel'
                    tree=ast.parse(source.read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==helper)
                    warmups=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='warmup']
                    assert len(warmups)==1,'Not a single source-defined launch'
                    expr=next(k.value for k in warmups[0].keywords if k.arg=='grid')
                    text=compiled.asm['ttgir'];match=family['expected'][name][wid]
                    assert sha(normalized_ir(text).encode())==match['normalized_sha256'],'Lowered TTGIR semantics/source locations changed'
                    folder=out/family['kind']/str(index)/wid;folder.mkdir(parents=True)
                    paths={}
                    for kind in ('ttgir','llir','amdgcn'):
                        path=folder/('kernel.'+kind);path.write_text(compiled.asm[kind]);paths[kind]=str(path.relative_to(out))
                    cm=compiled.metadata._asdict() if hasattr(compiled.metadata,'_asdict') else dict(vars(compiled.metadata))
                    cm['hash']=compiled.hash
                    (folder/'metadata.json').write_text(json.dumps(cm,default=str));paths['metadata']=str((folder/'metadata.json').relative_to(out))
                    row.update(status='prepared',artifacts=paths,arguments=arguments(argvalues),argument_formals=jit.arg_names,
                        grid=list(grid),kernel_symbol=jit.__name__,instance_metadata=metadata,compiler_hash=compiled.hash,
                        source_launch_expression=ast.unparse(expr),source_launch_helper=helper,
                        ttgir_sha256=sha(text.encode()),normalized_ttgir_sha256=match['normalized_sha256'],original_ttgir_sha256=match['sha256'])
                except Exception as exc:
                    row.update(status='failed',error=repr(exc),traceback=traceback.format_exc())
                ledger.append(row);(out/'ledger.json').write_text(json.dumps(ledger,indent=2));print(row['kind'],name,wid,row['status'],row.get('error',''),flush=True)
    print('prepared',sum(r['status']=='prepared' for r in ledger),'total',len(ledger),flush=True)
    if not any(r['status']=='prepared' for r in ledger):raise SystemExit(1)

if __name__=='__main__':main()
