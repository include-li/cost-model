#!/usr/bin/env bash
set -u
model_root=$1
cd "$model_root" || exit 1
mkdir -p checks
if python -B tools/reconstruction/check_snapshot.py "$model_root" > checks/snapshot.log 2>&1; then
  printf '0\n' > checks/snapshot.exit
else
  printf '1\n' > checks/snapshot.exit
  printf '1\n' > checks/complete.exit
  exit 1
fi
status=0
for suite in reconstruction unit integration native reference_ttgir; do
  if python -B -m unittest discover -s "tests/$suite" -p 'test*.py' >"checks/$suite.log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"checks/$suite.exit"
  printf 'suite=%s exit=%s\n' "$suite" "$code"
done
compiler_tests=../third_party/hcu/python/test/layout_search
for name in pipeline_efficiency model_boundary selection_contract model_execution compiler_graph model_submodule; do
  if python -B -m unittest discover -s "$compiler_tests" -p "test_$name.py" >"checks/compiler-$name.log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"checks/compiler-$name.exit"
  printf 'compiler=%s exit=%s\n' "$name" "$code"
done
printf '%s\n' "$status" > checks/complete.exit
exit "$status"
