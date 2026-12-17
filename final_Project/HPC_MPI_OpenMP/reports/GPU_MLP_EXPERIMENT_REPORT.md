# PyTorch MLP GPU Experiment & Readiness Report (Pipeline B — 30 Features)

**Authoritative Input:** Frozen 30-feature Pipeline B dataset (`62,300` valid windows: `3,176` train, `1,780` test, `57,344` external validation)  
**Model Architecture:** `MLP(n_features -> 64 -> ReLU -> Dropout(0.2) -> 64 -> ReLU -> Dropout(0.2) -> 1)`, `BCEWithLogitsLoss(pos_weight)`, `Adam(lr=1e-3)`, `batch_size=256`, early stopping `patience=10` (training-only `StandardScaler`)  
**Status Summary:**
- **Local PyTorch CPU Verification (`device=cpu`, `cuda_available=False`):** **COMPLETE & VERIFIED** (`results_local_scaling/ml/ml_gpu_results.csv`, `6` directions, combined `30` features)
- **PARAM Rudra NVIDIA A100 80 GB CUDA Execution (`--device cuda`):** **PENDING** manual execution of `slurm/run_gpu_mlp.slurm` on `gpu` partition (`rdgpu*`)

---

## 1. Phase A Audit & Code Remediation (`train_ml_gpu.py`, `run_gpu_mlp.slurm`, `validate_gpu_results.py`)

Before cluster execution, the existing GPU pipeline code was audited and repaired to meet strict scientific validation standards:
1. **Per-Run Peak VRAM Reset (`train_ml_gpu.py`):** Added `torch.cuda.reset_peak_memory_stats(device)` before each split-direction run (previously omitted, which would have leaked cumulative peak VRAM across runs).
2. **Untimed Warmup & Synchronized Timing Boundaries:** Added once-per-process `warmup_cuda(device)` before timed iterations and `torch.cuda.synchronize(device)` after `H2D`, `training`, `inference`, and `D2H`.
3. **Explicit CUDA Fail-Fast Guard:** `--device cuda` now fails loudly if `torch.cuda.is_available() == False` rather than falling back to CPU.
4. **Input Provenance & Integrity:** Verified finite checks (`NaN`/`Inf` rejection), exact `ALL_PREDICTORS` ordering, SHA-256 checksum logging (`run_metadata.json`), and created a compact canonical `10.02 MiB` staging bundle (`param_rudra_gpu_bundle.tar.gz`) containing `frozen_valid_features.csv.gz` (`62,300` rows, `sha256: bf78cbec76e9c97c871f8de04f88794455e4116fec900766db5a2547b8d9b616`).
5. **Independent Phase-E Validator (`python/validate_gpu_results.py`):** Recomputes confusion matrices (`TN, FP, FN, TP`) and metrics (`Acc, Prec, Rec, F1, FPR, ROC-AUC, PR-AUC`) directly from `ml_gpu_predictions.csv`, verifies reloadability and `feature_cols` schema of every `.joblib` checkpoint, and enforces `--require-cuda` against CPU masquerading.
6. **Hardened SLURM Driver (`slurm/run_gpu_mlp.slurm` + `scripts/check_gpu_env.sh`):** Validates PyTorch+CUDA packages on the allocated GPU node, logs `nvidia-smi` / `lscpu`, runs A100 CUDA ablation (`combined`, `graph_only`, `flow_only`) **and** a comparable same-node 4-CPU PyTorch baseline (`cpu_pytorch/`), then runs `validate_gpu_results.py --require-cuda`.

---

## 2. Verified Local CPU PyTorch Baseline (`device=cpu`, NOT GPU Performance Evidence)

*(Measured locally on Windows Intel Core i5-11400 CPU; `cuda_available=False`, `gpu_peak_mb=0.0`.)*

| Direction | Feature Set | Train Win | Test Win | Accuracy | F1 (DDoS) | FPR | PR-AUC | ROC-AUC | Train (s) | Infer (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `train -> test` | `combined` (`30`) | `3,176` | `1,780` | `0.9410` | `0.9392` | `0.0442` | `0.9796` | `0.9850` | `1.507` | `0.0006` |
| `test -> train` | `combined` (`30`) | `1,780` | `3,176` | `0.8895` | `0.9180` | `0.0413` | `0.9803` | `0.9432` | `1.099` | `0.0011` |
| `train -> external_validation` | `combined` (`30`) | `3,176` | `57,344` | `0.0898` | `0.0464` | `0.9308` | `0.0324` | `0.6590` | `1.884` | `0.0208` |
| `test -> external_validation` | `combined` (`30`) | `1,780` | `57,344` | `0.0455` | `0.0444` | `0.9761` | `0.0258` | `0.5708` | `1.131` | `0.0177` |
| `external_validation -> train` | `combined` (`30`) | `57,344` | `3,176` | `0.6829` | `0.7166` | `0.0000` | `0.9123` | `0.7679` | `28.645` | `0.0007` |
| `external_validation -> test` | `combined` (`30`) | `57,344` | `1,780` | `0.7860` | `0.7221` | `0.0000` | `0.8377` | `0.7847` | `28.767` | `0.0039` |

*(Note: CIC-DDoS2019 `train`/`test` -> NF-CICIDS2018-v3 `external_validation` exhibits severe domain/counter-semantics shift for unadapted `StandardScaler` MLPs — documented honestly alongside sklearn RF's `F1=0.8291` on tree splits.)*

---

## 3. PARAM Rudra NVIDIA A100 CUDA Results (**PENDING CLUSTER EXECUTION**)

All NVIDIA A100 measurements (`cuda_device_name`, `h2d_seconds`, `training_seconds`, `inference_seconds`, `d2h_seconds`, `gpu_peak_mb`, same-node CPU vs A100 speedup, and `gpu_validation_report.json`) remain **PENDING** user execution of the commands in `reports/PARAM_RUDRA_GPU_RUNBOOK.md`. Zero CUDA numbers are fabricated.
