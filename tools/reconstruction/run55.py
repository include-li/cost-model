"""Serial 55-pool campaign with independent CPU candidate workers.

Each pool is isolated in a process. Failure is recorded and the next pool runs.
Workers see only the timing-free prepared request/artifact closure. Numerical
and timing labels are consumed later by the separate evaluator.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback

from cost_model_ttgir.api import Predictor
from cost_model_ttgir.execution import execution_scope, fast_prediction

_predictor = None
_request = None
_session = None


def write(path, data):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, sort_keys=True, allow_nan=False))
    temporary.replace(path)


def one(entry, output, jobs, input_facts=None, output_mode='fast'):
    output.mkdir(parents=True, exist_ok=False)
    payload = Path(entry['request']).read_bytes()
    if hashlib.sha256(payload).hexdigest() != entry['request_sha256']:
        raise ValueError('Prepared request identity mismatch')
    request = json.loads(payload)
    initializer_sha=None
    if input_facts is not None:
        manifest=json.loads((input_facts/'manifest.json').read_text())
        fact=manifest.get('operators',{}).get(entry['operator'])
        if fact is not None:
            if hashlib.sha256(Path(fact['path']).read_bytes()).hexdigest()!=fact['sha256']:
                raise ValueError('Initializer artifact changed')
            request['input_facts']=fact['path'];initializer_sha=fact['sha256']
            closure=output/'input-proof';closure.mkdir()
            receipt={}
            for name,expected in fact['read_contract'].items():
                content=Path(name).read_bytes()
                if hashlib.sha256(content).hexdigest()!=expected:raise ValueError('Initializer proof closure changed')
                saved=expected+Path(name).suffix;(closure/saved).write_bytes(content)
                receipt[name]={'sha256':expected,'saved':saved}
            write(closure/'receipt.json',{'artifact':fact['path'],'files':receipt})
            request['read_contract'].update(fact['read_contract'])
    started = time.monotonic()
    progress = {'operator': entry['operator'], 'requested': len(request['candidates']), 'completed': 0}
    write(output / 'progress.json', progress)
    last_update = 0.

    def on_score(event):
        nonlocal last_update
        if event['event'] != 'score_completed':
            return
        progress['completed'] += 1
        now = time.monotonic()
        progress.update(wall_seconds=now - started, last_candidate=event['candidate_id'],
                        last_status=event['status'], last_reason=event['reason_code'])
        if now - last_update >= 30 or progress['completed'] == progress['requested']:
            write(output / 'progress.json', progress)
            last_update = now

    with Predictor(score_observer=on_score) as predictor:
        with execution_scope(output_mode, selection_only=True):
            result = predictor._predict(request, jobs=jobs)
    progress['wall_seconds'] = time.monotonic() - started
    write(output / 'progress.json', progress)
    result['workers'] = jobs
    result['baseline_id']=entry['baseline_id']
    result['pool_identity'] = entry['request_sha256']
    result['input_facts_sha256']=initializer_sha
    with gzip.open(output / 'score-details.json.gz', 'wt') as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
    compact = fast_prediction(result)
    compact.update(workers=jobs, pool_identity=entry['request_sha256'],input_facts_sha256=initializer_sha)
    write(output / 'prediction.json', compact)
    incomplete = result.get('execution_status') == 'incomplete'
    write(output / 'complete.json', {'status': 'incomplete' if incomplete else 'completed',
                                    'seconds': result['analysis_seconds'],
                                    'selected': result['selected_candidate'], 'score_requests': result['analysis_counts']['score_requests']})
    print(json.dumps({'operator': entry['operator'], 'seconds': result['analysis_seconds'],
                      'selected': result['selected_candidate'], 'score_requests': result['analysis_counts']['score_requests'],
                      'stop': result.get('operator_stop'), 'execution_failure': result.get('execution_failure')}), flush=True)
    return int(incomplete)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pools', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--input-facts',type=Path)
    parser.add_argument('--output-mode', choices=('fast', 'evidence'), default='fast')
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--operator')
    selection.add_argument('--operators',nargs='+',help='Focused serial campaign; complete pools, no candidate filtering')
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    index = json.loads((args.pools / 'index.json').read_text())
    if len(index) != 55 or sum(row['candidates'] for row in index) != 14778:
        raise ValueError('Unexpected frozen pool domain')
    if args.operator:
        entry = next(row for row in index if row['operator'] == args.operator)
        return one(entry, args.output, args.jobs, args.input_facts, args.output_mode)
    if args.operators:
        wanted=set(args.operators)
        if len(wanted)!=len(args.operators) or not wanted<={row['operator'] for row in index}:
            raise ValueError('Unknown or duplicated focused operator')
        index=[row for row in index if row['operator'] in wanted]
    args.output.mkdir(parents=True, exist_ok=False)
    results = []
    started = time.monotonic()
    for entry in index:
        destination = args.output / entry['operator']
        with (args.output / (entry['operator'] + '.log')).open('wb') as log:
            command=[sys.executable, '-B', str(Path(__file__).resolve()), str(args.pools),
                str(destination), '--jobs', str(args.jobs), '--operator', entry['operator'], '--output-mode', args.output_mode]
            if args.input_facts is not None:command+=['--input-facts',str(args.input_facts)]
            code = subprocess.run(command,
                stdout=log, stderr=subprocess.STDOUT).returncode
        record = {'operator': entry['operator'], 'exit_code': code}
        if (destination / 'complete.json').is_file():
            record.update(json.loads((destination / 'complete.json').read_text()))
        results.append(record)
        write(args.output / 'progress.json', {'completed': len(results), 'total': len(index), 'results': results})
        print(json.dumps(record), flush=True)
    write(args.output / 'complete.json', {'operators': len(results), 'seconds': time.monotonic() - started,
                                         'requested_operators':[row['operator'] for row in index], 'results': results})
    return int(any(row['exit_code'] for row in results))


if __name__ == '__main__':
    raise SystemExit(main())
