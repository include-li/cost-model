#!/usr/bin/env python3
"""Resume a frozen independent run without overwriting completed predictions.

The model/source/asset hashes must be IDENTICAL to the interrupted run. This is
same-run checkpoint recovery, not replay of another policy. Restored rows and
cold-cache process epochs are explicit; they are not algorithmic speedups.
"""
import argparse
import copy
from contextlib import redirect_stdout, redirect_stderr
from concurrent.futures import ProcessPoolExecutor, as_completed
import fcntl
import multiprocessing
import os
from pathlib import Path
import signal
import sys
import time
import traceback

import run_independent_parallel as worker
from cost_model_mix.benchmark.selection_evaluate import evaluate, read_bound_json
from cost_model_mix.storage import digest, identity, read_json, write_json

ROOT = worker.ROOT


def code_hash(frozen):
    prefix = str(ROOT/'src'/'cost_model_mix') + '/'
    return identity({str(Path(p).relative_to(ROOT)): h for p, h in frozen.items()
                     if p.startswith(prefix) and p.endswith('.py')})


def validate_prediction(prediction, request, mode, prediction_config, expected_code):
    effective = dict(prediction_config, selection_strategy='independent-score', mode=mode)
    checks = (prediction.get('schema') == 'mix-selection.v1',
              prediction.get('request_hash') == identity(request),
              prediction.get('code_hash') == expected_code,
              prediction.get('mode') == mode,
              prediction.get('selection_strategy') == 'independent-score',
              prediction.get('candidate_count') == len(request['candidates']),
              prediction.get('effective_prediction_config') == effective,
              prediction.get('effective_config_hash') == identity(effective))
    if not all(checks):
        raise ValueError('Saved prediction is not from this frozen request/model/policy: '+mode)
    ids = {c['id'] for c in request['candidates']}
    if not set(prediction.get('best_candidate_set', [])) <= ids:
        raise ValueError('Saved prediction contains an unknown candidate')
    return prediction


def frozen_check(frozen):
    changed = [p for p, expected in frozen.items() if not Path(p).is_file() or digest(p) != expected]
    old_source = {p for p in frozen if p.startswith(str(ROOT/'src')+'/') and p.endswith('.py')}
    current_source = {str(p) for p in (ROOT/'src').rglob('*.py')}
    changed += sorted(current_source-old_source)
    if changed:
        raise ValueError('Frozen model/assets drifted; cannot resume: '+repr(changed[:5]))


def _resume_group_work(group, modes, output, attempt, expected_code, prediction_config):
    start = time.monotonic()
    output = Path(output)
    request, _ = read_bound_json(group['request'], group['request_sha256'])
    status = {'group_id': group['id'], 'exit_code': 0, 'modes': {}, 'resume_attempt': attempt}
    restored = {}
    checkpoint = {'ttgir': {}, 'isa': {}}
    for mode in modes:
        path = output/'predictions'/mode/(group['id']+'.json')
        if path.exists():
            prediction = validate_prediction(read_json(path), request, mode, prediction_config, expected_code)
            restored[mode] = prediction
            for layer, scores in prediction['candidate_scores'].items():
                checkpoint[layer].update(scores)
    predictor = worker.PREDICTOR
    if predictor.code_hash != expected_code:
        raise ValueError('Worker source identity differs from frozen run')
    original_score = predictor._score_candidate

    def restored_score(req, candidate, layer):
        row = checkpoint[layer].get(candidate['id'])
        if row is None:
            return original_score(req, candidate, layer)
        row = copy.deepcopy(row)
        row.update(cache_hit=True, analysis_invoked=False, analysis_source='same-run-checkpoint',
                   checkpoint_restored=True, checkpoint_original_analysis_seconds=row.get('analysis_seconds'),
                   analysis_seconds=0.)
        return row

    log = output/'logs'/(group['id']+'.'+attempt+'.log')
    predictor._score_candidate = restored_score
    try:
        with log.open('w') as stream, redirect_stdout(stream), redirect_stderr(stream):
            for mode in modes:
                try:
                    if mode in restored:
                        prediction = restored[mode]
                    else:
                        prediction = predictor.predict(request, mode, 'independent-score')
                        path = output/'predictions'/mode/(group['id']+'.json')
                        if path.exists():
                            raise ValueError('Refusing to overwrite an existing prediction')
                        write_json(path, prediction)
                    status['modes'][mode] = {'exit_code': 0, 'calls': prediction['calls'],
                                            'selected': prediction['selected_candidate'],
                                            'restored_prediction': mode in restored}
                except Exception:
                    traceback.print_exc()
                    status['modes'][mode] = {'exit_code': 1}
                    status['exit_code'] = 1
    finally:
        predictor._score_candidate = original_score
    status['elapsed_seconds'] = time.monotonic()-start
    return status


def release_group_cache(predictor):
    """Bound evidence/program lifetimes without changing a group's scoring.

    All modes of this group already completed, so within-group at-most-once
    analysis and cache reuse remain intact. Cross-group reuse is deliberately
    disabled; cold/warm timings must not be compared as algorithmic speedups.
    """
    import gc
    import ctypes
    def rss():
        return int(Path('/proc/self/statm').read_text().split()[1])*os.sysconf('SC_PAGE_SIZE')
    before = rss()
    evicted = len(getattr(predictor, 'candidate_score_cache', {}))
    for field in ('candidate_score_cache', 'cache', 'evidence_cache', 'analysis_failures'):
        cache = getattr(predictor, field, None)
        if isinstance(cache, dict):
            cache.clear()
    for layer, model in list(predictor.models.items()):
        if model is None:
            continue
        diagnostic = {}
        predictor._reset_score_model(layer, diagnostic)
        if diagnostic.get('model_reset_error'):
            raise RuntimeError('Group cache release cannot reconstruct model: '+diagnostic['model_reset_error'])
    gc.collect()
    library = ctypes.CDLL(None)
    trim = getattr(library, 'malloc_trim', None)
    if trim is not None:
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        trim(0)
    return {'scope': 'group-local caches; no cross-group evidence/program retention',
            'cached_scores_evicted': evicted, 'rss_before_bytes': before,
            'rss_after_bytes': rss(), 'malloc_trim_available': trim is not None}


def resume_group(*args):
    # Inner function locals (including huge geometry/evidence rows) must have
    # died before collecting/trimming, not still be held by this frame.
    try:
        result = _resume_group_work(*args)
    finally:
        released = release_group_cache(worker.PREDICTOR)
    result['group_cache_release'] = released
    return result


def run(output, workers=2):
    if type(workers) is not int or not 1 <= workers <= 2:
        raise ValueError('Use one or two persistent CPU workers')
    output = Path(output).resolve()
    with (output/'resume.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        manifest = read_json(output/'run_manifest.json')
        if manifest['status'] in ('finished', 'finished_with_execution_failures'):
            raise ValueError('Run is already complete')
        frozen = manifest['code_and_asset_hashes']
        print('checking_frozen_files='+str(len(frozen)), flush=True)
        frozen_check(frozen)
        pool, _ = read_bound_json(manifest['pool'], manifest['pool_sha256'])
        config = manifest['configuration']
        modes = manifest['modes']
        expected_code = code_hash(frozen)
        statuses = {row['group_id']: row for row in read_json(output/'statuses.json')} if (output/'statuses.json').exists() else {}
        groups = [g for g in pool['groups'] if g['status'] == 'ready']
        if set(statuses)-{g['id'] for g in groups}:
            raise ValueError('Checkpoint status contains unknown groups')
        saved_hashes = {}
        pending = []
        for group in groups:
            request, _ = read_bound_json(group['request'], group['request_sha256'])
            complete = True
            for mode in modes:
                path = output/'predictions'/mode/(group['id']+'.json')
                if path.exists():
                    validate_prediction(read_json(path), request, mode, config['prediction'], expected_code)
                    saved_hashes[str(path)] = digest(path)
                else:
                    complete = False
            if not complete or group['id'] not in statuses:
                pending.append(group)
        # Subsequent recoveries pin the previously restored prediction bytes.
        previous = manifest.get('checkpoint_prediction_hashes', {})
        if any(saved_hashes.get(p) != h for p, h in previous.items()):
            raise ValueError('Previously restored checkpoint prediction changed')
        manifest['checkpoint_prediction_hashes'] = saved_hashes
        attempt = 'resume-'+str(len(manifest.get('resume_attempts', []))+1)
        receipt = {'id': attempt, 'controller': str(Path(__file__).resolve()), 'controller_sha256': digest(__file__),
            'started_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'pid': os.getpid(),
            'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
            'python_version': sys.version, 'restored_groups': len(groups)-len(pending),
            'pending_groups': len(pending), 'process_cache_epoch': 'new cold workers; group-local candidate/model caches, no cross-group retention; checkpoint reuse is not a model speedup'}
        manifest.setdefault('resume_attempts', []).append(receipt)
        manifest.update(status='running', workers=workers)
        write_json(output/'run_manifest.json', manifest)
        print('restored_groups='+str(receipt['restored_groups'])+' pending_groups='+str(len(pending)), flush=True)
        previous_handlers = {}
        def interrupted(signum, frame):
            raise InterruptedError('controller received signal '+str(signum))
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous_handlers[signum] = signal.signal(signum, interrupted)
        executor = None
        try:
            executor = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('spawn'),
                                           initializer=worker._initialize, initargs=(config['prediction'],))
            jobs = {executor.submit(resume_group, group, modes, str(output), attempt, expected_code, config['prediction']):group['id']
                    for group in pending}
            for job in as_completed(jobs):
                gid = jobs[job]
                try:
                    status = job.result()
                except Exception:
                    status = {'group_id': gid, 'exit_code': 1, 'resume_attempt': attempt, 'worker_error': traceback.format_exc()}
                statuses[gid] = status
                write_json(output/'statuses.json', sorted(statuses.values(), key=lambda row: row['group_id']))
                print('completed='+str(len(statuses))+'/'+str(len(groups))+' group='+gid+' exit_code='+str(status['exit_code']), flush=True)
            executor.shutdown(wait=True)
            executor = None
            frozen_check(frozen)
            if any(digest(p) != h for p, h in saved_hashes.items()):
                raise ValueError('Resume overwrote an existing prediction')
            manifest.update(mutated_files=[], prediction_hashes={str(p): digest(p) for p in (output/'predictions').rglob('*.json')}, status='evaluating')
            write_json(output/'run_manifest.json', manifest)
            metrics = evaluate(manifest['pool'], output/'predictions', output/'evaluation', config['evaluation'])
            failed = any(row['exit_code'] for row in statuses.values())
            manifest['status'] = 'finished_with_execution_failures' if failed else 'finished'
            receipt['finished_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            print('finished_groups='+str(len(statuses))+' quality_targets_met='+str(metrics['quality_targets_met']), flush=True)
            return int(failed)
        except BaseException as exc:
            manifest.update(status='interrupted' if isinstance(exc, (InterruptedError, KeyboardInterrupt)) else 'failed',
                            error_type=type(exc).__name__, error=str(exc))
            receipt['interrupted_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)
                for child in multiprocessing.active_children():
                    child.terminate()
                for child in multiprocessing.active_children():
                    child.join(timeout=5)
            raise
        finally:
            write_json(output/'run_manifest.json', manifest)
            for signum, handler in previous_handlers.items():
                signal.signal(signum, handler)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    raise SystemExit(run(args.run, args.workers))
