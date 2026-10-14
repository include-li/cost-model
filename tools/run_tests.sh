#!/usr/bin/env bash
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
log_dir=${1:-"$root/logs/tests"}
mkdir -p "$log_dir"
status=0
for suite in unit integration reference_isa_snapshot reference_isa reference_ttgir; do
  log="$log_dir/$suite.log"
  if PYTHONPATH="$root/src" python3 -m unittest discover -s "$root/tests/$suite" -p 'test*.py' >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf 'suite=%s exit_code=%s log=%s\n' "$suite" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log"; fi
  printf '%s\n' "$code" >"$log_dir/$suite.exit"
done
exit "$status"
