"""Extract only source-construction metadata from the frozen 55 cases."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

parser=argparse.ArgumentParser()
parser.add_argument('truth',type=Path);parser.add_argument('index',type=Path);parser.add_argument('output',type=Path)
parser.add_argument('--operators',nargs='+')
args=parser.parse_args()
if args.output.exists():raise ValueError('Initializer job snapshot already exists')
def kernel(row):
    result={key:row[key] for key in ('source','source_sha256','kernel','grid','launch') if key in row}
    if row.get('kernels'):result['kernels']={name:kernel(value) for name,value in row['kernels'].items()}
    return result
rows=[]
for entry in json.loads(args.index.read_text()):
    if args.operators and entry['operator'] not in args.operators:continue
    path=args.truth/'operators'/entry['operator']/'case.json'
    case=json.loads(path.read_text());job=case['job']
    if job.get('kind')!='hard' or 'group' not in job:continue
    group={key:job['group'][key] for key in ('operator','input_case','snapshot') if key in job['group']}
    rows.append({'operator':entry['operator'],'baseline_id':entry['baseline_id'],
        'request_sha256':entry['request_sha256'],'original_case_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'job':{'kind':'hard','scope':job['scope'],'group':group,'tle':kernel(job['tle'])}})
# Reuse the label-key firewall as a data schema check, not a model execution.
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from cost_model_ttgir.inputs import _walk
_walk(rows)
args.output.write_text(json.dumps(rows,sort_keys=True,separators=(',',':')))
print(json.dumps({'operators':len(rows),'sha256':hashlib.sha256(args.output.read_bytes()).hexdigest(),'bytes':args.output.stat().st_size}))
