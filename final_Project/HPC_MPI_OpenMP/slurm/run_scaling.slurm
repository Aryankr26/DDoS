#!/usr/bin/env bash
#SBATCH --job-name=graph-scale
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --time=06:00:00
#SBATCH --output=graph-scale-%j.out
#SBATCH --error=graph-scale-%j.err

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
MODE="${BENCH_MODE:?Set BENCH_MODE to sequential, openmp, mpi, or hybrid}"
SPLIT="${SPLIT:?Set SPLIT to train, test, or external_validation}"
CORE_COUNT="${CORE_COUNT:?Set CORE_COUNT to the allocated core count}"
REPETITIONS="${REPETITIONS:-3}"
DATA_TAG="${DATA_TAG:-full}"
PHYSICAL_CORE_BINDING_CONFIRMED="${PHYSICAL_CORE_BINDING_CONFIRMED:-NO}"

case "$SPLIT" in
  train|test|external_validation) ;;
  *) echo "Unsupported split: $SPLIT" >&2; exit 2 ;;
esac
case "$MODE" in
  sequential|openmp|mpi|hybrid) ;;
  *) echo "Unsupported mode: $MODE" >&2; exit 2 ;;
esac
case "$DATA_TAG" in
  full) INPUT_DIR="$ROOT/data_prepared" ;;
  synthetic) INPUT_DIR="$ROOT/data_prepared_synthetic" ;;
  real_smoke) INPUT_DIR="$ROOT/data_prepared_smoke" ;;
  representative) INPUT_DIR="$ROOT/data_prepared_representative" ;;
  *) echo "Unsupported DATA_TAG: $DATA_TAG" >&2; exit 2 ;;
esac
if [[ "$DATA_TAG" == "full" && "$PHYSICAL_CORE_BINDING_CONFIRMED" != "YES" ]]; then
  echo "Full-data scaling requires verified physical-core allocation/binding; set PHYSICAL_CORE_BINDING_CONFIRMED=YES only after site verification." >&2
  exit 2
fi
if [[ ! "$CORE_COUNT" =~ ^[1-9][0-9]*$ || ! "$REPETITIONS" =~ ^[1-9][0-9]*$ ]]; then
  echo "CORE_COUNT and REPETITIONS must be positive integers" >&2
  exit 2
fi

ALLOCATED_CORES=$((SLURM_NTASKS * SLURM_CPUS_PER_TASK))
if (( ALLOCATED_CORES != CORE_COUNT )); then
  echo "Requested CORE_COUNT=$CORE_COUNT but allocation is $SLURM_NTASKS x $SLURM_CPUS_PER_TASK=$ALLOCATED_CORES" >&2
  exit 2
fi
case "$MODE" in
  sequential)
    if (( ALLOCATED_CORES != 1 )); then
      echo "Sequential mode requires exactly one allocated CPU" >&2
      exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor"
    OMP_THREADS=1
    ;;
  openmp)
    if (( SLURM_NTASKS != 1 )); then
      echo "OpenMP mode requires one task" >&2
      exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor"
    OMP_THREADS="$SLURM_CPUS_PER_TASK"
    ;;
  mpi)
    if (( SLURM_CPUS_PER_TASK != 1 )); then
      echo "Pure MPI mode requires one CPU per rank" >&2
      exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor_mpi"
    OMP_THREADS=1
    ;;
  hybrid)
    if (( SLURM_NTASKS < 2 || SLURM_CPUS_PER_TASK < 2 )); then
      echo "Hybrid mode requires at least two MPI ranks and two threads per rank" >&2
      exit 2
    fi
    EXECUTABLE="$ROOT/bin/graph_processor_mpi"
    OMP_THREADS="$SLURM_CPUS_PER_TASK"
    ;;
esac

export OMP_NUM_THREADS="$OMP_THREADS"
export OMP_DYNAMIC=FALSE
export OMP_PROC_BIND=close
export OMP_PLACES=cores
INPUT="$INPUT_DIR/${SPLIT}.flows.bin"
MANIFEST="$INPUT_DIR/${SPLIT}.windows.csv"
RESULT_DIR="$ROOT/results_cluster/${DATA_TAG}/${SPLIT}/${MODE}/cores_${CORE_COUNT}/job_${SLURM_JOB_ID}"
mkdir -p "$RESULT_DIR"

for (( repetition=1; repetition<=REPETITIONS; repetition++ )); do
  OUTPUT="$RESULT_DIR/repetition_${repetition}.features.csv"
  METRICS="$RESULT_DIR/repetition_${repetition}.metrics.csv"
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
      "$EXECUTABLE" --mode "$MODE" --threads "$OMP_THREADS" --schedule static \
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
  printf 'job_id,dataset_tag,split,mode,physical_core_binding_confirmed,allocated_nodes,allocated_cores,ranks,cpus_per_rank,threads_per_rank,repetition,wrapper_wall_seconds,exit_code,output,metrics\n' > "$RUN_INFO"
  printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
    "$SLURM_JOB_ID" "$DATA_TAG" "$SPLIT" "$MODE" "$PHYSICAL_CORE_BINDING_CONFIRMED" \
    "$SLURM_JOB_NUM_NODES" "$ALLOCATED_CORES" "$SLURM_NTASKS" "$SLURM_CPUS_PER_TASK" "$OMP_THREADS" "$repetition" \
    "$WRAPPER_WALL" "$RUN_STATUS" "$OUTPUT" "$METRICS" >> "$RUN_INFO"
  printf 'BENCH_RUN job_id=%s dataset_tag=%s split=%s mode=%s cores=%s ranks=%s threads_per_rank=%s repetition=%s wrapper_wall_seconds=%s exit_code=%s output=%s metrics=%s\n' \
    "$SLURM_JOB_ID" "$DATA_TAG" "$SPLIT" "$MODE" "$ALLOCATED_CORES" "$SLURM_NTASKS" \
    "$OMP_THREADS" "$repetition" "$WRAPPER_WALL" "$RUN_STATUS" "$OUTPUT" "$METRICS"
  if (( RUN_STATUS != 0 )); then
    exit "$RUN_STATUS"
  fi
done
