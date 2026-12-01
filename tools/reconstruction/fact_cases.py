"""Serial mechanism diagnostics on frozen B0/selected/observed-best artifacts.

The diagnostic driver chooses identities outside prediction. No measured
latency or role is supplied to score_candidate or used to alter a price.
"""
import argparse
import gzip
import json
from pathlib import Path
import time
from cost_model_ttgir.api import Predictor

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pools', type=Path)
    parser.add_argument('cases', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    rows = []
    with Predictor() as predictor:
        for case in json.loads(args.cases.read_text()):
            started = time.monotonic()
            request = json.loads((args.pools/'requests'/(case['operator']+'.json')).read_text())
            candidate = next(row for row in request['candidates'] if row['id'] == case['candidate'])
            result = predictor.score_candidate(request, candidate, output_mode='fast')
            rows.append(dict(case, code_hash=predictor.code_hash, ttgir=result, seconds=time.monotonic()-started))
            with gzip.open(args.output/'scores.json.gz', 'wt') as stream:
                json.dump(rows, stream)
            print(json.dumps({'operator':case['operator'],'role':case['role'],'seconds':rows[-1]['seconds'],
                              'result':{key:result.get(key) for key in ('status','score','reason_code','reason')}}), flush=True)
        (args.output/'complete.json').write_text(json.dumps({'cases':len(rows),'code_hash':predictor.code_hash,
            'execution_failures':sum(row['ttgir'].get('execution_status')=='failed' for row in rows)}))


if __name__ == '__main__':
    main()
