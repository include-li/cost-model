#!/usr/bin/env bash
# Fetch only this task's complete source/artifacts/logs, not HOME or build cache.
set -uo pipefail
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
remote=${2:-/root/lihaide/tle-dev/experiments/cost-model-mix/score60-20261026-gpu2}
case "$remote" in /root/lihaide/tle-dev/experiments/cost-model-mix/score60-*) ;; *) exit 64 ;; esac
case "$remote" in *[!A-Za-z0-9/_-]*) exit 64 ;; esac
output=${1:?immutable local evidence directory required}
ssh_config=/home/li/dcu/flagos/tle-dev/ssh_config
mkdir "$output" || exit 1
output=$(cd "$output" && pwd)
log="$output/transfer.log"
# Save the whole archive first. Do not truncate a transfer or unpack an unknown
# archive blindly; validate members before extraction inside the owned folder.
if ssh -F "$ssh_config" -o BatchMode=yes zhiyuan-tle \
    "test -f '$remote/wrapper.exit' && cd '$remote' && tar --exclude=./triton-cache --exclude=./home --exclude=./tmp -czf - ." \
    > "$output/evidence.tar.gz" 2>"$log"; then code=0; else code=$?; fi
printf '%s\n' "$code" > "$output/transfer.exit"
if [ "$code" -ne 0 ]; then tail -c 4000 "$log" || :; exit "$code"; fi
python3 - "$output" <<'PY'
import hashlib,json,pathlib,sys,tarfile,collections
root=pathlib.Path(sys.argv[1]).resolve()
with tarfile.open(root/'evidence.tar.gz','r:gz') as archive:
    for member in archive.getmembers():
        target=(root/member.name).resolve()
        if not target.is_relative_to(root) or member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
            raise ValueError('Unsafe archive member: '+member.name)
    archive.extractall(root,filter='data')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
summary={'scope':'one bounded genuine Gluon supplement, not hard81 primary quality',
    'wrapper_exit_code':int((root/'wrapper.exit').read_text()),'archive_sha256':sha(root/'evidence.tar.gz')}
p=root/'results-v1'/'results.json'
if p.exists():
    raw=json.loads(p.read_text())
    if len(raw['variants'])>60:raise ValueError('Candidate budget exceeded')
    source_name=raw.get('source_basename','gluon_affine60.py')
    if pathlib.Path(source_name).name!=source_name:raise ValueError('Unsafe source name')
    if sha(root/source_name)!=raw['source_sha256']:raise ValueError('Executed source changed')
    if raw.get('bridge_sha256') and sha(root/'non_matrix_gluon_bridge.py')!=raw['bridge_sha256']:
        raise ValueError('Process-local bridge identity changed')
    for row in raw['variants']:
        for kind,expected in row.get('artifact_sha256',{}).items():
            filename='metadata.json' if kind=='metadata' else 'kernel.'+kind
            if sha(p.parent/row['id']/filename)!=expected:raise ValueError('Artifact identity changed')
    summary.update(status=raw['status'],attempted_candidates=len(raw['variants']),
        statuses=dict(collections.Counter(r.get('status') for r in raw['variants'])),
        physical_pci=raw.get('physical_pci'),compute_units=raw.get('compute_units'),
        operator=raw.get('operator'),previous_operator_attempted_configurations=raw.get('previous_operator_attempted_configurations',0))
else:summary.update(status='no_candidate_results; inspect measurement.log and wrapper.log',attempted_candidates=0)
(root/'collection.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
PY
exit "$?"
