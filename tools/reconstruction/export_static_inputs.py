"""Replay the frozen input-construction adapter on metadata tensors only.

No JIT body, GPU work, measured timings or RNG values are executed/observed.
Only source-proven integer buffers feeding control are exported. Predictor
consumption is separate and checks ABI identity plus whole-graph read-only use.
"""
import argparse
import ast
import copy
import hashlib
import importlib.util
import inspect
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import torch

from cost_model_mix.inputs import _walk
from cost_model_mix.models.static_memory import integer_dtype,pointer_roots,written_bases
from cost_model_mix.models.ttgir.ttgir_ir import Reader
from source_initializer_trace import InitializerTrace,MetaTorch,tensors


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec)
    sys.modules[name]=module;spec.loader.exec_module(module);return module


def control_bases(program):
    pending=[]
    for operation in program.operations:
        if operation.opcode in ('cf.cond_br','scf.if','scf.condition') and operation.operands:pending.append(operation.operands[0])
        if operation.opcode in ('scf.for','scf.while'):pending.extend(operation.bounds)
    result=set();seen=set()
    while pending:
        value=pending.pop()
        if value is None or value.uid in seen:continue
        seen.add(value.uid)
        if value.initial is not None:pending.append(value.initial)
        operation=value.producer
        if operation is None:continue
        if operation.opcode in ('tt.load','hcug.buffer_load') and value.typ.element in ('i32','i64'):
            result.update(pointer_roots(program,operation.operands[0]))
        pending.extend(operation.operands)
        for region in operation.regions:
            for terminal in region.operations:
                if terminal.opcode in ('scf.yield','scf.condition'):pending.extend(terminal.operands)
    return result-{'*'}


def metadata_calls(job,source_root,harness_root,trace):
    # Use the SAME archived adapter and helpers as the frozen benchmark. Only
    # device construction, the final meta rejection and JIT execution boundary
    # are changed; no operator-specific initializer or loop count is added.
    load(harness_root/'source_slice.py','source_slice')
    load(harness_root/'prepare_hard.py','prepare_hard')
    source=(harness_root/'worker.py').read_text();tree=ast.parse(source)
    function=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='hard_calls')
    class MetaBoundary(ast.NodeTransformer):
        removed=0
        def visit_For(self,node):
            if (isinstance(node.target,ast.Name) and node.target.id=='v' and isinstance(node.iter,ast.Name)
                    and node.iter.id=='vals' and 'Constructor requires an explicit real-data adapter' in ast.unparse(node)):
                self.removed+=1;return None
            return self.generic_visit(node)
    boundary=MetaBoundary();function=boundary.visit(copy.deepcopy(function))
    if boundary.removed!=1:raise ValueError('Frozen adapter meta boundary changed')
    proxy=MetaTorch(trace)
    def original(symbol,formals,folder,expected_body=None):
        return SimpleNamespace(signature=inspect.Signature([inspect.Parameter(name,inspect.Parameter.POSITIONAL_OR_KEYWORD) for name in formals]),name=symbol)
    def pointwise_capture(*args,**kwargs):raise ValueError('Opaque pointwise construction has no initializer contract')
    namespace=dict(R=source_root,torch=proxy,math=math,json=json,hashlib=hashlib,ast=ast,Path=Path,
                   job=job,out=Path('/tmp/initializer-metadata-unused'),original=original,pointwise_capture=pointwise_capture,
                   has_tensor=lambda value:any(True for _ in tensors(value)))
    module=ast.fix_missing_locations(ast.Module(body=[function],type_ignores=[]))
    exec(compile(module,str(harness_root/'worker.py'),'exec'),namespace)
    real_to=torch.Tensor.to
    def metadata_to(tensor,*args,**kwargs):
        arguments=tuple('meta' if isinstance(value,str) and value.startswith(('cuda','cpu')) or isinstance(value,torch.device) else value for value in args)
        kwargs=dict(kwargs)
        if 'device' in kwargs:kwargs['device']='meta'
        return real_to(tensor,*arguments,**kwargs)
    import triton.tools.tensor_descriptor as descriptors
    class MetadataDescriptor:
        def __init__(self,base,shape,strides,block_shape):
            self.base=base;self.shape=shape;self.strides=strides;self.block_shape=block_shape
    with trace,patch.object(torch.Tensor,'to',metadata_to),patch.object(descriptors,'TensorDescriptor',MetadataDescriptor):
        return namespace['hard_calls']()


def export(entry,source_root,harness_root,pools,output,producer,case_manifest):
    request_path=pools/'requests'/(entry['operator']+'.json')
    if digest(request_path)!=entry['request_sha256']:raise ValueError('Frozen request changed')
    request=json.loads(request_path.read_text())
    candidate=next(row for row in request['candidates'] if row['id']==entry['baseline_id'])
    spec=candidate['layers']['ttgir'];caller=json.loads(Path(spec['upper_ir']).read_text())
    trace=InitializerTrace((source_root,harness_root))
    calls=metadata_calls(entry['job'],source_root,harness_root,trace)
    if len(calls)!=len(caller['operations']):raise ValueError('Metadata adapter call count differs from frozen graph')
    records={};written=set();diagnostics=[]
    for call,operation,kernel in zip(calls,caller['operations'],spec['kernels']):
        grid=tuple(call['grid'])+(1,)*(3-len(call['grid']))
        if list(grid)!=operation['grid']:raise ValueError('Metadata source launch differs from frozen launch')
        program=Reader(Path(kernel['ttgir']).read_text()).read();needed=control_bases(program)
        bindings=operation['compiler_argument_bindings']
        if len(program.arguments)!=len(bindings):raise ValueError('Initializer/public ABI count differs')
        by_name={arg.name.lstrip('%'):binding for arg,binding in zip(program.arguments,bindings)}
        for name in written_bases(program):written.add(by_name.get(name,{}).get('storage','*'))
        for name in needed:
            binding=by_name.get(name)
            if binding is None or binding['kind']!='tensor':continue
            value=call['values'].get(name)
            record=trace.get(value)
            diagnostics.append({'callsite':operation['callsite'],'argument':name,'buffer':binding['buffer'],
                                'source_argument_present':name in call['values'],'initializer_available':record is not None})
            if record is None:continue
            if (record['shape']!=binding['shape'] or record['strides']!=binding['strides'] or record['offset']!=binding['offset']
                    or integer_dtype(record['dtype'])!=integer_dtype(binding['dtype'])):
                raise ValueError('Source initializer view differs from frozen argument '+name)
            previous=records.get(binding['buffer'])
            if previous is not None and previous!=record:raise ValueError('Conflicting initializer bindings')
            records[binding['buffer']]=record
    storages={row['name']:row['storage'] for row in caller['buffers']}
    records={name:record for name,record in records.items() if '*' not in written and storages[name] not in written}
    checked={}
    for source,sha in trace.sources.items():
        path=Path(source)
        if path.is_relative_to(source_root):
            relative=path.relative_to(source_root).as_posix()
            if case_manifest.get(relative)!=sha:raise ValueError('Frozen constructor source differs: '+relative)
        checked[source]=sha
    facts={'schema':'source-initializer-facts.v1','compiler_graph_id':caller['operator_graph_id'],
           'tensor_payload_read':False,'gpu_execution':False,'operator_timings_used':False,
           'producer':producer,'buffers':records,'constructor_sources':checked,
           'binding_diagnostics':diagnostics,'written_storages':sorted(written),
           'original_case_sha256':entry['original_case_sha256'],'prepared_request_sha256':entry['request_sha256']}
    _walk(facts)
    path=output/(entry['operator']+'.json');path.write_text(json.dumps(facts,sort_keys=True,allow_nan=False))
    contract={str(path):digest(path),producer['path']:producer['sha256']}
    contract.update({item['path']:item['sha256'] for item in producer['dependencies']})
    return {'path':str(path),'sha256':digest(path),'read_contract':contract,'buffers':len(records)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('jobs',type=Path);parser.add_argument('output',type=Path)
    parser.add_argument('--source-root',type=Path,default=Path('/work/full-layout-e2e-20261113/execution-full55-r22'))
    parser.add_argument('--harness-root',type=Path,default=Path('/work/layout-all-candidates-gpu123-20261117'))
    parser.add_argument('--pools',type=Path,default=Path('/work/full-layout-e2e-20261113/cost-reconstruction-pools55'))
    parser.add_argument('--operators',nargs='+')
    args=parser.parse_args();args.output=args.output.resolve();args.output.mkdir(parents=True,exist_ok=False)
    producer_path=args.output/'producer.py';producer_path.write_bytes(Path(__file__).read_bytes())
    helper_path=args.output/'source_initializer_trace.py';helper_path.write_bytes(Path(__file__).with_name('source_initializer_trace.py').read_bytes())
    producer={'path':str(producer_path),'sha256':digest(producer_path),
              'dependencies':[{'path':str(helper_path),'sha256':digest(helper_path)}]}
    case_manifest=json.loads((args.source_root/'case-source-manifest.json').read_text())
    jobs=json.loads(args.jobs.read_text());_walk(jobs)
    manifest={'schema':'source-initializer-export.v1','jobs_sha256':digest(args.jobs),'operators':{},'failures':{}}
    for entry in jobs:
        name=entry['operator']
        if args.operators and name not in args.operators:continue
        try:
            row=export(entry,args.source_root,args.harness_root,args.pools,args.output,producer,case_manifest)
            manifest['operators'][name]=row
            print(json.dumps({'operator':name,'buffers':row['buffers'],'status':'exported'}),flush=True)
        except Exception as error:
            manifest['failures'][name]=type(error).__name__+': '+str(error)
            print(json.dumps({'operator':name,'status':'no_proof','reason':str(error)}),flush=True)
        (args.output/'manifest.json').write_text(json.dumps(manifest,indent=2))
    print(json.dumps({'exported':len(manifest['operators']),'failures':len(manifest['failures'])}))


if __name__=='__main__':main()
