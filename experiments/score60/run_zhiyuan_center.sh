#!/usr/bin/env bash
# Final operator-budget task-owned short-lived container on idle GPU2, no shared services changed.
set -u
host_root=${1:?experiment directory required}
case "$host_root" in /root/lihaide/tle-dev/experiments/cost-model-mix/*) ;; *) exit 64 ;; esac
container_root=/work/${host_root#/root/lihaide/tle-dev/}
name=cmm-score60-lihaide-20261026-center-gpu2
image=sha256:e82ce2921eb6caa943a65720ea296b3d7a5e3b441e71f6c48f73ba61129bedf5
lock=/root/lihaide/hard81-new-20261016/validation/gpu.lock
card=card3
render=/dev/dri/renderD130
[ -f "$lock" ] || exit 66
[ -e "/sys/class/drm/$card/device/drm/$(basename "$render")" ] || exit 67
[ -c "$render" ] || exit 67
finish() { code=$?; printf '%s\n' "$code" > "$host_root/wrapper.exit"; date -Is > "$host_root/finished_at.txt"; }
trap finish EXIT
exec 9>"$lock"
printf 'waiting_for_existing_gpu_lock_at='; date -Is
flock -w "${SCORE60_LOCK_WAIT_SECONDS:-1800}" 9 || exit 75
printf 'acquired_existing_gpu_lock_at='; date -Is
python3 - "$host_root/idle_observation.json" "$card" <<'PY'
import json,pathlib,sys,time,datetime
p=pathlib.Path('/sys/class/drm')/sys.argv[2]/'device'; samples=[]
for i in range(61):
    samples.append({'time':datetime.datetime.now().astimezone().isoformat(),
        'busy_percent':int((p/'gpu_busy_percent').read_text()),
        'vram_used_bytes':int((p/'mem_info_vram_used').read_text())})
    if i<60:time.sleep(1)
pathlib.Path(sys.argv[1]).write_text(json.dumps({'gpu':sys.argv[2],
    'pci_path':str(p.resolve()),'exclusive_access_claimed':False,'samples':samples},indent=2))
if any(s['busy_percent']!=0 for s in samples):
    raise SystemExit('Chosen GPU was active; no candidate attempted')
PY
code=$?; [ "$code" -eq 0 ] || exit "$code"
# Refuse to take over even a same-named preexisting container.
if docker container inspect "$name" >/dev/null 2>&1; then exit 73; fi
mkdir -p "$host_root/home" "$host_root/tmp"
printf '%s\n' '0000:55:00.0' > "$host_root/expected_pci.txt"
if ! docker run -d --pull=never --name "$name" --label owner=lihaide-cost-model-mix \
    --network none --shm-size=1g --cpus=4 --memory=16g --memory-swap=16g \
    --device /dev/kfd --device "$render" --group-add "$(stat -c %g "$render")" \
    --mount 'type=bind,source=/root/lihaide/tle-dev,target=/work,readonly' \
    --mount "type=bind,source=$host_root,target=$container_root" \
    --mount 'type=bind,source=/opt/hyhal,target=/opt/hyhal,readonly' \
    --workdir "$container_root" --env PYTHONDONTWRITEBYTECODE=1 \
    --env HIP_VISIBLE_DEVICES=0 --env ROCR_VISIBLE_DEVICES=0 --env CUDA_VISIBLE_DEVICES=0 \
    --entrypoint /bin/bash "$image" -lc 'exec sleep infinity' > "$host_root/container.id"; then exit 70; fi
docker inspect --format '{{.Id}} {{.Image}} {{json .HostConfig.Devices}}' "$name" > "$host_root/container-identity.txt"
sha256sum "$host_root/gluon_center60.py" "$host_root/non_matrix_gluon_bridge.py" > "$host_root/source.sha256"
if docker exec "$name" bash -lc '
    source /work/env.sh
    export HOME="$1/home" TMPDIR="$1/tmp"
    export SCORE60_EXPECT_PCI=0000:55:00.0
    export SCORE60_OUTPUT="$1/results-v1" TRITON_CACHE_DIR="$1/triton-cache"
    cd "$1" || exit 1
    /work/upstream/venv/bin/python gluon_center60.py
' bash "$container_root" > "$host_root/measurement.log" 2>&1; then code=0; else code=$?; fi
printf '%s\n' "$code" > "$host_root/measurement.exit"
# Stop only the container this script just created. Keep its inspectable
# stopped state and all bind-mounted artifacts, no docker rm or shared cleanup.
docker stop "$name" > "$host_root/container-stop.log" 2>&1 || :
exit "$code"
