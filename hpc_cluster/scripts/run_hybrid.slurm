#!/bin/bash
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=standard
#SBATCH --nodes=1
#SBATCH --ntasks=4
#SBATCH --cpus-per-task=2
#SBATCH --time=01:00:00
#SBATCH --job-name=graph-hybrid
#SBATCH --output=graph-hybrid-%j.out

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
if [[ ! -x "$project_root/bin/benchmark_graph_hybrid" ]]; then
  echo "ERROR: executable not found: $project_root/bin/benchmark_graph_hybrid" >&2
  exit 1
fi

export OMP_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export OMP_PROC_BIND=close
export OMP_PLACES=cores

mpirun -np "$SLURM_NTASKS" \
  --map-by "slot:PE=$SLURM_CPUS_PER_TASK" \
  --bind-to core \
  -x OMP_NUM_THREADS -x OMP_PROC_BIND -x OMP_PLACES \
  "$project_root/bin/benchmark_graph_hybrid" \
  --input "$DATA_DIR" \
  --threads "$OMP_NUM_THREADS" \
  --output "$RESULTS_DIR/hybrid-graph-${SLURM_JOB_ID}.csv" \
  --benchmark "$RESULTS_DIR/benchmark-results-${SLURM_JOB_ID}.csv"
