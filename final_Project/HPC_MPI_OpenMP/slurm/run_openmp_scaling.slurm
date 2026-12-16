#!/usr/bin/env bash
# =============================================================================
# SLURM script: OpenMP strong scaling benchmark (Pipeline B, C++ graph processor)
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: cpu | Max CPUs: 10 | Walltime: 12h
# =============================================================================
#SBATCH --job-name=hpc_ddos_openmp_scaling
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --threads-per-core=1
#SBATCH --time=12:00:00
#SBATCH --output=graph-openmp-scaling-%j.out
#SBATCH --error=graph-openmp-scaling-%j.err
#SBATCH --export=ALL

set -euo pipefail
module load compiler/gcc/12.3

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
BINARY="${ROOT}/bin/graph_processor"
DATA_DIR="${DATA_DIR:-${ROOT}/data_prepared}"
RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/openmp_scaling/job_${SLURM_JOB_ID}}"
mkdir -p "${RESULTS_DIR}"

if [[ ! -x "${BINARY}" ]]; then
    echo "ERROR: Binary not found at ${BINARY}; run: bash scripts/compile_cluster.sh" >&2
    exit 1
fi

export OMP_DYNAMIC=FALSE
export OMP_PROC_BIND=close
export OMP_PLACES=cores

THREAD_COUNTS="1 2 4 6 8 10"
for split in train test external_validation; do
    BINARY_INPUT="${DATA_DIR}/${split}.flows.bin"
    MANIFEST_INPUT="${DATA_DIR}/${split}.windows.csv"
    BENCHMARK_CSV="${RESULTS_DIR}/benchmark_openmp_${split}.csv"
    if [[ ! -f "${BINARY_INPUT}" || ! -f "${MANIFEST_INPUT}" ]]; then
        echo "Skipping ${split}: input/manifest missing under ${DATA_DIR}"
        continue
    fi
    for t in ${THREAD_COUNTS}; do
        if (( t > SLURM_CPUS_PER_TASK )); then
            continue
        fi
        export OMP_NUM_THREADS="${t}"
        MODE="openmp"
        if (( t == 1 )); then
            MODE="sequential"
        fi
        RUN_OUTPUT="${RESULTS_DIR}/${MODE}_${split}_t${t}.features.csv"
        srun --ntasks=1 --cpus-per-task="${t}" --cpu-bind=cores \
            "${BINARY}" \
            --mode "${MODE}" \
            --threads "${t}" \
            --schedule static \
            --schedule-chunk 1 \
            --input "${BINARY_INPUT}" \
            --manifest "${MANIFEST_INPUT}" \
            --output "${RUN_OUTPUT}" \
            --benchmark "${BENCHMARK_CSV}"
    done
done
