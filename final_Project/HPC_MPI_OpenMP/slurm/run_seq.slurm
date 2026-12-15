#!/usr/bin/env bash
#SBATCH --job-name=graph-seq
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=02:00:00
#SBATCH --output=graph-seq-%j.out
#SBATCH --error=graph-seq-%j.err

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
SPLIT="${1:-train}"
case "$SPLIT" in
  train|test|external_validation) ;;
  *) echo "Unsupported split: $SPLIT" >&2; exit 2 ;;
esac

mkdir -p "$ROOT/results_cluster"
"$ROOT/bin/graph_processor" \
  --mode sequential \
  --input "$ROOT/data_prepared/${SPLIT}.flows.bin" \
  --manifest "$ROOT/data_prepared/${SPLIT}.windows.csv" \
  --output "$ROOT/results_cluster/${SPLIT}.seq.features.csv" \
  --benchmark "$ROOT/results_cluster/${SPLIT}.seq.benchmark.csv"
