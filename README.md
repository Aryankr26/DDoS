# Scalable Hybrid MPI-OpenMP-GPU Framework for Graph-Based DDoS Detection

This repository implements the project described in `PROJECT_SYNOPSIS_DDOS_FINAL (1).docx`: graph-based DDoS detection on CIC-DDoS2019 using 5-second traffic windows, flow/graph traffic fingerprints, ML baselines, and HPC implementations (sequential/OpenMP/MPI/hybrid/GPU prototype).

> **IMPORTANT — two pipelines coexist and are NOT interchangeable.** Read the "Two pipelines" section before comparing any numbers.

---

## Two pipelines (authoritative vs legacy)

| | Pipeline B — Current HPC feature-engineering (authoritative) | Pipeline A — Legacy graph/ML/GPU |
|---|---|---|
| **Location** | `final_Project/HPC_MPI_OpenMP/` | Repository root + `hpc_cluster/` |
| **Entry point** | `src/graph_processor.cpp` + `src/graph_features.cpp/.hpp` | `build_graph_windows.py` |
| **Input** | `HPCFLOW1` binary flow records + per-split window manifests | Raw CIC-DDoS2019 CSVs (`01-12/`, `03-11/`) |
| **Windowing** | 5 s, manifest-driven, offset-validated | 5 s, SQLite aggregation |
| **Output schema** | 41 columns = 8 metadata + 30 features (12 flow + 18 graph) | 19 columns |
| **Valid windows** | 62,300 (train 3,176 / test 1,780 / external 57,344) | 10,355 (train 5,482 / test 4,873) |
| **Label rule** | ≥50% DDoS flow share → DDoS | `ddos_flow_count > 0` (any attack flow) |
| **HPC modes** | sequential, OpenMP, MPI, hybrid (all 4) | sequential, OpenMP (legacy `benchmark_graph_openmp.cpp`) |
| **GPU** | none (planned, not implemented) | CUDA graph aggregation only (`benchmark_graph_gpu.cu`) |
| **ML** | none trained (planned) | LR / RF / MLP on legacy features (sklearn, CPU) |
| **Status** | Correctness-verified (parity 0.0); performance measured for OpenMP; MPI/hybrid smoke-only | End-to-end ML results; legacy cluster timings |
| **Metrics interchangeable?** | **No** — different features, labels, counts. Do not merge or compare as identical. | **No** |

Pipeline B is the authoritative current implementation for the synopsis's HPC feature-engineering requirements. Pipeline A is preserved as relevant legacy evidence (all ML results, GPU graph aggregation, legacy cluster timings come from it).

---

## Project summary

- **Problem:** flow-only DDoS detection misses host-communication structure; large PCAP/flow corpora are expensive to process sequentially.
- **Approach:** build directed weighted IP communication graphs per fixed time window (`source_ip → destination_ip`, weights from packets/bytes/flows), extract graph + flow features, train/evaluate binary classifiers (Benign vs DDoS).
- **Primary dataset:** CIC-DDoS2019 (`01-12` training capture, `03-11` cross-capture test; separate-day evaluation).
- **Optional external validation:** NF-CSE-CIC-IDS2018-v3 subset (`DDoS Dataset/f78acbaa2afe1595_NFV3DATA-A11964_A11964/`).
- **HPC modes:** sequential CPU, OpenMP, MPI, MPI+OpenMP hybrid. CUDA/GPU prototype exists for graph aggregation only (legacy Pipeline A); GPU MLP training/inference is **not implemented**.

---

## Verified completed functionality (this audit)

| Area | Result | Evidence |
|---|---|---|
| Dataset reconciliation | 89,431,605 cleaned flows; 44/44 integrity checks; zero `window_uid` overlap; zero leakage columns | `dataset_audit.json`, `dataset_validation.json` |
| Graph + 30 features | formula-faithful; NetworkX independent reference max err 5.82e-11 (external; train 7.28e-12, test 5.68e-14) | `independent_networkx_validation.json` |
| Full-data parallel parity | 0.0 error across 62,300 rows × 5 thread counts | parity JSONs in `results_local_scaling/` |
| Cluster portability parity | 0.0 error across sequential/OpenMP/MPI/hybrid | cluster smoke validation JSONs |
| OpenMP scaling | best 3.400× (external, 6T); best efficiency 84.8% (test, 2T); 45 runs, 3 reps/point | `benchmark_summary.csv` |
| C++ unit tests | 4/4 pass | `tests/test_graph_features.cpp` |
| Six cluster smoke failures | root-caused (CRLF manifest, PMIx launcher), fixed, rerun green | `sacct_smoke_jobs.psv`, `PARAM_CLUSTER_READINESS.md` |

---

## Missing synopsis requirements (not implemented / blocked)

1. **Streamlit dashboard** — 5 panels, zero code, zero dependency, zero history. (NOT IMPLEMENTED)
2. **GPU-accelerated MLP training + inference** — no `torch`/`tensorflow`/`cupy`; MLP is `sklearn` CPU; only GPU code is legacy graph aggregation. (NOT IMPLEMENTED)
3. **ML training/evaluation on the validated 30-feature dataset** — all LR/RF/MLP results are on Pipeline A legacy features. (NOT IMPLEMENTED on Pipeline B)
4. **Cluster MPI/hybrid performance scaling** — correctness smoke only; full scaling blocked by PARAM Rudra `/home` storage exhaustion (1–5 MiB free, `/scratch` not user-writable). (BLOCKED BY INFRASTRUCTURE)
5. **FPR as an emitted column** — derivable from `FP`/`TN`, not emitted. (PARTIAL)
6. **Persisted models** — none (no `.pkl/.joblib/.onnx/.pt/.h5`). (NOT IMPLEMENTED)
7. **Reproducible committed defaults** — notebook defaults to smoke mode (`RUN_TAG=fast`); reported numbers came from deleted `processed_full`. (PARTIAL)

See `final_Project/PROJECT_SYNOPSIS_COMPLIANCE_AUDIT/` (17 audit artifacts + cleanup manifest) for the full requirement matrix, issue register, remediation plan, and submission-readiness assessment.

---

## Repository layout

- `build_graph_windows.py` — Pipeline A: stream raw CIC-DDoS2019 CSVs into 5-second graph-window features (SQLite aggregation).
- `evaluate_models.py` — Pipeline A: 2-way cross-capture evaluation (LR, RF, MLP).
- `evaluate_ablation.py` — Pipeline A: flow-only / graph-only / combined ablation.
- `tune_thresholds.py`, `threshold_stability.py` — Pipeline A: threshold tuning / chronological stability.
- `benchmark_graph_openmp.cpp` — Pipeline A legacy C++/OpenMP benchmark.
- `hpc_cluster/` — Pipeline A cluster-ready MPI/hybrid/GPU C++/CUDA sources, SLURM scripts, validation tests, reports.
- `final_Project/HPC_MPI_OpenMP/` — Pipeline B final MPI/OpenMP pipeline (C++ processor + Python prep/validation/handover scripts + SLURM/scaling scripts).
- `final_Project/HPC_FINAL_HANDOVER_V2/` — compact handover package (docs, graph statistics/samples, benchmark plots/log summaries; large feature CSV/parquet excluded from git; `01_ML_READY_DATA` deleted locally).
- `derived/` — tracked Pipeline A key outputs (graph windows + metrics/benchmark summaries).
- `final_Project/PROJECT_SYNOPSIS_COMPLIANCE_AUDIT/` — this audit: 17 evidence-backed artifacts + `CLEANUP_MANIFEST.csv`.
- Docs: `PROJECT_SYNOPSIS_DDOS_FINAL (1).docx`.

---

## Data (not tracked)

Raw/large/local-only data is intentionally ignored (`01-12/`, `03-11/`, `DDoS Dataset/`, zips, tarballs, prepared bins, large parquet/csv handover data, venv/build outputs, PPTX/local draft docs).

Place CIC-DDoS2019 CSVs under:
```text
01-12/*.csv     (11 train capture files)
03-11/*.csv     (8 test capture files)
```
Place the optional external dataset under `DDoS Dataset/` (NF-CSE-CIC-IDS2018-v3 subset).

**Note:** `DDoS_project_outputs/processed_full/` (intermediate cleaned Parquet + `HPCFLOW1` binaries used for reported numbers) was deleted locally and is gitignored; only `dataset_audit.json` and `checksum_manifest.sha256` survive. Reported Pipeline B numbers cannot be regenerated from a fresh checkout without re-running `prepare_inputs.py` against raw CSVs.

---

## Python setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`requirements.txt` = pandas, numpy, scikit-learn only (no Streamlit, torch, or CUDA ML framework).

---

## Reproduce Pipeline A graph windows + ML evaluation (legacy)

```powershell
$run = "derived\run_$(Get-Date -Format yyyyMMdd_HHmmss)"
python build_graph_windows.py --input . --output "$run\graph_windows.csv"
python evaluate_models.py --input "$run\graph_windows.csv" --results "$run\cross_capture_results.csv" --predictions "$run\cross_capture_predictions.csv"
python evaluate_ablation.py --input "$run\graph_windows.csv" --results "$run\ablation_results.csv" --predictions "$run\ablation_predictions.csv"
python tune_thresholds.py --input "$run\graph_windows.csv" --results "$run\threshold_results.csv" --predictions "$run\threshold_predictions.csv"
python threshold_stability.py --input "$run\graph_windows.csv" --results "$run\threshold_stability_results.csv" --summary "$run\threshold_stability_summary.csv" --predictions "$run\threshold_stability_predictions.csv"
```

> The committed notebook defaults to smoke mode (`MAX_ROWS_PER_FILE=300000`, `RUN_TAG="fast"`), which does **not** reproduce the reported full-data numbers.

---

## Pipeline B (HPC) build and validation

```powershell
# local C++/OpenMP benchmark (Pipeline A legacy)
g++ -O3 -std=c++17 -fopenmp benchmark_graph_openmp.cpp -o benchmark_graph_openmp.exe

# final MPI/OpenMP project (Pipeline B): local smoke/scaling scripts
pwsh final_Project/HPC_MPI_OpenMP/scripts/build_local.ps1
pwsh final_Project/HPC_MPI_OpenMP/scripts/test_local.ps1
pwsh final_Project/HPC_MPI_OpenMP/scripts/run_local_scaling.ps1
```

Cluster runs use `hpc_cluster/scripts/*.slurm` and `final_Project/HPC_MPI_OpenMP/slurm/*.slurm`.

Validation artifacts: `final_Project/HPC_FINAL_HANDOVER_V2/05_VALIDATION_REPORTS/output_parity_reports/` (NetworkX + full-data parity JSONs).

---

## Current tracked snapshot

- `derived/graph_windows.csv`: 10,355 windows (`01-12` 5,482; `03-11` 4,873), 19 columns (Pipeline A).
- `final_Project/HPC_MPI_OpenMP/src/graph_processor.cpp`: Pipeline B, 889 lines, all 4 modes.
- Cross-capture baselines: `derived/cross_capture_results.csv` (RF strongest F1/acc on 03-11→01-12; MLP highest AUC).
- Local/OpenMP and PARAM representative-subset benchmark summaries under `derived/` and `hpc_cluster/results/representative_benchmarks/`.
- Metrics are research/offline comparisons on prepared datasets; not production IDS claims.

---

## Final project completion roadmap

| Phase | Action | Days | Blocks |
|---|---|---:|---|
| 0 | Fix notebook defaults to full-data; add FPR column; persist models; entry-point pipeline-separation statement | 0.5 | — |
| 1 | Streamlit dashboard, 5 panels on existing data | 1.5 | — |
| 2 | Train/evaluate LR/RF/MLP on Pipeline B 30-feature output | 1.0 | Phase 0 |
| 3 | GPU MLP (train + inference) with H2D/D2H reporting | 1.5 | Phase 2 |
| 4 | Cluster MPI/hybrid scaling (requires PARAM Rudra storage relief) | 1.0 | Infrastructure blocker |
| 5 | Consolidate documentation; fix `--mode=mpi` silent-fallback CLI | 0.5 | — |

Estimated controllable remediation: ~5.5 days; synopsis compliance projected ~8/10 after Phases 0–3.

---

## Audit & repository quality

- `final_Project/PROJECT_SYNOPSIS_COMPLIANCE_AUDIT/CLEANUP_MANIFEST.csv` — file-level cleanup classification for all 343 tracked files (all proposed actions: PRESERVE; no tracked build/cache files exist to delete safely).
- No secrets, credentials, or large unintended binaries are tracked.
- Raw datasets and large outputs are gitignored, not tracked.

Metrics in this repository are research/offline comparisons on prepared datasets; they are not production IDS claims.
