#!/usr/bin/env bash
# Serial verification with preserved logs/exit codes; one failure never hides
# later independent checks. Select a fresh output prefix for every invocation.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
prefix=${1:-verification-restored-v1}
mkdir -p "$root/logs" "$root/validation"
status=0
run_stage() {
  name=$1; shift
  log="$root/logs/$prefix-$name.log"
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"$root/logs/$prefix-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
cd "$root"
run_stage snapshot python3 tools/freeze_isa_reference.py --check
run_stage regression bash tools/run_tests.sh "$root/logs/$prefix-tests"
mapfile -t requests < <(python3 - <<'PY'
import json
from pathlib import Path
root=Path('.').resolve()
smoke=json.loads((root/'data/prepared/pools/smoke-02/manifest.json').read_text())
for g in smoke['groups']:
    if g['status']=='ready':print(g['request'])
pool=json.loads((root/'data/prepared/pools/hard81-restored-v2/manifest.json').read_text())
seen=set()
for g in pool['groups']:
    op=g['operator']
    if g['status']=='ready' and op in {'moe_sum','add_rms_norm','fused_inv_rope_fp8_quant'} and op not in seen:
        seen.add(op);print(g['request'])
PY
)
args=();for request in "${requests[@]}";do args+=(--request "$request");done
run_stage equivalence env PYTHONPATH="$root/src" python3 tools/audit_isa_equivalence.py --config configs/local.json "${args[@]}" --output "validation/$prefix-isa-equivalence.json"
exit "$status"
