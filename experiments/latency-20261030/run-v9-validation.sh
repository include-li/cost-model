#!/bin/bash
set -u
cd /home/li/dcu/cost-model-mix
base=$PWD/experiments/latency-20261030
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 PYTHONPATH="$base/optimized-v9/src"
status=0
run_phase() {
 local name=$1; shift
 if "$@" > "$base/v9-$name.log" 2>&1; then rc=0; else rc=$?; fi
 printf '%s\t%s\n' "$name" "$rc" >> "$base/v9-status.tsv"
 printf 'phase=%s exit_code=%s log=%s\n' "$name" "$rc" "$base/v9-$name.log"
 if [ "$rc" != 0 ]; then status=1; tail -c 2500 "$base/v9-$name.log"; fi
}
run_phase optimized-all python3 tools/benchmark_first_selection.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --output "$base/optimized-v9-all"
run_phase paired-audit python3 tools/audit_selection_latency.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --baseline "$base/baseline-matched60" --baseline "$base/baseline-random-fair" --optimized "$base/optimized-v9-all" --output "$base/paired-audit-v9.json"
run_phase hard81-quality python3 "$base/optimized-v9/tools/run_independent_parallel.py" --config "$base/quality-mix.json" --pool data/prepared/pools/hard81-restored-v2/manifest.json --output predictions/latency-20261030-hard81-mix-v9 --workers 2
req=$(python3 -c "import json;print(json.load(open('data/prepared/pools/score60-center-zhiyuan-v1/manifest.json'))['groups'][0]['request'])")
run_phase final-profile python3 "$base/measure.py" --request "$req" --output "$base/optimized-v9-profile6" --limit 6 --profile
req=$(python3 -c "import json;print(next(g['request'] for g in json.load(open('data/prepared/pools/random-layout-latency-v1/manifest.json'))['groups'] if g['operator']=='reshape_and_cache'))")
run_phase minimal-cli python3 -m cost_model_mix predict --config configs/native-ranking-v1.json --request "$req" --output "$base/minimal-cli-v9.json" --mode mix --diagnostics minimal
exit "$status"
