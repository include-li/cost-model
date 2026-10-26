#!/usr/bin/env bash
# Fixed <=60-configuration experiment, not a reservation of shared GPUs.
set -u
host_root=${1:?absolute experiment directory under /root/lihaide/tle-dev required}
case "$host_root" in /root/lihaide/tle-dev/experiments/cost-model-mix/*) ;; *) exit 64 ;; esac
container_root=/work/${host_root#/root/lihaide/tle-dev/}
lock=/root/lihaide/hard81-new-20261016/validation/gpu.lock
[ -f "$lock" ] || exit 66
finish() { code=$?; printf '%s\n' "$code" > "$host_root/wrapper.exit"; date -Is > "$host_root/finished_at.txt"; }
trap finish EXIT
exec 9>"$lock"
printf 'waiting_for_existing_gpu_lock_at='; date -Is
flock -w 1800 9 || exit 75
printf 'acquired_existing_gpu_lock_at='; date -Is
# The official container maps renderD128 (host card1) only. Do not select
# another card or alter any existing container or service.
python3 - "$host_root/idle_observation.json" <<'PY'
import json,pathlib,sys,time,datetime
p=pathlib.Path('/sys/class/drm/card1/device'); samples=[]
for i in range(61):
    samples.append({'time':datetime.datetime.now().astimezone().isoformat(),
        'busy_percent':int((p/'gpu_busy_percent').read_text()),
        'vram_used_bytes':int((p/'mem_info_vram_used').read_text())})
    if i<60:time.sleep(1)
pathlib.Path(sys.argv[1]).write_text(json.dumps({'gpu':'card1/renderD128',
    'exclusive_access_claimed':False,'samples':samples},indent=2))
if any(s['busy_percent']!=0 for s in samples):
    raise SystemExit('GPU0 was active during the observation; no candidate attempted')
PY
code=$?; [ "$code" -eq 0 ] || exit "$code"
docker inspect --format '{{.Id}} {{.Image}} {{json .HostConfig.Devices}}' tle-dev-lihaide-20261023 > "$host_root/container-identity.txt"
sha256sum "$host_root/gluon_affine60.py" > "$host_root/source.sha256"
# The inherited flock FD stays held on the HOST for the complete experiment.
# Do not background docker exec and accidentally release it early.
if docker exec tle-dev-lihaide-20261023 bash -lc '
  source /work/env.sh
  export SCORE60_EXPECT_PCI=0000:09:00.0
  export SCORE60_OUTPUT="$1/results-v1"
  export TRITON_CACHE_DIR="$1/triton-cache"
  cd "$1" || exit 1
  /work/upstream/venv/bin/python gluon_affine60.py
' bash "$container_root" > "$host_root/measurement.log" 2>&1; then code=0; else code=$?; fi
printf '%s\n' "$code" > "$host_root/measurement.exit"
exit "$code"
