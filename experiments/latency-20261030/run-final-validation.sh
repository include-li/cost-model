#!/bin/bash
set -u
cd /home/li/dcu/cost-model-mix
base=$PWD/experiments/latency-20261030
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
status=0
run_phase() {
 local name=$1; shift
 if "$@" > "$base/final-$name.log" 2>&1; then rc=0; else rc=$?; fi
 printf '%s\t%s\n' "$name" "$rc" >> "$base/final-status.tsv"
 printf 'phase=%s exit_code=%s log=%s\n' "$name" "$rc" "$base/final-$name.log"
 if [ "$rc" != 0 ]; then status=1; tail -c 2500 "$base/final-$name.log"; fi
}
printf 'Waiting for existing independent 60-candidate baseline; no duplicate run.\n'
while [ ! -f "$base/baseline-matched60/summary.json" ]; do sleep 300; done
export PYTHONPATH="$base/baseline/src"
run_phase baseline-random-fair python3 tools/benchmark_first_selection.py --pool data/prepared/pools/random-layout-latency-v1/manifest.json --output "$base/baseline-random-fair"
export PYTHONPATH="$base/optimized-v7/src"
run_phase optimized-all python3 tools/benchmark_first_selection.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --output "$base/optimized-v7-all"
run_phase paired-audit python3 tools/audit_selection_latency.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --baseline "$base/baseline-matched60" --baseline "$base/baseline-random-fair" --optimized "$base/optimized-v7-all" --output "$base/paired-audit.json"
run_phase hard81-quality python3 "$base/optimized-v7/tools/run_independent_parallel.py" --config "$base/quality-mix.json" --pool data/prepared/pools/hard81-restored-v2/manifest.json --output predictions/latency-20261030-hard81-mix-v7 --workers 2
req=$(python3 -c "import json;print(json.load(open('data/prepared/pools/score60-center-zhiyuan-v1/manifest.json'))['groups'][0]['request'])")
run_phase final-profile python3 "$base/measure.py" --request "$req" --output "$base/optimized-v7-profile6" --limit 6 --profile
exit "$status"
