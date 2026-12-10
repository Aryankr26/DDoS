#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=standard
#SBATCH --nodes=1
#SBATCH --ntasks=8
#SBATCH --time=01:00:00
#SBATCH --job-name=graph-mpi
#SBATCH --output=graph-mpi-%j.out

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
if [[ ! -x "$project_root/bin/benchmark_graph_mpi" ]]; then
  echo "ERROR: executable not found: $project_root/bin/benchmark_graph_mpi" >&2
  exit 1
fi

mpirun -np "$SLURM_NTASKS" \
  "$project_root/bin/benchmark_graph_mpi" \
  --input "$DATA_DIR" \
  --output "$RESULTS_DIR/mpi-graph-${SLURM_JOB_ID}.csv" \
  --benchmark "$RESULTS_DIR/benchmark-results-${SLURM_JOB_ID}.csv"
