#!/usr/bin/env bash
# =============================================================================
# SLURM script: Hybrid MPI+OpenMP benchmark (Pipeline B, C++ graph processor)
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: cpu | Max CPUs: 10 | Walltime: 12h
# =============================================================================
#SBATCH --job-name=hpc_ddos_hybrid_benchmark
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=2
#SBATCH --cpus-per-task=5
#SBATCH --threads-per-core=1
#SBATCH --time=12:00:00
#SBATCH --output=graph-hybrid-%j.out
#SBATCH --error=graph-hybrid-%j.err
#SBATCH --export=ALL

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
BINARY="${ROOT}/bin/graph_processor_mpi"
DATA_DIR="${DATA_DIR:-${ROOT}/data_prepared}"
RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/hybrid/job_${SLURM_JOB_ID}}"
mkdir -p "${RESULTS_DIR}"

if [[ ! -x "${BINARY}" ]]; then
    echo "ERROR: MPI binary not found at ${BINARY}; run: bash scripts/compile_cluster.sh" >&2
    exit 1
fi

export OMP_DYNAMIC=FALSE
export OMP_PROC_BIND=close
export OMP_PLACES=cores

for split in train test external_validation; do
    BINARY_INPUT="${DATA_DIR}/${split}.flows.bin"
    MANIFEST_INPUT="${DATA_DIR}/${split}.windows.csv"
    BENCHMARK_CSV="${RESULTS_DIR}/benchmark_hybrid_${split}.csv"
    if [[ ! -f "${BINARY_INPUT}" || ! -f "${MANIFEST_INPUT}" ]]; then
        echo "Skipping ${split}: input/manifest missing under ${DATA_DIR}"
        continue
    fi
    for config in "2x2" "2x3" "2x4" "2x5"; do
        ranks="${config%x*}"
        threads="${config#*x}"
        total_cpus=$((ranks * threads))
        if (( ranks > SLURM_NTASKS || threads > SLURM_CPUS_PER_TASK || total_cpus > 10 )); then
            echo "Skipping ${config}: exceeds job allocation (${SLURM_NTASKS}x${SLURM_CPUS_PER_TASK})"
            continue
        fi
        export OMP_NUM_THREADS="${threads}"
        RUN_OUTPUT="${RESULTS_DIR}/hybrid_${split}_${config}.features.csv"
        srun --mpi=pmix_v4 --ntasks="${ranks}" --cpus-per-task="${threads}" \
            --distribution=block:block --cpu-bind=cores \
            "${BINARY}" \
            --mode hybrid \
            --threads "${threads}" \
            --schedule static \
            --schedule-chunk 1 \
            --input "${BINARY_INPUT}" \
            --manifest "${MANIFEST_INPUT}" \
            --output "${RUN_OUTPUT}" \
            --benchmark "${BENCHMARK_CSV}"
    done
done
