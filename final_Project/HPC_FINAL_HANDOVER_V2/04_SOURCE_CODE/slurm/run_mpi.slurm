#!/usr/bin/env bash
#SBATCH --job-name=graph-mpi
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=8
#SBATCH --cpus-per-task=1
#SBATCH --time=02:00:00
#SBATCH --output=graph-mpi-%j.out
#SBATCH --error=graph-mpi-%j.err

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
SPLIT="${1:-train}"
case "$SPLIT" in
  train|test|external_validation) ;;
  *) echo "Unsupported split: $SPLIT" >&2; exit 2 ;;
esac

mkdir -p "$ROOT/results_cluster"
srun --cpu-bind=cores "$ROOT/bin/graph_processor_mpi" \
  --mode mpi \
  --input "$ROOT/data_prepared/${SPLIT}.flows.bin" \
  --manifest "$ROOT/data_prepared/${SPLIT}.windows.csv" \
  --output "$ROOT/results_cluster/${SPLIT}.mpi.features.csv" \
  --benchmark "$ROOT/results_cluster/${SPLIT}.mpi.benchmark.csv"
