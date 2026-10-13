#!/usr/bin/env bash
# Full serial prediction followed by independent assessment. Never overwrite a
# frozen run; failure is retained and later independent stage state collected.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
run=${1:-hard81-restored-suite-v1}
pool=${2:-data/prepared/pools/hard81-restored-v2/manifest.json}
config=${3:-configs/local.json}
cd "$root"
mkdir -p logs
status=0
log="logs/$run-predict.log"
if PYTHONPATH=src python3 -m cost_model_mix run-suite --config "$config" --pool "$pool" --output "predictions/$run" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
printf '%s\n' "$code" >"logs/$run-predict.exit"
printf 'stage=predict exit_code=%s log=%s\n' "$code" "$root/$log"
if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
# An immutable completed run is assessable even if individual worker stages
# failed: missing predictions remain failures/uncovered cases in the scorecard.
if python3 - "predictions/$run/run_manifest.json" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])
raise SystemExit(0 if p.exists() and json.loads(p.read_text()).get('status')=='finished' else 1)
PY
then
  log="logs/$run-evaluate.log"
  if PYTHONPATH=src python3 -m cost_model_mix evaluate --config "$config" --pool "$pool" --predictions "predictions/$run/predictions" --output "validation/$run" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/$run-evaluate.exit"
  printf 'stage=evaluate exit_code=%s log=%s\n' "$code" "$root/$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
else
  printf 'stage=evaluate status=skipped_missing_or_incomplete_prediction_manifest\n'
  printf 'skipped_missing_or_incomplete_prediction_manifest\n' >"logs/$run-evaluate.exit"
  status=1
fi
exit "$status"
