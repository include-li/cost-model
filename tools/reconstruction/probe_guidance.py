"""Explain a source/native geometry proof rejection without timing labels."""
import argparse
import ast
import json
from pathlib import Path
import sys

from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config
from cost_model_mix.budget import analysis_budget
from cost_model_mix.scoring import _caller
from cost_model_mix.models.native.extract import extract_kernel
from cost_model_mix.models.native.cfg import build_cfg
from cost_model_mix.models.native.ttgir_guidance import geometry_from_ttgir
import cost_model_mix.models.native.ttgir_guidance as guidance_module
from cost_model_mix.native_recurrence import _native_count,_source_count
from cost_model_mix.native_expansion import physical_multiblock_count,regular_loop

parser=argparse.ArgumentParser();parser.add_argument('operator');parser.add_argument('candidate');parser.add_argument('--first-class',action='store_true');args=parser.parse_args()
request=json.loads((Path('/work/full-layout-e2e-20261113/cost-reconstruction-pools55/requests')/(args.operator+'.json')).read_text())
candidate=next(row for row in request['candidates'] if row['id']==args.candidate)
predictor=Predictor(prediction_config());model=predictor.models['isa']
record,instance,grid=_caller(model,candidate['layers']['isa'],request['instance'])[0][0]
kernel=extract_kernel(record,instance);context=model.context(kernel,instance,grid);cfg=build_cfg(kernel.instructions)
proofs=[]
for loop in cfg.loop_carried:
    count=(_native_count(cfg,loop) or _source_count(kernel,cfg,loop)) if len(loop['blocks'])==1 else physical_multiblock_count(cfg,loop)
    if count is None and regular_loop(cfg,loop):count=_source_count(kernel,cfg,loop)
    proofs.append({'source_location':cfg.blocks[loop['latch']].instructions[-1].source_location,'count':count,
        'instructions':frozenset(inst.index for block in loop['blocks'] for inst in cfg.blocks[block].instructions)})
kernel.proved_loop_counts=proofs
failures=[]
def report_rejection(value,line,scope):
    row={'line':line}
    for name in ('op','inst'):
        item=scope.get(name)
        if item is not None:row[name]={key:getattr(item,key,None) for key in ('opcode','source_line','source_location','width','index')}
    for name in ('count','lower','upper','step','varying','location','proof','changing','source_counts','native_counts'):
        if name in scope:row[name]=str(scope[name])[:600]
    inst=scope.get('inst')
    if inst is not None:
        row['available_at_source']=[{'kind':item.get('kind'),'width':item.get('width'),
            'active':sum(wave['active_lanes'] for wave in item.get('waves',()))}
            for item in scope.get('rows',()) if tuple(item.get('llvm_debug_location',()))==tuple(inst.source_location)]
    failures.append(row)
    return value
class RecordReturns(ast.NodeTransformer):
    def visit_Return(self,node):
        if node.value is None or isinstance(node.value,ast.Constant) and node.value.value in (False,None):
            node.value=ast.Call(ast.Name('_report_rejection',ast.Load()),[node.value or ast.Constant(None),ast.Constant(node.lineno),ast.Call(ast.Name('locals',ast.Load()),[],[])],[])
        return node
tree=RecordReturns().visit(ast.parse(Path(guidance_module.__file__).read_text()));ast.fix_missing_locations(tree)
namespace=dict(guidance_module.__dict__,_report_rejection=report_rejection)
exec(compile(tree,guidance_module.__file__,'exec'),namespace)
if args.first_class:
    import cost_model_mix.models.grid_domain as domains
    original=domains.domain_points
    domains.domain_points=lambda *a,**kw:original(*a,**kw)[:1]
error=None
try:
    with analysis_budget(40):rows=namespace['geometry_from_ttgir'](model,kernel,instance,context,global_only=True)
except Exception as failure:
    error=type(failure).__name__+': '+str(failure);rows=None
print(json.dumps({'code_hash':predictor.code_hash,'native_loop_proofs':[{k:v for k,v in row.items() if k!='instructions'} for row in proofs],
    'accepted':rows is not None,'rows':len(rows or []),'failures':failures[:10],'error':error,
    'diagnostic_scope':'one launch class only; not a prediction' if args.first_class else 'complete guidance proof'}))
