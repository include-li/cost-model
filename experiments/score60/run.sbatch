#!/usr/bin/env bash
#SBATCH --job-name=cmm-score60
#SBATCH --partition=hx1hdnormal01
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --mem=30G
#SBATCH --gres=dcu:1
#SBATCH --time=00:35:00
#SBATCH --output=/public/home/scnethpc2653/lhd/cost-model-mix/score60-20261025/slurm-%j.out
#SBATCH --error=/public/home/scnethpc2653/lhd/cost-model-mix/score60-20261025/slurm-%j.err
set -u
root=/public/home/scnethpc2653/lhd/cost-model-mix/score60-20261025
cd "$root" || exit 1
export TMPDIR="$root/tmp"
export TRITON_CACHE_DIR="$root/cache"
export SCORE60_OUTPUT="$root/output"
mkdir -p "$TMPDIR" "$TRITON_CACHE_DIR"
if /public/home/scnethpc2653/lhd/env/scripts/tle_exec.sh python3 gluon_affine60.py > run.log 2>&1; then code=0; else code=$?; fi
printf '%s\n' "$code" >run.exit
printf 'exit_code=%s\n' "$code"
if [ "$code" -ne 0 ]; then tail -c 4000 run.log; fi
exit "$code"
