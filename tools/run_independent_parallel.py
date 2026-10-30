#!/usr/bin/env python3
"""Frozen independent-score suite, with <=2 persistent CPU worker processes.

Parallelism changes neither prices nor selection. Each worker runs all modes
for a group serially and keeps its timing-blind candidate cache. No GPU work.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import redirect_stdout, redirect_stderr
import json
import multiprocessing
import os
from pathlib import Path
import shutil
import time
import traceback

from cost_model_mix.api import Predictor
from cost_model_mix.benchmark.selection_evaluate import baseline_preflight, evaluate, read_bound_json
from cost_model_mix.configuration import validate_modes, validate_prediction_config
from cost_model_mix.storage import digest, read_json, write_json

ROOT = Path(__file__).resolve().parents[1]
PREDICTOR = None
DIAGNOSTICS = "full"


def _initialize(prediction,diagnostics="full"):
    global PREDICTOR,DIAGNOSTICS
    DIAGNOSTICS=diagnostics
    def observe(event):
        print('score_event='+json.dumps(dict(event, wall_clock=time.strftime('%Y-%m-%dT%H:%M:%S%z')), sort_keys=True), flush=True)
    PREDICTOR = Predictor(prediction, score_observer=observe)


def _group_work(group, modes, output):
    output = Path(output)
    start = time.monotonic()
    status = {'group_id': group['id'], 'modes': {}, 'exit_code': 0}
    request, _ = read_bound_json(group['request'], group['request_sha256'])
    log = output/'logs'/(group['id']+'.log')
    with log.open('w') as stream, redirect_stdout(stream), redirect_stderr(stream):
        for mode in modes:
            try:
                prediction = (PREDICTOR.predict(request, mode) if DIAGNOSTICS=='full'
                              else PREDICTOR.predict(request, mode, diagnostics=DIAGNOSTICS))
                write_json(output/'predictions'/mode/(group['id']+'.json'), prediction)
                status['modes'][mode] = {'exit_code': 0, 'calls': prediction['calls'],
                                         'selected': prediction['selected_candidate']}
            except Exception:
                traceback.print_exc()
                status['modes'][mode] = {'exit_code': 1}
                status['exit_code'] = 1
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
    for field in ('candidate_score_cache',):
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


def _group(group, modes, output):
    try:
        result = _group_work(group, modes, output)
    finally:
        released = release_group_cache(PREDICTOR)
    result['group_cache_release'] = released
    return result


def snapshot(config_path, pool_path, config, pool, baseline):
    frozen = {str(p): digest(p) for p in (ROOT/'src').rglob('*.py')}
    frozen[str(Path(__file__).resolve())] = digest(__file__)
    frozen.update(baseline['hashes'])
    frozen[str(Path(config_path).resolve())] = digest(config_path)
    frozen[str(Path(pool_path).resolve())] = digest(pool_path)
    for group in pool['groups']:
        if group['status'] != 'ready': continue
        request, _ = read_bound_json(group['request'], group['request_sha256'])
        frozen[group['request']] = group['request_sha256']
        for contract in request['read_contract'].values():
            for path, expected in contract.items():
                if path in frozen and frozen[path] != expected:
                    raise ValueError('Inconsistent frozen input identity')
                frozen[path] = expected
    for p in (ROOT/'data/prepared/reference').rglob('*'):
        if p.is_file(): frozen[str(p)] = digest(p)
    for p in Path(config['prediction']['calibration_root']).rglob('*.csv'):
        frozen[str(p)] = digest(p)
    if any(not Path(p).is_file() or digest(p) != expected for p, expected in frozen.items()):
        raise ValueError('Frozen inputs drifted before execution')
    return frozen


def run(config_path, pool_path, output, workers=2, diagnostics="full"):
    if type(workers) is not int or not 1 <= workers <= 2:
        raise ValueError('Use one or two persistent workers on this host')
    output = Path(output).resolve()
    if output.exists(): raise ValueError('Immutable output already exists')
    config, config_hash = read_bound_json(config_path)
    pool, pool_hash = read_bound_json(pool_path)
    validate_prediction_config(config['prediction'])
    if config['prediction'].get('selection_strategy') != 'independent-score':
        raise ValueError('Explicit independent-score config required')
    modes = validate_modes(config['suite']['modes'])
    baseline = baseline_preflight(pool, config['evaluation'])
    frozen = snapshot(config_path, pool_path, config, pool, baseline)
    if frozen[str(Path(config_path).resolve())] != config_hash or frozen[str(Path(pool_path).resolve())] != pool_hash:
        raise ValueError('Configuration/pool drifted before snapshot')
    output.mkdir(parents=True); (output/'logs').mkdir()
    write_json(output/'config.json', config)
    shutil.copytree(ROOT/'src', output/'code'/'src', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(__file__, output/'code'/Path(__file__).name)
    if diagnostics not in ('full','minimal'):raise ValueError('Invalid diagnostics level')
    manifest = {'diagnostics':diagnostics,'schema': 'mix-run.v1', 'pool': str(Path(pool_path).resolve()), 'pool_sha256': pool_hash,
        'configuration': config, 'selection_strategy': 'independent-score', 'status': 'running',
        'modes': modes, 'workers': workers, 'code_and_asset_hashes': frozen,
        'execution_model': 'persistent parallel CPU workers; keyed candidate cache; not independent cold-mode timing'}
    write_json(output/'run_manifest.json', manifest)
    groups = [g for g in pool['groups'] if g['status'] == 'ready']
    statuses = []
    try:
        with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('spawn'),
                initializer=_initialize, initargs=(config['prediction'],diagnostics)) as executor:
            jobs = {executor.submit(_group, group, modes, str(output)): group['id'] for group in groups}
            for job in as_completed(jobs):
                group_id = jobs[job]
                try: status = job.result()
                except Exception:
                    status = {'group_id': group_id, 'exit_code': 1, 'worker_error': traceback.format_exc()}
                statuses.append(status)
                write_json(output/'statuses.json', sorted(statuses, key=lambda row: row['group_id']))
                print('completed='+str(len(statuses))+'/'+str(len(groups))+' group='+group_id+
                      ' exit_code='+str(status['exit_code']), flush=True)
        changed = [p for p, expected in frozen.items() if not Path(p).is_file() or digest(p) != expected]
        manifest.update(mutated_files=changed, prediction_hashes={str(p): digest(p) for p in (output/'predictions').rglob('*.json')})
        if changed: raise ValueError('Frozen code/assets drifted during execution')
        manifest['status'] = 'evaluating'; write_json(output/'run_manifest.json', manifest)
        metrics = evaluate(pool_path, output/'predictions', output/'evaluation', config['evaluation'])
        manifest['status'] = 'finished' if not any(s['exit_code'] for s in statuses) else 'finished_with_execution_failures'
        print('finished_groups='+str(len(statuses))+' quality_targets_met='+str(metrics['quality_targets_met']), flush=True)
        return int(any(s['exit_code'] for s in statuses))
    except BaseException as exc:
        manifest.update(status='failed', error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        write_json(output/'run_manifest.json', manifest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', required=True)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--diagnostics',choices=('full','minimal'),default='full')
    args = parser.parse_args()
    raise SystemExit(run(args.config, args.pool, args.output, args.workers, args.diagnostics))
