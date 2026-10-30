#!/bin/bash
set -u
cd /home/li/dcu/cost-model-mix
base=$PWD/experiments/latency-20261030
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
status=0
for variant in baseline optimized-v3; do
 PYTHONPATH="$base/$variant/src" python3 tools/benchmark_first_selection.py --pool data/prepared/pools/random-layout-latency-v1/manifest.json --output "$base/$variant-random" > "$base/$variant-random.log" 2>&1
 rc=$?; printf '%s-random %s\n' "$variant" "$rc" >> "$base/comparison-status.txt"; [ "$rc" = 0 ] || status=1
done
PYTHONPATH="$base/optimized-v3/src" python3 tools/benchmark_first_selection.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --output "$base/optimized-v3-full60" > "$base/optimized-v3-full60.log" 2>&1
rc=$?; printf 'optimized-v3-full60 %s\n' "$rc" >> "$base/comparison-status.txt"; [ "$rc" = 0 ] || status=1
exit "$status"
