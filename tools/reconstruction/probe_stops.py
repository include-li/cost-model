"""Audit reachability and payload sources of r7 operator stops, without pricing."""
import argparse
import json
from pathlib import Path
from cost_model_ttgir.api import Predictor
from cost_model_ttgir._resources import prediction_config
from cost_model_ttgir.scoring import _caller
from cost_model_ttgir.models.ttgir.ttgir_ir import Evaluator, known
from cost_model_ttgir.models.ttgir.runtime_estimates import runtime_dependent
from cost_model_ttgir.models.ttgir.preflight import forward_cfg
from cost_model_ttgir.models.grid_domain import domain_points, coordinates

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('campaign',type=Path);parser.add_argument('pools',type=Path)
args=parser.parse_args();campaign=args.campaign;pools=args.pools/'requests'
predictor=Predictor(prediction_config())
model=predictor.model
results=[]

def external_loads(values):
    pending=list(values);seen=set();loads=[]
    while pending:
        value=pending.pop()
        if value.uid in seen:continue
        seen.add(value.uid)
        if value.initial is not None:pending.append(value.initial)
        op=value.producer
        if op is None:continue
        if op.opcode in ('tt.load','hcug.buffer_load'):
            loads.append({'line':op.source_line,'operation':op.opcode,'text':op.text[:300]})
        pending.extend(op.operands)
        for region in op.regions:
            for child in region.operations:
                if child.opcode in ('scf.yield','scf.condition','tt.reduce.return'):
                    pending.extend(child.operands)
    return loads[:6]

for path in sorted(campaign.glob('*/prediction.json')):
    prediction=json.loads(path.read_text())
    stop=prediction.get('operator_stop')
    if not stop:continue
    request=json.loads((pools/(path.parent.name+'.json')).read_text())
    candidate=next(c for c in request['candidates'] if c['id']==stop['candidate'])
    stages,_,_=_caller(model,candidate['ttgir'],request['instance'])
    found=[]
    for stage,(record,instance,grid) in enumerate(stages):
        program=model.program(record)
        for point,weight in domain_points(tuple(grid),program,instance):
            ev=Evaluator(program,instance.get('sizes',{}),coordinates(point,grid),grid)
            def walk(region, ev):
                if len(region.blocks)>1:
                    _,_,_,reachable,_,_=forward_cfg(region,ev)
                    operations=[op for block in region.blocks if block in reachable for op in region.blocks[block]]
                else:operations=region.operations
                for op in operations:
                    controls=[]
                    if op.opcode in ('scf.if','cf.cond_br','scf.condition') and op.operands:
                        controls=op.operands[:1]
                    elif op.opcode=='scf.for':
                        controls=list(op.bounds)
                    if any(runtime_dependent(v) and known(ev.evaluate(v)) is None for v in controls):
                        found.append({'stage':stage,'point':point,'line':op.source_line,'operation':op.opcode,
                                      'text':op.text[:300],'external_loads':external_loads(controls)})
                    if op.opcode=='scf.for':
                        count,_=ev.loop_count(op)
                        if count==0:continue
                    if op.opcode=='scf.if':
                        condition=known(ev.evaluate(op.operands[0]))
                        if condition is not None:
                            index=0 if condition else 1
                            if index<len(op.regions):walk(op.regions[index],ev)
                            continue
                    for child in op.regions:walk(child,ev)
                    # A first-frame check cannot prove a loop's later branch
                    # unreachable. Inspect a proved final induction value too.
                    if op.opcode=='scf.while':
                        count,proof=ev.loop_count(op)
                        if count is not None and count>1 and len(proof.get('bounds',[]))==3:
                            start,_,step=proof['bounds']
                            for child in op.regions:
                                if len(child.arguments)==1:
                                    last=ev.fork({child.arguments[0].uid:start+(count-1)*step})
                                    walk(child,last)
            walk(program.root,ev)
            if found:break
    results.append({'operator':path.parent.name,'found_reachable_or_possible_control':bool(found),
                    'has_external_payload_source':any(r['external_loads'] for r in found),'controls':found[:4]})
print(json.dumps(results))
