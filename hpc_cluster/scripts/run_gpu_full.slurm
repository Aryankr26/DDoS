#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --gres=gpu:1
#SBATCH --time=12:00:00
#SBATCH --job-name=graph-gpu-full
#SBATCH --output=graph-gpu-full-%j.out

set -euo pipefail

project_root="${SLURM_SUBMIT_DIR:?Submit from the hpc_cluster directory}"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5 cuda/12.3

: "${DATA_DIR:?Set DATA_DIR to the staged full-dataset root}"
: "${RESULTS_DIR:?Set RESULTS_DIR to a verified writable results directory}"
if [[ ! -d "$DATA_DIR/01-12" || ! -d "$DATA_DIR/03-11" ]]; then
  echo "ERROR: expected capture directories under DATA_DIR=$DATA_DIR" >&2
  exit 1
fi
if [[ ! -d "$RESULTS_DIR" || ! -w "$RESULTS_DIR" ]]; then
  echo "ERROR: RESULTS_DIR must exist and be writable: $RESULTS_DIR" >&2
  exit 1
fi
if [[ ! -x "$project_root/bin/benchmark_graph_gpu" ]]; then
  echo "ERROR: executable not found: $project_root/bin/benchmark_graph_gpu" >&2
  exit 1
fi

printf '%s\n' '=== GPU allocation ==='
hostname
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

"$project_root/bin/benchmark_graph_gpu" \
  --input "$DATA_DIR" \
  --chunk-size 65536 \
  --output "$RESULTS_DIR/gpu-full-${SLURM_JOB_ID}.csv" \
  --benchmark "$RESULTS_DIR/gpu-full-benchmark-${SLURM_JOB_ID}.csv"
