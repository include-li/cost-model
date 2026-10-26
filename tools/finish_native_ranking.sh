#!/usr/bin/env bash
# CPU-only frozen native suite. Always pass a fresh output directory.
set -eu
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
if [ "$#" -ne 2 ]; then
  echo "usage: $0 POOL_MANIFEST NEW_OUTPUT_DIRECTORY" >&2
  exit 2
fi
cd "$root"
PYTHONPATH=src python3 tools/run_independent_parallel.py \
  --config configs/native-ranking-v1.json --pool "$1" --output "$2" --workers 2
