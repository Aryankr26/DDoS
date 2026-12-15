# Reproducibility Guide

## 1. Local Build, Unit Tests, and Smoke Validation

From `04_SOURCE_CODE/` (or `D:\HPC\final_Project\HPC_MPI_OpenMP`):
```powershell
.\scripts\build_local.ps1
.\scripts\test_local.ps1
```
Expected result: `PASS graph feature unit tests`, synthetic fixture parity `max_abs_float_error=0.0`, and NetworkX validation `PASS`.

## 2. Reproducing Local Full-Data OpenMP Scaling

Requires prepared `data_prepared/{train,test,external_validation}.{flows.bin,windows.csv}`:
```powershell
.\scripts\run_local_scaling.ps1
```
Then generate summary tables and plots:
```powershell
.\.venv\Scripts\python.exe .\python\generate_v2_plots_and_graphs.py --project-dir . --handover-dir ..\HPC_FINAL_HANDOVER_V2
```

## 3. Reproducing ML-Ready Handover & Validation

```powershell
.\.venv\Scripts\python.exe .\python\build_v2_ml_and_qa.py --project-dir . --handover-dir ..\HPC_FINAL_HANDOVER_V2
```

## 4. Verifying Handover Integrity (SHA-256)

```powershell
# Verify ML datasets
Get-FileHash .\01_ML_READY_DATA\*.csv, .\01_ML_READY_DATA\*.parquet
# Compare against 05_VALIDATION_REPORTS/checksum_manifest.sha256
```

## 5. PARAM Rudra Cluster Reproduction (Once Storage Is Restored)

1. Verify `/home` or `/scratch` writable capacity exceeds `24 MiB` (for representative subset) or `15 GiB` (for full 4.35 GB inputs + 3-rep outputs).
2. Compile with `module load compiler/gcc/12.3 compiler/openmpi/4.1.5 && bash scripts/compile_cluster.sh`.
3. Validate Slurm allocation shapes with `sbatch --test-only` before submitting `slurm/run_scaling.slurm` (respecting `MaxTRESPerJob=cpu=10`, `account=cdacd`, `qos=chuk_delhi`).
4. Validate all outputs against sequential references using `python3 python/compare_feature_outputs.py` (`1e-12` float tolerance, exact metadata/integers) and `python/validate_cluster_matrix.py`.
