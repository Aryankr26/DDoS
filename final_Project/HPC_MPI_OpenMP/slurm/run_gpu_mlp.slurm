#!/usr/bin/env bash
# =============================================================================
# SLURM script: Genuine NVIDIA A100 CUDA MLP Training, Ablation & Inference
# PARAM Rudra, C-DAC Delhi
# Account: cdacd | QOS: chuk_delhi | Partition: gpu | Max GPU: 1 | Max CPUs: 10
# =============================================================================
#SBATCH --job-name=hpc_ddos_gpu_mlp
#SBATCH --account=cdacd
#SBATCH --qos=chuk_delhi
#SBATCH --partition=gpu
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --gres=gpu:1
#SBATCH --time=02:00:00
#SBATCH --output=gpu-mlp-%j.out
#SBATCH --error=gpu-mlp-%j.err
#SBATCH --export=ALL

set -euo pipefail

module load cuda/12.3 2>/dev/null || true
if [[ -n "${PY_MODULE:-}" ]]; then
  module load "${PY_MODULE}"
else
  module load python/3.9 2>/dev/null || true
fi

if [[ -n "${VENV_PATH:-}" && -f "${VENV_PATH}/bin/activate" ]]; then
  # shellcheck disable=SC1090
  source "${VENV_PATH}/bin/activate"
fi

ROOT="${SLURM_SUBMIT_DIR:?Submit this job from the project directory}"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3 || command -v python)}"
SCRIPT="${ROOT}/python/train_ml_gpu.py"
VALIDATOR="${ROOT}/python/validate_gpu_results.py"

if [[ -z "${FEATURES_CSV:-}" ]]; then
  for cand in \
    "${ROOT}/gpu_stage/frozen_valid_features.csv.gz" \
    "${ROOT}/gpu_stage/frozen_valid_features.csv" \
    "${ROOT}/results_local_scaling/ml/all_features.csv"; do
    if [[ -f "$cand" ]]; then
      FEATURES_CSV="$cand"
      break
    fi
  done
fi

RESULTS_DIR="${RESULTS_DIR:-${ROOT}/results_cluster/ml_gpu/job_${SLURM_JOB_ID}}"
CUDA_DIR="${RESULTS_DIR}/cuda"
CPU_DIR="${RESULTS_DIR}/cpu_pytorch"
mkdir -p "${CUDA_DIR}/models" "${CPU_DIR}/models"

if [[ ! -f "${SCRIPT}" || ! -f "${FEATURES_CSV:-missing}" ]]; then
  echo "ERROR: Missing script (${SCRIPT}) or FEATURES_CSV (${FEATURES_CSV:-unset})" >&2
  exit 1
fi

if [[ -f "${ROOT}/gpu_stage/frozen_valid_checksums.sha256" ]]; then
  (set -o pipefail; cd "${ROOT}/gpu_stage" && sed 's/\r$//' frozen_valid_checksums.sha256 | sha256sum -c -)
fi

# Verify CUDA & required Python packages BEFORE starting training
"${PYTHON_BIN}" -c 'import sys, torch, numpy, pandas, sklearn, joblib; print("Python:", sys.version.split()[0], "Torch:", torch.__version__, "CUDA:", torch.version.cuda); sys.exit(0 if torch.cuda.is_available() else 3)' || { echo "ERROR: Python/PyTorch/CUDA unavailable on allocated GPU node." >&2; exit 3; }

{
  echo "job_id=${SLURM_JOB_ID}"
  echo "hostname=$(hostname)"
  echo "nodelist=${SLURM_JOB_NODELIST}"
  echo "cpus=${SLURM_CPUS_PER_TASK} cuda_visible_devices=${CUDA_VISIBLE_DEVICES:-unset}"
  echo "python_bin=${PYTHON_BIN}"
  echo "features_csv=${FEATURES_CSV}"
  sha256sum "${FEATURES_CSV}" || true
  nvidia-smi --query-gpu=name,driver_version,memory.total,pci.bus_id --format=csv || true
  lscpu | grep -E "Model name|Socket|Core|Thread|CPU\(s\)" || true
} > "${RESULTS_DIR}/env_gpu_hardware.txt"

echo "=== [1/3] Running PyTorch MLP on NVIDIA CUDA GPU (flow_only, graph_only, combined) ==="
srun --ntasks=1 --cpus-per-task="${SLURM_CPUS_PER_TASK}" \
  "${PYTHON_BIN}" "${SCRIPT}" \
  --features-csv "${FEATURES_CSV}" \
  --results-dir "${CUDA_DIR}" \
  --device cuda \
  --feature-groups combined graph_only flow_only

echo "=== [2/3] Running Comparable PyTorch CPU Baseline on Same Compute Node (combined 30 features) ==="
export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
export MKL_NUM_THREADS="${SLURM_CPUS_PER_TASK}"
srun --ntasks=1 --cpus-per-task="${SLURM_CPUS_PER_TASK}" \
  "${PYTHON_BIN}" "${SCRIPT}" \
  --features-csv "${FEATURES_CSV}" \
  --results-dir "${CPU_DIR}" \
  --device cpu \
  --feature-groups combined

echo "=== [3/3] Running Independent Phase-E CUDA Validation ==="
"${PYTHON_BIN}" "${VALIDATOR}" \
  --results-dir "${CUDA_DIR}" \
  --require-cuda \
  --cpu-baseline-csv "${CPU_DIR}/ml_gpu_results.csv"

echo "GPU_MLP_JOB_COMPLETE job_id=${SLURM_JOB_ID} results_dir=${RESULTS_DIR}"
