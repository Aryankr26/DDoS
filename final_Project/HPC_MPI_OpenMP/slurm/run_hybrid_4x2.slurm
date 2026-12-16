#!/usr/bin/env bash
# =============================================================================
# SLURM script: Hybrid MPI+OpenMP 4x2 benchmark (4 ranks x 2 threads = 8 CPUs)
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: cpu | Max CPUs: 10 | Walltime: 12h
# =============================================================================
#SBATCH --job-name=hpc_ddos_hybrid_4x2
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=4
#SBATCH --cpus-per-task=2
#SBATCH --threads-per-core=1
#SBATCH --time=12:00:00
#SBATCH --output=graph-hybrid-4x2-%j.out
#SBATCH --error=graph-hybrid-4x2-%j.err
#SBATCH --export=ALL

set -euo pipefail
module load compiler/gcc/12.3 compiler/openmpi/4.1.5

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
BINARY="${ROOT}/bin/graph_processor_mpi"
DATA_DIR="${DATA_DIR:-${ROOT}/data_prepared}"
RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/hybrid_4x2/job_${SLURM_JOB_ID}}"
mkdir -p "${RESULTS_DIR}"

if [[ ! -x "${BINARY}" ]]; then
    echo "ERROR: MPI binary not found at ${BINARY}; run: bash scripts/compile_cluster.sh" >&2
    exit 1
fi

export OMP_NUM_THREADS=2
export OMP_DYNAMIC=FALSE
export OMP_PROC_BIND=close
export OMP_PLACES=cores

for split in train test external_validation; do
    BINARY_INPUT="${DATA_DIR}/${split}.flows.bin"
    MANIFEST_INPUT="${DATA_DIR}/${split}.windows.csv"
    BENCHMARK_CSV="${RESULTS_DIR}/benchmark_hybrid_4x2_${split}.csv"
    if [[ ! -f "${BINARY_INPUT}" || ! -f "${MANIFEST_INPUT}" ]]; then
        echo "Skipping ${split}: input/manifest missing under ${DATA_DIR}"
        continue
    fi
    for rep in 1 2 3; do
        RUN_OUTPUT="${RESULTS_DIR}/hybrid_${split}_4x2_r${rep}.features.csv"
        srun --mpi=pmix_v4 --ntasks=4 --cpus-per-task=2 \
            --distribution=block:block --cpu-bind=cores \
            "${BINARY}" \
            --mode hybrid \
            --threads 2 \
            --schedule static \
            --schedule-chunk 1 \
            --input "${BINARY_INPUT}" \
            --manifest "${MANIFEST_INPUT}" \
            --output "${RUN_OUTPUT}" \
            --benchmark "${BENCHMARK_CSV}"
    done
done
