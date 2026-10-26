#!/usr/bin/env bash
# One serial verification after a substantial reviewed source batch.
# Preserve every stage's actual exit status; no SIGPIPE log truncation.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
stage=${1:?isolated source batch required}
cd "$root" || exit 1
status=0
run_stage() {
  name=$1; shift
  log="logs/independent-final-$name.log"
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/independent-final-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
# No new tests while the previous immutable pricing execution is active.
while true; do
  state=$(python3 - <<'PY'
import json
from pathlib import Path
r=Path('predictions/hard81-independent-score-v2')
m=json.loads((r/'run_manifest.json').read_text())
if m['status']=='finished' and (r/'evaluation'/'metrics.json').is_file():print('ready')
elif m['status']=='running' or m['status']=='finished':print('waiting')
else:print('invalid')
PY
)
  case "$state" in
    ready) break ;;
    waiting) sleep 300 ;;
    *) printf '%s\n' 'Previous frozen run did not finish cleanly; no source applied'; exit 1 ;;
  esac
done
run_stage apply python3 tools/apply_independent_batch.py --stage "$stage" --run predictions/hard81-independent-score-v2 --apply
if [ "$code" -ne 0 ]; then exit 1; fi
run_stage regression bash tools/run_verification.sh independent-final-v1
run_stage decision-replay env PYTHONPATH=src python3 tools/replay_independent_selection.py \
  --source predictions/hard81-independent-score-v2 --output predictions/hard81-independent-final-decision-v1
if [ "$code" -eq 0 ]; then
  run_stage evaluate env PYTHONPATH=src python3 -m cost_model_mix evaluate \
    --config configs/independent-score-v1.json --selection-strategy independent-score \
    --pool data/prepared/pools/hard81-restored-v2/manifest.json \
    --predictions predictions/hard81-independent-final-decision-v1/predictions \
    --output validation/hard81-independent-final-v1
else
  printf '%s\n' 'skipped_missing_validated_decision_replay' > logs/independent-final-evaluate.exit
fi
run_stage cpu60 env PYTHONPATH=src python3 tools/benchmark_independent_cpu.py \
  --count 60 --output validation/independent-cpu60-final-v1
if [ "$code" -eq 0 ]; then
  run_stage numeric-reuse python3 - <<'PY'
import json
from pathlib import Path
old=json.loads(Path('validation/independent-cpu60-v1/cold.json').read_text())
new=json.loads(Path('validation/independent-cpu60-final-v1/cold.json').read_text())
for cid,row in old['candidate_scores']['isa'].items():
    other=new['candidate_scores']['isa'][cid]
    assert row['status']==other['status']=='scored'
    assert row['score']==other['score'],cid
    assert row['comparability_key']==other['comparability_key'],cid
assert old['selected_candidate']==new['selected_candidate']
print('60/60 exact scores and comparison contracts inherited; no model-price or weight change')
PY
fi
printf 'final_stage_exit_code=%s\n' "$status"
exit "$status"
