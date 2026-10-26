#!/usr/bin/env python3
"""CPU-only Q18 benchmark on an existing frozen real candidate pool.

No all-pairs replay, compilation, GPU work or new measurement. This reports a
single independent mode and its hot-cache repeat. Missing pairwise baselines
are explicit; this benchmark alone CANNOT certify the relative quality target.
"""
import argparse
from pathlib import Path
import shutil
import time

from cost_model_mix.benchmark.selection_evaluate import evaluate, read_bound_json
from cost_model_mix.ranking_api import RankingPredictor
from cost_model_mix.storage import digest, write_json
from run_independent_parallel import snapshot, ROOT, release_group_cache


def run(config_path, pool_path, output, mode='isa-only'):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('Immutable benchmark output already exists')
    config, config_hash = read_bound_json(config_path)
    pool, pool_hash = read_bound_json(pool_path)
    if config['prediction'].get('independent_score_policy') != 'native-ranking':
        raise ValueError('Explicit native-ranking policy required')
    frozen = snapshot(config_path, pool_path, config, pool, {'hashes': {}})
    frozen[str(Path(__file__).resolve())] = digest(__file__)
    if frozen[str(Path(config_path).resolve())] != config_hash or frozen[str(Path(pool_path).resolve())] != pool_hash:
        raise ValueError('Configuration/pool drifted before execution')
    output.mkdir(parents=True)
    shutil.copytree(ROOT/'src', output/'code'/'src', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(__file__, output/'code'/Path(__file__).name)
    manifest = {'schema': 'native-ranking-existing-pool-benchmark.v1', 'status': 'running',
        'pool': str(Path(pool_path).resolve()), 'pool_sha256': pool_hash,
        'configuration': config, 'mode': mode, 'code_and_asset_hashes': frozen,
        'hardware_work_performed': False, 'legacy_baselines_not_reexecuted': True,
        'does_not_certify_relative_quality_target': True}
    write_json(output/'run_manifest.json', manifest)
    try:
        start = time.monotonic()
        predictor = RankingPredictor(config['prediction'])
        manifest['initialization_seconds'] = time.monotonic()-start
        rows = []
        for group in pool['groups']:
            if group['status'] != 'ready':
                continue
            request, _ = read_bound_json(group['request'], group['request_sha256'])
            cold = predictor.predict(request, mode)
            write_json(output/'predictions'/mode/(group['id']+'.json'), cold)
            hot = predictor.predict(request, mode)
            write_json(output/'hot-predictions'/mode/(group['id']+'.json'), hot)
            for layer, scores in cold['candidate_scores'].items():
                for cid, score in scores.items():
                    after = hot['candidate_scores'][layer][cid]
                    if (score.get('score'), score.get('status'), score.get('reason_code')) != (after.get('score'), after.get('status'), after.get('reason_code')):
                        raise ValueError('Hot-cache repeat changed scoring contract')
            rows.append({'group': group['id'], 'candidate_count': cold['candidate_count'],
                'selected_candidate': cold['selected_candidate'], 'calls': cold['calls'],
                'cold_seconds': cold['analysis_seconds'], 'hot_seconds': hot['analysis_seconds'],
                'cold_analysis_counts': cold['analysis_counts'], 'hot_analysis_counts': hot['analysis_counts']})
            release_group_cache(predictor)
            print('scored_candidates='+str(cold['candidate_count'])+' selected='+str(cold['selected_candidate']), flush=True)
        changed = [p for p, expected in frozen.items() if not Path(p).is_file() or digest(p) != expected]
        manifest['mutated_files'] = changed
        if changed:
            raise ValueError('Frozen inputs drifted during benchmark')
        # Independent evaluation reads timing only AFTER timing-blind scoring.
        evaluation = dict(config['evaluation'], pairwise_baselines={}, pairwise_baseline_roles={})
        metrics = evaluate(pool_path, output/'predictions', output/'evaluation', evaluation)
        write_json(output/'metrics.json', {'groups': rows, 'required_baselines_complete': metrics['required_baselines_complete'],
                                         'quality_targets_met': metrics['quality_targets_met'], 'models': metrics['models']})
        manifest['status'] = 'finished'
    except BaseException as exc:
        manifest.update(status='failed', error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        write_json(output/'run_manifest.json', manifest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--pool', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=('mix', 'isa-only', 'ttgir-only'), default='isa-only')
    args = parser.parse_args()
    run(args.config, args.pool, args.output, args.mode)
