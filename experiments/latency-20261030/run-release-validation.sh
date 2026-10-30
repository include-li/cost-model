#!/bin/bash
set -u
cd /home/li/dcu/cost-model-mix
base=$PWD/experiments/latency-20261030
export PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1
status=0
run_phase() {
 local name=$1; shift
 if "$@" > "$base/release-$name.log" 2>&1; then rc=0; else rc=$?; fi
 printf '%s\t%s\n' "$name" "$rc" >> "$base/release-status.tsv"
 printf 'phase=%s exit_code=%s log=%s\n' "$name" "$rc" "$base/release-$name.log"
 if [ "$rc" != 0 ]; then status=1; tail -c 2500 "$base/release-$name.log"; fi
}
export PYTHONPATH="$base/baseline/src"
run_phase baseline108 python3 tools/benchmark_first_selection.py --pool data/prepared/pools/random-layout-cache108-latency-v1/manifest.json --output "$base/baseline-108"
run_phase baseline-new-source python3 tools/benchmark_first_selection.py --pool data/prepared/pools/hard81-new-glu-latency-v2/manifest.json --output "$base/baseline-hard81-new-glu"
export PYTHONPATH="$base/release-final/src"
run_phase optimized-all python3 tools/benchmark_first_selection.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --pool data/prepared/pools/random-layout-cache108-latency-v1/manifest.json --output "$base/release-all"
run_phase paired-large python3 tools/audit_selection_latency.py --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --pool data/prepared/pools/random-layout-latency-v1/manifest.json --pool data/prepared/pools/random-layout-cache108-latency-v1/manifest.json --baseline "$base/baseline-matched60" --baseline "$base/baseline-random-fair" --baseline "$base/baseline-108" --optimized "$base/release-all" --output "$base/release-large-audit.json"
run_phase optimized-new-source python3 tools/benchmark_first_selection.py --pool data/prepared/pools/hard81-new-glu-latency-v2/manifest.json --output "$base/release-hard81-new-glu"
run_phase paired-new-source python3 tools/audit_selection_latency.py --pool data/prepared/pools/hard81-new-glu-latency-v2/manifest.json --baseline "$base/baseline-hard81-new-glu" --optimized "$base/release-hard81-new-glu" --output "$base/release-hard81-new-audit.json"
run_phase hard81-quality python3 "$base/release-final/tools/run_independent_parallel.py" --config "$base/quality-mix.json" --pool data/prepared/pools/hard81-restored-v2/manifest.json --output predictions/latency-20261030-hard81-mix-final --workers 2 --diagnostics minimal
run_phase hard81-quality-audit python3 tools/audit_hard81_quality.py --metrics predictions/latency-20261030-hard81-mix-final/evaluation/metrics.json --output "$base/release-hard81-quality-audit.json"
req=$(python3 -c "import json;print(json.load(open('data/prepared/pools/score60-center-zhiyuan-v1/manifest.json'))['groups'][0]['request'])")
run_phase final-profile python3 "$base/measure.py" --request "$req" --output "$base/release-profile6" --limit 6 --profile
req=$(python3 -c "import json;print(next(g['request'] for g in json.load(open('data/prepared/pools/random-layout-latency-v1/manifest.json'))['groups'] if g['operator']=='reshape_and_cache'))")
run_phase minimal-cli python3 -m cost_model_mix predict --config configs/native-ranking-v1.json --request "$req" --output "$base/minimal-cli-release.json" --mode mix --diagnostics minimal
exit "$status"
