#!/usr/bin/env bash
# Conditional next generic proof improvement, never mutate an active live run.
set -u
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
stage=${1:?reviewed source stage required}
cd "$root" || exit 1
while true; do
  if grep -q '^proof_stage_exit_code=0$' logs/independent-proof-batch.log; then break; fi
  if grep -q '^proof_stage_exit_code=[1-9]' logs/independent-proof-batch.log; then
    printf '%s\n' 'Preceding live run failed; preserve source and diagnose it first'; exit 1
  fi
  sleep 300
done
state=$(python3 - <<'PY'
import json
from pathlib import Path
root=Path('predictions/hard81-independent-score-v3')
manifest=json.loads((root/'run_manifest.json').read_text())
metrics=json.loads((root/'evaluation/metrics.json').read_text())
if manifest['status']!='finished':raise RuntimeError('Prior live suite is not finished')
print('met' if metrics['quality_targets_met'] else 'not_met')
PY
) || exit 1
if [ "$state" = met ]; then
  printf '%s\n' 'Prior live quality already met; do not deploy an unnecessary prototype'
  exit 0
fi
status=0
run_stage() {
  name=$1; shift
  log="logs/independent-native-expansion-$name.log"
  if "$@" >"$log" 2>&1; then code=0; else code=$?; status=1; fi
  printf '%s\n' "$code" >"logs/independent-native-expansion-$name.exit"
  printf 'stage=%s exit_code=%s log=%s\n' "$name" "$code" "$log"
  if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; fi
}
run_stage apply python3 - "$stage" <<'PY'
import hashlib,importlib.util,json,os,pathlib,stat,sys,tempfile
root=pathlib.Path.cwd();stage=pathlib.Path(sys.argv[1]).resolve()
spec=importlib.util.spec_from_file_location('safe_batch',root/'tools/apply_independent_batch.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
plan=module.apply(stage,root/'predictions/hard81-independent-score-v3',False)
receipt=root/'logs/independent-native-expansion-source-batch.json'
if receipt.exists():raise RuntimeError('Source receipt exists; do not apply twice')
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
for change in plan['changes']:
    target=root/change['path'];source=stage/change['path']
    if sha(target)!=change['original_sha256'] or sha(source)!=change['new_sha256']:
        raise RuntimeError('Concurrent source edit; preserve both versions: '+change['path'])
    target.parent.mkdir(parents=True,exist_ok=True)
    mode=stat.S_IMODE(target.stat().st_mode if target.exists() else source.stat().st_mode)
    fd,temp=tempfile.mkstemp(prefix=target.name+'.native-proof-',dir=target.parent)
    with os.fdopen(fd,'wb') as stream:stream.write(source.read_bytes())
    os.chmod(temp,mode);os.replace(temp,target)
receipt.write_text(json.dumps({'applied':True,'changes':plan['changes'],
    'prerequisite':'v3 live + evaluation completed, unchanged prices/reference ISA, generic proven CFG expansion'},indent=2)+'\n')
print(json.dumps({'applied_files':len(plan['changes']),'receipt':str(receipt)}))
PY
[ "$code" -eq 0 ] || exit 1
run_stage regression bash tools/run_verification.sh independent-native-expansion-v1
[ "$code" -eq 0 ] || exit 1
run_stage cpu60 env PYTHONPATH=src python3 tools/benchmark_independent_cpu.py \
    --count 60 --output validation/independent-cpu60-native-expansion-v1
[ "$code" -eq 0 ] || exit 1
run_stage numeric-reuse python3 - <<'PY'
import json
from pathlib import Path
old=json.loads(Path('validation/independent-cpu60-v1/cold.json').read_text())
new=json.loads(Path('validation/independent-cpu60-native-expansion-v1/cold.json').read_text())
for cid,row in old['candidate_scores']['isa'].items():
    other=new['candidate_scores']['isa'][cid]
    assert row['status']==other['status']=='scored'
    assert row['score']==other['score'],cid
    assert row['comparability_key']==other['comparability_key'],cid
assert old['selected_candidate']==new['selected_candidate']
print('60/60 exact unaffected costs inherited; no price/weight or reference-model change')
PY
[ "$code" -eq 0 ] || exit 1
run_stage live-quality env PYTHONPATH=src python3 tools/run_independent_parallel.py \
    --config configs/independent-score-v1.json \
    --pool data/prepared/pools/hard81-restored-v2/manifest.json \
    --output predictions/hard81-independent-score-v4 --workers 2
printf 'native_expansion_stage_exit_code=%s\n' "$status"
exit "$status"
