#!/usr/bin/env bash
#SBATCH --job-name=graph-staged
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --time=02:00:00
#SBATCH --output=graph-staged-%j.out
#SBATCH --error=graph-staged-%j.err

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
if [[ ! -x "$ROOT/bin/graph_processor" && -x "$ROOT/../bin/graph_processor" ]]; then
  ROOT="$(cd "$ROOT/.." && pwd)"
fi

if [[ -z "${STAGE_DIR:-}" ]]; then
  if [[ -f "$ROOT/cluster_stage_minimal/strong_10m.flows.bin" ]]; then
    STAGE_DIR="$ROOT/cluster_stage_minimal"
  elif [[ -f "$ROOT/strong_10m.flows.bin" ]]; then
    STAGE_DIR="$ROOT"
  else
    STAGE_DIR="$ROOT/cluster_stage_minimal"
  fi
fi

WORKLOAD_TIER="${WORKLOAD_TIER:?Set WORKLOAD_TIER (rep_500k, strong_10m, weak_p1..weak_p10)}"
MODE="${BENCH_MODE:?Set BENCH_MODE (sequential, openmp, mpi, hybrid)}"
REPETITIONS="${REPETITIONS:-3}"
KEEP_OUTPUTS="${KEEP_OUTPUTS:-0}"

ALLOCATED_CORES=$((SLURM_NTASKS * SLURM_CPUS_PER_TASK))
CORE_COUNT="${CORE_COUNT:-$ALLOCATED_CORES}"

case "$MODE" in
  sequential|openmp|mpi|hybrid) ;;
  *) echo "Unsupported BENCH_MODE: $MODE" >&2; exit 2 ;;
esac

if [[ ! "$CORE_COUNT" =~ ^[1-9][0-9]*$ || ! "$REPETITIONS" =~ ^[1-9][0-9]*$ ]]; then
  echo "CORE_COUNT and REPETITIONS must be positive integers" >&2
  exit 2
fi
if (( ALLOCATED_CORES > 10 || CORE_COUNT > 10 )); then
  echo "Requested CPUs ($ALLOCATED_CORES / CORE_COUNT=$CORE_COUNT) exceeds PARAM Rudra cdacd/chuk_delhi 10-CPU limit" >&2
  exit 2
fi
if (( ALLOCATED_CORES != CORE_COUNT )); then
  echo "CORE_COUNT=$CORE_COUNT != SLURM allocation ($SLURM_NTASKS x $SLURM_CPUS_PER_TASK = $ALLOCATED_CORES)" >&2
  exit 2
fi

case "$WORKLOAD_TIER" in
  rep_500k)
    INPUT="$STAGE_DIR/rep_500k.flows.bin"
    MANIFEST="$STAGE_DIR/rep_500k.windows.csv"
    REF="$STAGE_DIR/rep_500k.reference.features.csv"
    SUBSET_FLAG=""
    ;;
  strong_10m)
    INPUT="$STAGE_DIR/strong_10m.flows.bin"
    MANIFEST="$STAGE_DIR/strong_10m.windows.csv"
    REF="$STAGE_DIR/strong_10m.reference.features.csv"
    SUBSET_FLAG=""
    ;;
  weak_p1|weak_p2|weak_p4|weak_p6|weak_p8|weak_p10)
    EXPECTED_P="${WORKLOAD_TIER#weak_p}"
    if (( ALLOCATED_CORES != EXPECTED_P )); then
      echo "Weak-scaling workload $WORKLOAD_TIER requires exactly $EXPECTED_P CPUs, got $ALLOCATED_CORES" >&2
      exit 2
    fi
    INPUT="$STAGE_DIR/strong_10m.flows.bin"
    MANIFEST="$STAGE_DIR/${WORKLOAD_TIER}.windows.csv"
    REF="$STAGE_DIR/strong_10m.reference.features.csv"
    SUBSET_FLAG="--allow-subset"
    ;;
  *)
    echo "Unsupported WORKLOAD_TIER: $WORKLOAD_TIER" >&2
    exit 2
    ;;
esac

case "$MODE" in
  sequential)
    if (( ALLOCATED_CORES != 1 )); then
      echo "Sequential mode requires CORE_COUNT=1" >&2; exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor"
    OMP_THREADS=1
    ;;
  openmp)
    if (( SLURM_NTASKS != 1 )); then
      echo "OpenMP mode requires SLURM_NTASKS=1" >&2; exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor"
    OMP_THREADS="$SLURM_CPUS_PER_TASK"
    ;;
  mpi)
    if (( SLURM_CPUS_PER_TASK != 1 )); then
      echo "Pure MPI mode requires SLURM_CPUS_PER_TASK=1" >&2; exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor_mpi"
    OMP_THREADS=1
    ;;
  hybrid)
    if (( SLURM_NTASKS < 2 || SLURM_CPUS_PER_TASK < 2 )); then
      echo "Hybrid mode requires SLURM_NTASKS>=2 and SLURM_CPUS_PER_TASK>=2" >&2; exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor_mpi"
    OMP_THREADS="$SLURM_CPUS_PER_TASK"
    ;;
esac

if [[ ! -x "$EXECUTABLE" ]]; then
  echo "Missing executable: $EXECUTABLE (run: bash scripts/compile_cluster.sh)" >&2
  exit 1
fi
for f in "$INPUT" "$MANIFEST" "$REF"; do
  if [[ ! -f "$f" ]]; then
    echo "Missing staged file: $f" >&2
    exit 1
  fi
done

PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "No python3/python interpreter found for parity validation" >&2
  exit 1
fi

export OMP_NUM_THREADS="$OMP_THREADS"
export OMP_DYNAMIC=FALSE
export OMP_PROC_BIND=close
export OMP_PLACES=cores

RESULT_DIR="$ROOT/results_cluster_staged/${WORKLOAD_TIER}/${MODE}/nodes_${SLURM_JOB_NUM_NODES}_ranks_${SLURM_NTASKS}_threads_${OMP_THREADS}/job_${SLURM_JOB_ID}"
mkdir -p "$RESULT_DIR"

{
  echo "job_id=$SLURM_JOB_ID"
  echo "hostname=$(hostname)"
  echo "nodelist=$SLURM_JOB_NODELIST"
  echo "nodes=$SLURM_JOB_NUM_NODES ntasks=$SLURM_NTASKS cpus_per_task=$SLURM_CPUS_PER_TASK"
  echo "mode=$MODE workload_tier=$WORKLOAD_TIER"
  echo "root=$ROOT stage_dir=$STAGE_DIR"
  lscpu | grep -E "Model name|Socket|Core|Thread|CPU\(s\)" || true
  g++ --version | head -n 1 || true
  mpirun --version | head -n 1 || true
  sha256sum "$EXECUTABLE" "$INPUT" "$MANIFEST"
} > "$RESULT_DIR/env_hardware.txt"

for (( repetition=1; repetition<=REPETITIONS; repetition++ )); do
  OUTPUT="$RESULT_DIR/repetition_${repetition}.features.csv"
  METRICS="$RESULT_DIR/repetition_${repetition}.metrics.csv"
  PARITY="$RESULT_DIR/repetition_${repetition}.parity.json"
  RUN_INFO="$RESULT_DIR/repetition_${repetition}.run.csv"

  STARTED="$(date +%s.%N)"
  set +e
  if [[ "$MODE" == "mpi" || "$MODE" == "hybrid" ]]; then
    srun --mpi=pmix_v4 --ntasks="$SLURM_NTASKS" --cpus-per-task="$SLURM_CPUS_PER_TASK" \
      --distribution=block:block --cpu-bind=cores \
      "$EXECUTABLE" --mode "$MODE" --threads "$OMP_THREADS" --schedule static \
      --input "$INPUT" --manifest "$MANIFEST" --output "$OUTPUT" --benchmark "$METRICS"
  elif [[ "$MODE" == "openmp" ]]; then
    srun --ntasks=1 --cpus-per-task="$SLURM_CPUS_PER_TASK" --cpu-bind=cores \
      "$EXECUTABLE" --mode openmp --threads "$OMP_THREADS" --schedule static \
      --input "$INPUT" --manifest "$MANIFEST" --output "$OUTPUT" --benchmark "$METRICS"
  else
    srun --ntasks=1 --cpus-per-task=1 --cpu-bind=cores \
      "$EXECUTABLE" --mode sequential \
      --input "$INPUT" --manifest "$MANIFEST" --output "$OUTPUT" --benchmark "$METRICS"
  fi
  RUN_STATUS=$?
  set -e
  FINISHED="$(date +%s.%N)"
  WRAPPER_WALL="$(awk -v start="$STARTED" -v finish="$FINISHED" 'BEGIN { printf "%.6f", finish-start }')"

  if (( RUN_STATUS != 0 )); then
    echo "FAILED execution run=$repetition exit=$RUN_STATUS" >&2
    exit "$RUN_STATUS"
  fi

  if [[ -n "$SUBSET_FLAG" ]]; then
    "$PYTHON_BIN" "$ROOT/python/compare_feature_outputs.py" \
      --expected "$REF" --actual "$OUTPUT" --manifest "$MANIFEST" --allow-subset --report "$PARITY"
  else
    "$PYTHON_BIN" "$ROOT/python/compare_feature_outputs.py" \
      --expected "$REF" --actual "$OUTPUT" --report "$PARITY"
  fi

  if [[ "$KEEP_OUTPUTS" != "1" ]]; then
    rm -f "$OUTPUT"
  fi

  printf 'job_id,workload_tier,mode,nodes,allocated_cores,ranks,threads_per_rank,repetition,wrapper_wall_seconds,exit_code,parity_report,metrics\n' > "$RUN_INFO"
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
    "$SLURM_JOB_ID" "$WORKLOAD_TIER" "$MODE" "$SLURM_JOB_NUM_NODES" "$ALLOCATED_CORES" \
    "$SLURM_NTASKS" "$OMP_THREADS" "$repetition" "$WRAPPER_WALL" "$RUN_STATUS" "$PARITY" "$METRICS" >> "$RUN_INFO"

  printf 'STAGED_RUN job_id=%s tier=%s mode=%s nodes=%s cores=%s ranks=%s threads=%s rep=%s wrapper_wall=%s exit=%s\n' \
    "$SLURM_JOB_ID" "$WORKLOAD_TIER" "$MODE" "$SLURM_JOB_NUM_NODES" "$ALLOCATED_CORES" \
    "$SLURM_NTASKS" "$OMP_THREADS" "$repetition" "$WRAPPER_WALL" "$RUN_STATUS"
done
