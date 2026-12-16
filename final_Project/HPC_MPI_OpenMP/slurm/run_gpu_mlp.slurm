#!/usr/bin/env bash
# =============================================================================
# SLURM script: GPU MLP training/inference (Pipeline B, PyTorch CUDA)
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: gpu | Max GPU: 1 | Walltime: 12h
# =============================================================================
#SBATCH --job-name=hpc_ddos_gpu_mlp
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --time=12:00:00
#SBATCH --output=gpu-mlp-%j.out
#SBATCH --error=gpu-mlp-%j.err
#SBATCH --export=ALL

set -euo pipefail
module load cuda/12.3 2>/dev/null || true
module load python/3.9 2>/dev/null || true

command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi --query-gpu=name,memory.total --format=csv || true

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
SCRIPT="${ROOT}/python/train_ml_gpu.py"
FEATURES_CSV="${FEATURES_CSV:-${ROOT}/results_local_scaling/ml/all_features.csv}"
RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/ml_gpu/job_${SLURM_JOB_ID}}"
mkdir -p "${RESULTS_DIR}/models"

if [[ ! -f "${SCRIPT}" ]]; then
    echo "ERROR: Script not found at ${SCRIPT}" >&2
    exit 1
fi
if [[ ! -f "${FEATURES_CSV}" ]]; then
    echo "ERROR: Features CSV not found at ${FEATURES_CSV}" >&2
    exit 1
fi

srun --ntasks=1 --cpus-per-task="${SLURM_CPUS_PER_TASK}" \
    "${PYTHON_BIN}" "${SCRIPT}" \
    --features-csv "${FEATURES_CSV}" \
    --results-dir "${RESULTS_DIR}" \
    --device cuda
