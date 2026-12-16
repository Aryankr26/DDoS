#!/usr/bin/env bash
# =============================================================================
# SLURM script: CPU ML training (LR/RF/MLP on 30-feature Pipeline B output)
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: cpu | Max CPUs: 10 | Walltime: 12h
# =============================================================================
#SBATCH --job-name=hpc_ddos_cpu_ml
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=cpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=10
#SBATCH --time=12:00:00
#SBATCH --output=cpu-ml-%j.out
#SBATCH --error=cpu-ml-%j.err
#SBATCH --export=ALL

set -euo pipefail
module load python/3.9 2>/dev/null || true

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
SCRIPT="${ROOT}/python/train_ml.py"
FEATURES_CSV="${FEATURES_CSV:-${ROOT}/results_local_scaling/ml/all_features.csv}"
RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/ml_cpu/job_${SLURM_JOB_ID}}"
mkdir -p "${RESULTS_DIR}/models"

if [[ ! -f "${SCRIPT}" ]]; then
    echo "ERROR: Script not found at ${SCRIPT}" >&2
    exit 1
fi
if [[ ! -f "${FEATURES_CSV}" ]]; then
    echo "ERROR: Features CSV not found at ${FEATURES_CSV}" >&2
    exit 1
fi

export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export OPENBLAS_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export MKL_NUM_THREADS="${SLURM_CPUS_PER_TASK}"

srun --ntasks=1 --cpus-per-task="${SLURM_CPUS_PER_TASK}" \
    "${PYTHON_BIN}" "${SCRIPT}" \
    --features-csv "${FEATURES_CSV}" \
    --results-dir "${RESULTS_DIR}"
