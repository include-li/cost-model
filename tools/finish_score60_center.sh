#!/usr/bin/env bash
# One raw GPU experiment only; serial CPU comparison after all active source
# mutations finish. This never starts/retries a GPU kernel or adds configurations.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root" || exit 1
remote=/root/lihaide/tle-dev/experiments/cost-model-mix/score60-20261026-center-gpu2
ssh_config=/home/li/dcu/flagos/tle-dev/ssh_config
status=0
run_stage() {
  name=$1; shift
  log="logs/score60-center-$name.log"
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/score60-center-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
while true; do
  log=logs/score60-center-gpu-state.log
  if ssh -F "$ssh_config" -o BatchMode=yes zhiyuan-tle \
      "if test -f '$remote/wrapper.exit'; then cat '$remote/wrapper.exit'; else echo pending; fi" >"$log" 2>&1; then code=0; else code=$?; fi
  if [ "$code" -ne 0 ]; then printf 'ssh_query_failed=%s log=%s\n' "$code" "$log"; exit "$code"; fi
  state=$(cat "$log")
  if [ "$state" != pending ]; then break; fi
  printf 'gpu_state=pending at='; date -Is
  sleep 300
done
run_stage collect bash tools/fetch_score60_zhiyuan.sh predictions/score60-center-zhiyuan-raw-v1 "$remote"
[ "$code" -eq 0 ] || exit 1
# Failed preflight/measurement is preserved as failure, not turned into timing
# evidence. The operator budget is not automatically spent a second time.
run_stage raw-validation python3 - <<'PY'
import json
from pathlib import Path
root=Path('predictions/score60-center-zhiyuan-raw-v1')
collected=json.loads((root/'collection.json').read_text())
if collected['wrapper_exit_code']!=0:raise RuntimeError('GPU task did not succeed; inspect preserved raw evidence')
raw=json.loads((root/'results-v1/results.json').read_text())
assert raw['status']=='finished'
assert raw['visible_device_count']==1 and raw['physical_pci']=='0000:55:00.0'
assert len(raw['variants'])<=60
assert raw['operator_budget_index']==2 and raw['previous_operator_attempted_configurations']==60
assert raw['maximum_operators']==2
print('Genuine source-bound measurement finished, configurations attempted:',len(raw['variants']))
PY
[ "$code" -eq 0 ] || exit 1
# Preparation is source/identity work only; no model fitting or GPU work.
run_stage prepare env PYTHONPATH=src python3 tools/prepare_score60_pool.py \
  --raw predictions/score60-center-zhiyuan-raw-v1/results-v1/results.json \
  --output data/prepared/pools/score60-center-zhiyuan-v1
[ "$code" -eq 0 ] || exit 1
while true; do
  if grep -q '^native_expansion_stage_exit_code=0$' logs/independent-native-expansion-batch.log || \
      grep -q '^Prior live quality already met; do not deploy an unnecessary prototype$' logs/independent-native-expansion-batch.log; then break; fi
  for stage in apply regression cpu60 numeric-reuse live-quality; do
    file="logs/independent-native-expansion-$stage.exit"
    if [ -f "$file" ] && [ "$(cat "$file")" != 0 ]; then
      printf 'source_pipeline_failed=%s; do not run across code drift\n' "$stage"; exit 1
    fi
  done
  if [ -f logs/independent-proof-live-quality.exit ] && [ "$(cat logs/independent-proof-live-quality.exit)" != 0 ]; then
    printf '%s\n' 'Previous source pipeline failed; leave prepared evidence unchanged'; exit 1
  fi
  printf 'waiting_for_source_pipeline_to_finish_at='; date -Is
  sleep 300
done
run_stage configuration python3 - <<'PY'
import json
from pathlib import Path
config=json.loads(Path('configs/independent-score-v1.json').read_text())
base=Path('predictions/score60-center-zhiyuan-model-v1').resolve()
config['evaluation']['pairwise_baselines']={
  'legacy-mix':str(base/'baselines/legacy-mix'),
  'legacy-isa-only':str(base/'baselines/legacy-isa-only')}
config['evaluation']['pairwise_baseline_roles']={'legacy-mix':'mix','legacy-isa-only':'isa-only'}
path=Path('predictions/score60-center-zhiyuan-raw-v1/comparison-config.json')
path.write_text(json.dumps(config,indent=2)+'\n')
print(path)
PY
[ "$code" -eq 0 ] || exit 1
run_stage model-comparison env PYTHONPATH=src python3 tools/run_large_pool_comparison.py \
  --config predictions/score60-center-zhiyuan-raw-v1/comparison-config.json \
  --pool data/prepared/pools/score60-center-zhiyuan-v1/manifest.json \
  --output predictions/score60-center-zhiyuan-model-v1
printf 'supplement_stage_exit_code=%s\n' "$status"
exit "$status"
