"""Serial 55-pool campaign with independent CPU candidate workers.

Each pool is isolated in a process. Failure is recorded and the next pool runs.
Workers see only the timing-free prepared request/artifact closure. Numerical
and timing labels are consumed later by the separate evaluator.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import hashlib
import json
import multiprocessing
from pathlib import Path
import subprocess
import sys
import time
import traceback

from cost_model_mix.api import Predictor
from cost_model_mix.selection import shared_layer_input, stops_operator
from cost_model_mix._resources import prediction_config
from cost_model_mix.execution import RequestAnalysisSession, execution_scope, fast_prediction
from cost_model_mix.inputs import validate_request

_predictor = None
_request = None
_session = None


def write(path, data):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, sort_keys=True, allow_nan=False))
    temporary.replace(path)


def initialize(predictor, request, compact_ttgir=False):
    global _predictor, _request, _session, _compact_ttgir
    _predictor, _request = predictor, request
    _compact_ttgir = compact_ttgir
    _predictor._prepare_request(request)
    _session = RequestAnalysisSession()


def score(candidate, layer):
    with execution_scope('fast', session=_session, selection_only=_compact_ttgir and layer == 'ttgir'):
        return _predictor._score_candidate(_request, candidate, layer)


def one(entry, output, jobs, input_facts=None, mode='mix', compact_ttgir=False):
    output.mkdir(parents=True, exist_ok=False)
    payload = Path(entry['request']).read_bytes()
    if hashlib.sha256(payload).hexdigest() != entry['request_sha256']:
        raise ValueError('Prepared request identity mismatch')
    request = json.loads(payload)
    request['baseline_id']=entry['baseline_id']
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
            for layer in request['read_contract']:request['read_contract'][layer].update(fact['read_contract'])
    config = prediction_config()
    config['analysis_timeouts_by_layer'] = {'ttgir': 180, 'isa': 180}
    config['numeric_resolution'] = 0.
    predictor = Predictor(config)
    started = time.monotonic()
    progress = {'operator': entry['operator'], 'candidate_count': len(request['candidates']), 'layers': {}}
    write(output / 'progress.json', progress)
    if mode == 'ttgir-only':
        layer_progress = {'requested': len(request['candidates']), 'completed': 0}
        progress['layers']['ttgir'] = layer_progress
        last_update = 0.

        def on_score(event):
            nonlocal last_update
            if event['event'] != 'score_completed':
                return
            layer_progress['completed'] += 1
            now = time.monotonic()
            progress.update(wall_seconds=now - started, last_candidate=event['candidate_id'],
                            last_status=event['status'], last_reason=event['reason_code'])
            if now - last_update >= 30 or layer_progress['completed'] == layer_progress['requested']:
                write(output / 'progress.json', progress)
                last_update = now

        predictor.score_observer = on_score
        with predictor:
            with execution_scope('fast', selection_only=compact_ttgir):
                result = predictor._predict(request, mode=mode, jobs=jobs)
        progress['wall_seconds'] = time.monotonic() - started
        write(output / 'progress.json', progress)
    else:
        validate_request(request, verify_hashes=False)
        with ProcessPoolExecutor(max_workers=jobs, mp_context=multiprocessing.get_context('fork'),
                                 initializer=initialize, initargs=(predictor, request, compact_ttgir)) as workers:
            def batch(candidates, layer):
                rows = {}
                pending = {workers.submit(score, candidate, layer): candidate['id'] for candidate in candidates}
                progress['layers'][layer] = {'requested': len(candidates), 'completed': 0}
                last_update = 0.
                shared = shared_layer_input(request['candidates'], layer)
                stop = None
                for future in as_completed(pending):
                    cid = pending[future]
                    if future.cancelled():
                        row = {'status': 'unscorable', 'score': None, 'layer': layer,
                               'execution_status': 'cancelled', 'analysis_invoked': False,
                               'reason_code': 'operator_stop_cancelled',
                               'reason': 'Operator analysis stopped after a proved runtime control dependency'}
                    else:
                        try:
                            row = future.result()
                        except Exception as error:
                            row = {'status': 'unscorable', 'score': None, 'layer': layer,
                                   'execution_status': 'failed', 'analysis_invoked': True,
                                   'reason_code': 'worker_failure', 'reason': str(error)}
                    rows[cid] = row
                    if stops_operator(row, shared) and stop is None:
                        stop = cid
                        for task in pending:
                            task.cancel()
                    progress['layers'][layer]['completed'] = len(rows)
                    now = time.monotonic()
                    if now - last_update >= 30 or len(rows) == len(candidates):
                        progress['wall_seconds'] = now - started
                        progress['last_candidate'] = cid
                        progress['last_status'] = row['status']
                        progress['last_reason'] = row.get('reason_code')
                        write(output / 'progress.json', progress)
                        last_update = now
                return rows

            with execution_scope('fast'):
                result = predictor._predict(request, mode=mode, score_batch=batch)
    result['analysis_seconds'] = time.monotonic() - started
    result['workers'] = jobs
    result['compact_ttgir'] = compact_ttgir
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
                                    'selected': result['selected_candidate'], 'calls': result['calls']})
    print(json.dumps({'operator': entry['operator'], 'seconds': result['analysis_seconds'],
                      'selected': result['selected_candidate'], 'calls': result['calls'],
                      'stop': result.get('operator_stop'), 'execution_failure': result.get('execution_failure')}), flush=True)
    return int(incomplete)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('pools', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--jobs', type=int, default=8)
    parser.add_argument('--input-facts',type=Path)
    parser.add_argument('--mode', choices=('mix', 'ttgir-only', 'isa-only'), default='mix')
    parser.add_argument('--compact-ttgir', action='store_true', help='Use the production compact TTGIR-only score path')
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--operator')
    selection.add_argument('--operators',nargs='+',help='Focused serial campaign; complete pools, no candidate filtering')
    args = parser.parse_args()
    if args.compact_ttgir and args.mode != 'ttgir-only':
        parser.error('--compact-ttgir requires --mode ttgir-only')
    if args.jobs < 1 or (args.mode != 'ttgir-only' and args.jobs > 16):
        parser.error('--jobs must be positive (maximum 16 outside ttgir-only)')
    index = json.loads((args.pools / 'index.json').read_text())
    if len(index) != 55 or sum(row['candidates'] for row in index) != 14778:
        raise ValueError('Unexpected frozen pool domain')
    if args.operator:
        entry = next(row for row in index if row['operator'] == args.operator)
        return one(entry, args.output, args.jobs, args.input_facts, args.mode, args.compact_ttgir)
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
                str(destination), '--jobs', str(args.jobs), '--operator', entry['operator'], '--mode', args.mode]
            if args.input_facts is not None:command+=['--input-facts',str(args.input_facts)]
            if args.compact_ttgir:command.append('--compact-ttgir')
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
