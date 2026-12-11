#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1
#SBATCH --time=00:05:00
#SBATCH --job-name=hpc-gpu-probe
#SBATCH --output=hpc-gpu-probe-%j.out

set -euo pipefail

module load compiler/gcc/12.3 compiler/openmpi/4.1.5 cuda/12.3

printf '%s\n' '=== NODE & GPU ==='
hostname
command -v nvcc
nvcc --version
nvidia-smi -L
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${SLURM_SUBMIT_DIR:-}" ]]; then
  echo 'SLURM_SUBMIT_DIR is not set; refusing to build outside the submit directory' >&2
  exit 1
fi
probe_bin="$SLURM_SUBMIT_DIR/.cuda_environment_probe_${SLURM_JOB_ID:-manual}"
trap 'rm -f -- "$probe_bin"' EXIT
cuda_extra_include="${CUDA_EXTRA_INCLUDE:-$SLURM_SUBMIT_DIR/sys_inc}"
if [[ ! -d "$cuda_extra_include" ]]; then
  echo "ERROR: expected site workaround include directory at $cuda_extra_include" >&2
  echo 'Set CUDA_EXTRA_INCLUDE to the verified include directory, or stage sys_inc as instructed in ENVIRONMENT_VERIFICATION.md.' >&2
  exit 1
fi

nvcc -O2 -std=c++17 \
  -Xcompiler "-idirafter $cuda_extra_include" \
  "$project_root/src/cuda_environment_probe.cu" \
  -o "$probe_bin"
"$probe_bin"
