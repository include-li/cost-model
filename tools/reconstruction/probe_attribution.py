"""Read-only attribution/geometry diagnostics; never consumes timing labels."""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path

from cost_model_mix.api import Predictor
from cost_model_mix._resources import prediction_config
from cost_model_mix.budget import analysis_budget
from cost_model_mix.scoring import _caller
from cost_model_mix.models.native.extract import extract_kernel
from cost_model_mix.models.native.memory_alignment import MemoryGeometryIndex
from cost_model_mix.models.native.native_lds import native_lds_geometry

parser=argparse.ArgumentParser()
parser.add_argument('operator')
parser.add_argument('candidate')
args=parser.parse_args()
request=json.loads((Path('/work/full-layout-e2e-20261113/cost-reconstruction-pools55/requests')/(args.operator+'.json')).read_text())
candidate=next(row for row in request['candidates'] if row['id']==args.candidate)
predictor=Predictor(prediction_config());model=predictor.models['isa']
stages,_,_=_caller(model,candidate['layers']['isa'],request['instance'])
reports=[]
with analysis_budget(35):
    for record,instance,grid in stages:
        kernel=extract_kernel(record,instance);context=model.context(kernel,instance,grid)
        geometries=model.memory_geometry(kernel,instance,context);index=MemoryGeometryIndex(geometries)
        banks,proof=native_lds_geometry(Path(record['amdgcn']).read_text(),kernel.instructions,context.waves,kernel.resources['wavefront_size'])
        methods=Counter();ambiguous={};bank_rows=[]
        for inst in kernel.instructions:
            if inst.kind in ('vmem_load','vmem_store','atomic'):
                geometry,match=index.match(inst);methods[match['method']]+=1
                if match['method']!='compiler_source_location_kind_width':
                    key=(inst.kind,inst.width,inst.source_location)
                    rows=index.by_source.get(((inst.kind,inst.width),inst.source_location),[])
                    ambiguous[repr(key)]={'compatible_rows':len(rows),'bases':sorted({row.get('base','') for row in rows}),
                        'line_counts':sorted({round(sum(w['lines'] for w in row.get('waves',[])),3) for row in rows})}
            if inst.kind in ('lds_load','lds_store'):
                geometry,_=index.match(inst)
                bound=model.cal.phase_conflict(inst.opcode,banks.get(inst.index) or geometry)
                bank_rows.append({'opcode':inst.opcode,'native_address_proved':inst.index in banks,
                                  'factor':bound['factor'],'evidence':bound['evidence']})
        reports.append({'methods':dict(methods),'ambiguous_groups':ambiguous,'bank_proof':proof,'bank_rows':bank_rows,
                        'geometry_rows':len(geometries),'resources':kernel.resources})
print(json.dumps({'operator':args.operator,'candidate':args.candidate,'code_hash':predictor.code_hash,'stages':reports}))
