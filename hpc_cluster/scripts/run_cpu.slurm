#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=standard
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --time=01:00:00
#SBATCH --job-name=graph-cpu-baseline
#SBATCH --output=graph-cpu-%j.out

set -euo pipefail

project_root="${SLURM_SUBMIT_DIR:?Submit from the hpc_cluster directory}"
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

: "${DATA_DIR:?Set DATA_DIR to the verified CIC-DDoS2019 root}"
: "${RESULTS_DIR:?Set RESULTS_DIR to a verified writable results directory}"
if [[ ! -d "$DATA_DIR/01-12" || ! -d "$DATA_DIR/03-11" ]]; then
  echo "ERROR: expected capture directories under DATA_DIR=$DATA_DIR" >&2
  exit 1
fi
if [[ ! -d "$RESULTS_DIR" || ! -w "$RESULTS_DIR" ]]; then
  echo "ERROR: RESULTS_DIR must exist and be writable: $RESULTS_DIR" >&2
  exit 1
fi
if [[ ! -x "$project_root/bin/benchmark_graph_openmp" ]]; then
  echo "ERROR: executable not found: $project_root/bin/benchmark_graph_openmp" >&2
  exit 1
fi

"$project_root/bin/benchmark_graph_openmp" \
  --input "$DATA_DIR" \
  --mode sequential \
  --threads 1 \
  --output "$RESULTS_DIR/cpu-sequential-${SLURM_JOB_ID}.csv" \
  --benchmark "$RESULTS_DIR/cpu-benchmark-${SLURM_JOB_ID}.csv"

"$project_root/bin/benchmark_graph_openmp" \
  --input "$DATA_DIR" \
  --mode openmp \
  --threads "$SLURM_CPUS_PER_TASK" \
  --output "$RESULTS_DIR/cpu-openmp-${SLURM_JOB_ID}.csv" \
  --benchmark "$RESULTS_DIR/cpu-benchmark-${SLURM_JOB_ID}.csv"
