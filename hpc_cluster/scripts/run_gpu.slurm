#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --gres=gpu:1
#SBATCH --time=00:20:00
#SBATCH --job-name=graph-gpu-smoke
#SBATCH --output=graph-gpu-%j.out

set -euo pipefail

project_root="${SLURM_SUBMIT_DIR:?Submit from the hpc_cluster directory}"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5 cuda/12.3

: "${DATA_DIR:?Set DATA_DIR to the verified smoke-fixture root}"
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
if [[ ! -f "$DATA_DIR/reference_graph_windows.csv" ]]; then
  echo "ERROR: independent reference not found: $DATA_DIR/reference_graph_windows.csv" >&2
  exit 1
fi

printf '%s\n' '=== GPU allocation ==='
hostname
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
python3 --version

test_results="$RESULTS_DIR/gpu-correctness-${SLURM_JOB_ID}"
python3 "$project_root/tests/test_gpu_correctness.py" \
  --executable "$project_root/bin/benchmark_graph_gpu" \
  --input "$DATA_DIR" \
  --reference "$DATA_DIR/reference_graph_windows.csv" \
  --work-dir "$test_results"
