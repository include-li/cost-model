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
run_stage regression bash tools/run_tests.sh "$root/logs/$prefix-tests"
run_stage native-only env PYTHONPATH="$root/src" python3 tools/audit_native_only.py --output "validation/$prefix-native-only.json"
exit "$status"
