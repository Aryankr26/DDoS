# PARAM Rudra NVIDIA A100 GPU MLP Execution Runbook

**Target Cluster:** PARAM Rudra, C-DAC Delhi (`login02`)  
**Cluster Project Root:** `/home/amitkumar/hpc_cluster/cluster_stage_minimal`  
**Scheduler Constraints:** `--account=cdacd`, `--qos=chuk_delhi`, `--partition=gpu`, max `1` GPU/job, max `10` CPUs/job, max `12h` walltime  
**Bundle:** `D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_gpu_bundle.tar.gz` (`10,511,872` bytes / `10.02 MiB`, SHA-256 `5494902e9352a4dadeeb9194850079de699e6c9c4ec4522a183de4d64cdc141a`)

> **SECURITY & POLICY RULE:** Execute all transfers and `sbatch` submissions manually in your authenticated terminal. Never run heavy ML training on login nodes; probe PyTorch/CUDA and run workloads inside SLURM allocations.

---

## 1. Transfer Compact GPU Bundle (`10.02 MiB`)

From Windows PowerShell:

```powershell
scp -P 4422 D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_gpu_bundle.tar.gz amitkumar@paramrudra.cdacdelhi.in:/home/amitkumar/hpc_cluster/cluster_stage_minimal/
```

On PARAM Rudra (`login02`):

```bash
cd /home/amitkumar/hpc_cluster/cluster_stage_minimal
sha256sum param_rudra_gpu_bundle.tar.gz
# Expect: 5494902e9352a4dadeeb9194850079de699e6c9c4ec4522a183de4d64cdc141a

tar -xzf param_rudra_gpu_bundle.tar.gz
rm -f param_rudra_gpu_bundle.tar.gz
(set -o pipefail; cd gpu_stage && sed 's/\r$//' frozen_valid_checksums.sha256 | sha256sum -c -)
```

---

## 2. Verify Python / PyTorch / CUDA Environment (Read-Only + Short 1-GPU Probe)

First inspect available modules cleanly:

```bash
cd /home/amitkumar/hpc_cluster/cluster_stage_minimal
bash scripts/check_gpu_env.sh
```

Then run the short 1-GPU allocation probe to confirm `torch.cuda.is_available() == True` and detect whether `PY_MODULE` / `VENV_PATH` / `PYTHON_BIN` needs to be set:

```bash
srun --account=cdacd --qos=chuk_delhi --partition=gpu --nodes=1 --ntasks=1 --cpus-per-task=2 --gres=gpu:1 --time=00:05:00 bash -c '
  module load cuda/12.3 2>/dev/null || true
  module load python/3.9 2>/dev/null || true
  nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
  python3 -c "import torch, numpy, pandas, sklearn, joblib; print(\"Torch:\", torch.__version__, \"CUDA built:\", torch.version.cuda, \"Available:\", torch.cuda.is_available(), \"Device:\", torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)"
'
```

- If `torch` lives inside a Conda/virtualenv or another module (e.g., `anaconda` / `pytorch`), activate or pass `PYTHON_BIN=/path/to/python`, `PY_MODULE=...`, or `VENV_PATH=/path/to/venv` when submitting Step 3.

---

## 3. Validate SLURM Allocation (`sbatch --test-only`) & Submit A100 Job

1. Mandatory dry-run resource verification:

```bash
cd /home/amitkumar/hpc_cluster/cluster_stage_minimal
sbatch --test-only slurm/run_gpu_mlp.slurm
```

2. Submit real job (`sbatch --parsable` prints numeric `JOB_ID`):

```bash
JOB_ID=$(sbatch --parsable slurm/run_gpu_mlp.slurm)
echo "Submitted GPU MLP Job ID: $JOB_ID"
# If custom python environment was needed in Step 2:
# JOB_ID=$(sbatch --parsable --export=ALL,PYTHON_BIN=/path/to/python,PY_MODULE=cuda/12.3 slurm/run_gpu_mlp.slurm)
```

3. Monitor completion and record Slurm accounting:

```bash
squeue -j "$JOB_ID"
sacct -j "$JOB_ID" -X -P -o JobID,JobName,Account,QOS,Partition,NNodes,AllocCPUS,AllocTRES,Elapsed,MaxRSS,State,ExitCode
```

The job automatically executes:
- `[1/3]` `train_ml_gpu.py --device cuda --feature-groups combined graph_only flow_only` -> `results_cluster/ml_gpu/job_${JOB_ID}/cuda/`
- `[2/3]` `train_ml_gpu.py --device cpu --feature-groups combined` -> `results_cluster/ml_gpu/job_${JOB_ID}/cpu_pytorch/` (same-node `4`-CPU baseline)
- `[3/3]` `validate_gpu_results.py --require-cuda` -> verifies `cuda_available=True`, A100 device, confusion matrices, checkpoints, and emits `cuda/gpu_validation_report.json`.

---

## 4. Return Compact GPU Results Archive to Windows

On PARAM Rudra (`login02`):

```bash
cd /home/amitkumar/hpc_cluster/cluster_stage_minimal
sacct -j "$JOB_ID" -P -o JobID,JobName,Partition,NNodes,AllocCPUS,AllocTRES,Elapsed,MaxRSS,State,ExitCode > "results_cluster/ml_gpu/job_${JOB_ID}/sacct_gpu.txt"
tar -czf results_cluster_gpu.tar.gz results_cluster/ml_gpu "gpu-mlp-${JOB_ID}.out" "gpu-mlp-${JOB_ID}.err"
ls -lh results_cluster_gpu.tar.gz
sha256sum results_cluster_gpu.tar.gz
```

From Windows PowerShell:

```powershell
scp -P 4422 amitkumar@paramrudra.cdacdelhi.in:/home/amitkumar/hpc_cluster/cluster_stage_minimal/results_cluster_gpu.tar.gz D:\HPC\results_cluster_gpu.tar.gz
tar -xzf D:\HPC\results_cluster_gpu.tar.gz -C D:\HPC\final_Project\HPC_MPI_OpenMP
python D:\HPC\final_Project\HPC_MPI_OpenMP\python\validate_gpu_results.py --results-dir D:\HPC\final_Project\HPC_MPI_OpenMP\results_cluster\ml_gpu\job_<JOB_ID>\cuda --require-cuda --cpu-baseline-csv D:\HPC\final_Project\HPC_MPI_OpenMP\results_cluster\ml_gpu\job_<JOB_ID>\cpu_pytorch\ml_gpu_results.csv
```
