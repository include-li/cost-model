#!/usr/bin/env bash
# Apply a reviewed multi-file proof batch only after all preceding checks end.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
stage=${1:?proof stage required}
cd "$root" || exit 1
while true; do
  if grep -q '^final_stage_exit_code=0$' logs/independent-final-batch.log; then break; fi
  if grep -q '^final_stage_exit_code=[1-9]' logs/independent-final-batch.log; then
    printf '%s\n' 'Previous source batch failed; preserving isolated proofs'; exit 1
  fi
  sleep 300
done
status=0
run_stage() {
  name=$1; shift
  log="logs/independent-proof-$name.log"
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/independent-proof-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
run_stage apply python3 - "$stage" <<'PY'
import hashlib,importlib.util,json,os,pathlib,stat,sys,tempfile
root=pathlib.Path.cwd(); stage=pathlib.Path(sys.argv[1]).resolve()
spec=importlib.util.spec_from_file_location('safe_batch',root/'tools/apply_independent_batch.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
plan=module.apply(stage,root/'predictions/hard81-independent-score-v2',False)
receipt=root/'logs/independent-proof-source-batch.json'
if receipt.exists():raise RuntimeError('Proof receipt already exists; do not duplicate application')
sha=lambda path: hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
for change in plan['changes']:
    target=root/change['path']; source=stage/change['path']
    if sha(target)!=change['original_sha256'] or sha(source)!=change['new_sha256']:
        raise RuntimeError('Concurrent edit; preserve both versions: '+change['path'])
    target.parent.mkdir(parents=True,exist_ok=True)
    mode=stat.S_IMODE(target.stat().st_mode if target.exists() else source.stat().st_mode)
    fd,temp=tempfile.mkstemp(prefix=target.name+'.proof-',dir=target.parent)
    with os.fdopen(fd,'wb') as stream:stream.write(source.read_bytes())
    os.chmod(temp,mode);os.replace(temp,target)
receipt.write_text(json.dumps(dict(applied=True,changes=plan['changes'],
    prerequisite='all first-batch serial stages finished with exit_code=0',
    unchanged_prices=True,unchanged_original_isa_snapshot=True),indent=2)+'\n')
print(json.dumps({'applied_files':len(plan['changes']),'receipt':str(receipt)}))
PY
[ "$code" -eq 0 ] || exit 1
run_stage regression bash tools/run_verification.sh independent-proof-v1
[ "$code" -eq 0 ] || exit 1
run_stage cpu60 env PYTHONPATH=src python3 tools/benchmark_independent_cpu.py \
    --count 60 --output validation/independent-cpu60-proof-v1
[ "$code" -eq 0 ] || exit 1
run_stage numeric-reuse python3 - <<'PY'
import json
from pathlib import Path
old=json.loads(Path('validation/independent-cpu60-v1/cold.json').read_text())
new=json.loads(Path('validation/independent-cpu60-proof-v1/cold.json').read_text())
for cid,row in old['candidate_scores']['isa'].items():
    other=new['candidate_scores']['isa'][cid]
    assert row['status']==other['status']=='scored'
    assert row['score']==other['score'],cid
    assert row['comparability_key']==other['comparability_key'],cid
assert old['selected_candidate']==new['selected_candidate']
print('60/60 exact costs and comparison contracts inherited; proof extraction does not change prices')
PY
[ "$code" -eq 0 ] || exit 1
printf '%s\n' 'proof_batch_ready_for_live_quality=1'
# This is a complete LIVE cost execution, not a replay or imported score cache.
run_stage live-quality env PYTHONPATH=src python3 tools/run_independent_parallel.py \
    --config configs/independent-score-v1.json \
    --pool data/prepared/pools/hard81-restored-v2/manifest.json \
    --output predictions/hard81-independent-score-v3 --workers 2
printf 'proof_stage_exit_code=%s\n' "$status"
exit "$status"
