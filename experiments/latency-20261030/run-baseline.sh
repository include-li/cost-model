#!/bin/bash
set -u
cd /home/li/dcu/cost-model-mix
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD/experiments/latency-20261030/baseline/src
req=$(python3 -c "import json;print(json.load(open('data/prepared/pools/score60-center-zhiyuan-v1/manifest.json'))['groups'][0]['request'])")
status=0
for spec in profile6 full60; do
 args=(); [ "$spec" = profile6 ] && args=(--limit 6 --profile)
 python3 experiments/latency-20261030/measure.py --request "$req" --output "experiments/latency-20261030/baseline-$spec" "${args[@]}" > "experiments/latency-20261030/baseline-$spec.log" 2>&1
 rc=$?; printf '%s %s\n' "$spec" "$rc" >> experiments/latency-20261030/baseline-status.txt
 [ "$rc" = 0 ] || status=1
done
exit "$status"
