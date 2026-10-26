#!/usr/bin/env bash
# Durable CPU-only recovery + existing-pool benchmark; preserve every exit code.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"
status=0
run_stage() {
  local name=$1; shift
  local log="logs/native-ranking-recovery-$name.log" code
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/native-ranking-recovery-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
run_stage quality env PYTHONPATH=src python3 tools/resume_independent_run.py --run predictions/hard81-native-ranking-v1 --workers 2
run_stage real60 env PYTHONPATH=src python3 tools/benchmark_native_pool.py --config configs/native-ranking-v1.json --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json --output validation/score60-center-native-ranking-v1
run_stage snapshot python3 tools/freeze_isa_reference.py --check
printf '%s\n' "$status" >logs/native-ranking-recovery-controller.exit
printf 'pipeline_exit_code=%s (execution only, not a quality-target assertion)\n' "$status"
exit "$status"
