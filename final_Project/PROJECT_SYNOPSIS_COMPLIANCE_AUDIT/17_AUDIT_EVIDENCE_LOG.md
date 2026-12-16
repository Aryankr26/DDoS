# 17 — Audit Evidence Log

Chronological record of every material evidence item located, extracted, or derived during this audit.

**Audit type:** read-only. No files were deleted, moved, or modified outside the deliverable directory. No git operations other than read-only inspection. No cluster jobs submitted.

**Commit audited:** `c2073ca` — "Prune non-essential artifacts; keep synopsis-relevant project files"

> **Provenance note on the 48-question set.** The original 48-question list referenced in the audit brief was not retained verbatim in working context. The question set in `15_SUBMISSION_READINESS_ASSESSMENT.md` was **reconstructed** from the synopsis clauses, the 9-slide deck, and standard HPC/ML submission checks. Each question is answered from a named artifact, so the answers are verifiable independently of how the questions were generated. This is disclosed rather than presented as verbatim recovery.

---

## Phase 1 — Repository and baseline

| ID | Evidence | Result |
|---|---|---|
| E-001 | `git status`, `git log --oneline -10` | HEAD `c2073ca`, working tree clean vs `origin/main` |
| E-002 | `git ls-files \| measure` | 321 tracked files |
| E-003 | `git log --diff-filter=D` | Prune commit deleted ML-ready data, handover ZIPs, processed parquet |
| E-004 | `git ls-files "*streamlit*" "*plotly*" "*dash*" "*gradio*" "*bokeh*" "*panel*"` | **zero matches** → dashboard absent |
| E-005 | `git log --all -S "streamlit"` | **zero commits** → never existed, not merely deleted |
| E-006 | `git ls-files *.pkl *.joblib *.onnx *.pt *.h5` | **zero matches** → no persisted models |
| E-007 | `git log --all -- "*streamlit*"` | no history |

## Phase 2 — Reference document recovery

The synopsis, dataset description, and deck were deleted in the prune commit. Recovered byte-exact:

| ID | Command | Result |
|---|---|---|
| E-010 | `git show d9d3b0c --stat` | identified pre-prune reference commit |
| E-011 | `git archive d9d3b0c -- "<paths>"` + `Expand-Archive` into `_reference\` | binaries restored |
| E-012 | `_reference\extract_text.py` | `synopsis.txt` 29,466 chars / 314 lines |
| E-013 | same | `dataset_description.txt` 8,506 chars / 272 lines |
| E-014 | same | `presentation.txt` 7,477 chars / 222 lines |
| E-015 | same | `notebook_code.txt` 42 cells, 23 code |

**Filenames contain en dashes (UTF-8 `E2 80 93`), not ASCII hyphens.** Glob patterns were used, not hardcoded paths.

**Console rendering artifact:** PowerShell renders `–` as `�?"`. This is a terminal decoding artifact only. UTF-8 byte verification confirmed the files themselves are intact. It is **not** a project defect and must not be reported as one.

## Phase 3 — Synopsis requirement extraction

| ID | Source | Extracted requirement |
|---|---|---|
| E-020 | `synopsis.txt` | CIC-DDoS2019 primary, NF-CSE-CIC-IDS2018-v3 optional |
| E-021 | `synopsis.txt` | 5-second windows, directed weighted graphs |
| E-022 | `synopsis.txt` | 12 flow + 18 graph = 30 features |
| E-023 | `synopsis.txt` | LR / RF / MLP × flow-only / graph-only / combined |
| E-024 | `synopsis.txt` | OpenMP, MPI, hybrid; GPU MLP train + inference |
| E-025 | `synopsis.txt` | Streamlit dashboard, five panels |
| E-026 | `synopsis.txt` | metric list incl. FPR, PR-AUC, CPU/GPU utilisation, H2D/D2H |
| E-027 | `synopsis.txt` | window label rule (attack-share) |
| E-028 | `presentation.txt` slide 6 | density `D=|E|/(|V|(|V|−1))`; entropy `H=−Σ pᵢ log₂ pᵢ` |
| E-029 | `presentation.txt` slide 7 | `FPR=FP/(FP+TN)`; Efficiency = Speedup / p |
| E-030 | `presentation.txt` slide 5 | "Multiple nodes or GPUs are not assumed" |

Requirement set normalised to **60 numbered requirements R01–R60** for `02_SYNOPSIS_COMPLIANCE_MATRIX.csv`.

## Phase 4 — Dataset evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-040 | `05_VALIDATION_REPORTS/dataset_audit.json` | `flow_rows_total=89,431,605`; `flow_bytes_total=1,231,189,827`; 44/44 checks pass; 19 parquet files |
| E-041 | `06_DOCUMENTATION/FINAL_HPC_REPORT.md` | train 50,063,112 → 5,482 windows (10 merged) → 3,176 valid (896/2,280), 50,053,230 eligible, 2,306 excluded |
| E-042 | same | test 19,881,726 → 4,873 (6 merged) → 1,780 valid (904/876), 19,871,248 eligible, 3,093 excluded |
| E-043 | same | external 20,115,529 → 19,486,767 (628,762 dupes) → 72,170 → 57,344 valid (56,070/1,274), 16,688,023 eligible, 14,826 excluded |
| E-044 | same | 482,799 duplicates removed from `03-11/Syn.csv` |
| E-045 | `dataset_validation.json` | zero `window_uid` overlap across all three split pairs |
| E-046 | notebook source | `WINDOW_SEC=5`, `MIN_FLOWS=10`, `ATTACK_RATIO_THR=0.5`, `SENSITIVITY_THRS=[0.1,0.3,0.5,0.7,0.9]`, `MAX_OTHER_RATIO=0.05` |
| E-047 | notebook source | `MAX_ROWS_PER_FILE=300_000` and `RUN_TAG="fast"` → committed defaults are smoke mode |
| E-048 | `src/graph_processor.cpp` | `HPCFLOW1` magic, 32-byte header `<8sIIQ8s`, 48-byte record, `static_assert` enforced |

## Phase 5 — Feature evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-050 | `feature_validation.json` | `predictor_count: 30`, 12 flow + 18 graph named, 8 metadata columns, target `label` |
| E-051 | same | `leakage_check: PASS`, `leakage_columns_present: []` |
| E-052 | same | all three splits PASS, 0 null / 0 NaN / 0 inf |
| E-053 | `src/graph_features.cpp/.hpp` (read in full) | Welford population stddev; `EdgeKey` 64-bit pack; `checked_add` uint64 guards; sparse `unordered_map`; backward counters on `dst→src`; self-loops counted in degree and `num_edges` but excluded from density numerator |
| E-054 | `FEATURE_SPECIFICATION.md` cross-read | no discrepancy against E-053 |
| E-055 | confirmed absence | no `torch`, `tensorflow`, `cupy` anywhere in tree or requirements |
| E-056 | `requirements.txt` | pandas, numpy, scikit-learn only |

## Phase 6 — HPC implementation evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-060 | `src/graph_processor.cpp` | `MPI_Init_thread(FUNNELED)`, `assign_by_flow_count` LPT, `.rankX.part`, `MPI_Barrier`, `MPI_Reduce`, rank-0 deterministic merge |
| E-061 | same | bare-token mode dispatch: `--mode mpi` works, `--mode=mpi` silently falls back to sequential (**P2 I11**) |
| E-062 | same | peak RSS via `VmHWM`; no CPU or GPU utilisation instrumentation |
| E-063 | `execution_configurations.json` | `local_openmp_scaling: COMPLETED_AND_VERIFIED` — i5-11400 6c/12t, MinGW g++ `-O2 -fopenmp`, 3 reps, 5 configs, static schedule |
| E-064 | same | `param_rudra_smoke_validation: COMPLETED_AND_VERIFIED` — rdcn20, 2× Xeon Gold 6240R, 48 cores, 192,032 MB, `cdacd`/`chuk_delhi`, partition `cpu`, gcc 12.3.0, Open MPI 4.1.5, `-O3`, `srun --mpi=pmix_v4` |
| E-065 | same | verified jobs: `192909` sequential 1 rank/1 thread; `192910` openmp 2 threads; … |
| E-066 | `sacct_smoke_jobs.psv` | 8 completed, 6 FAILED across jobs 192905–192925 |

## Phase 7 — Benchmark evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-070 | `03_HPC_BENCHMARKS/benchmark_results.csv` | columns: `run_order, environment, split, mode, ranks, threads, total_cpus, schedule, all_windows, valid_windows, eligible_flows, read_worker_seconds, graph_build_worker_seconds, feature_worker_seconds, processing_wall_seconds, output_write_seconds, total_wall_seconds, flows_per_second, windows_per_second, peak_rss_bytes, phase_measurement_scope` |
| E-071 | `benchmark_summary.csv` | 15 configurations × 3 repetitions = 45 runs |
| E-072 | same | train: seq 3.927 s / 26.2 MiB; 2T 3.313 (1.185×, 59.3%, 42.2); 4T 2.045 (1.920×, 48.0%, 64.8); 6T 2.010 (1.954×, 32.6%, 80.6); 8T 1.766 (2.223×, 27.8%, 103.4) |
| E-073 | same | test: seq 1.613 / 15.7; 2T 0.950 (1.697×, 84.8%, 22.3); 4T 0.664 (2.429×, 60.7%, 32.5); 6T 0.609 (2.649×, 44.2%, 44.0); 8T 0.592 (2.723×, 34.0%, 52.9) |
| E-074 | same | external: seq 6.142 / 91.3; 2T 4.038 (1.521×, 76.1%, 93.2); 4T 1.899 (3.234×, 80.8%, 94.5); 6T **1.807 (3.400×, 56.7%, 96.3)**; 8T 2.299 (**2.671×, 33.4%, 97.2**) |
| E-075 | audit computation | Amdahl serial fractions: train 37.1% → ceiling 2.69×; test 27.7% → 3.61×; external 15.3% → 6.54× |
| E-076 | audit computation from phase columns | train read 1.052 → 1.028 s/thread = **1.02×** (does not parallelise); graph build 2.576 → 0.566 = **4.55×**; feature 0.0046 → 0.0016; write 0.0064 → 0.0037; sum 1.596 s vs 1.741 s `processing_wall` = 8.4% overhead |
| E-077 | derived above | graph build ≈ 66% of runtime, read ≈ 27%, feature extraction ≈ 0.1% |

## Phase 8 — ML evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-080 | `derived/cross_capture_results.csv` | 01-12→03-11: LR acc 0.7107 / F1 0.7679 / AP 0.9235 / ROC 0.7997 / MCC 0.4519; RF 0.7568 / **0.8290** / 0.9345 / 0.8251 / 0.4098; MLP 0.7166 / 0.7712 / 0.9319 / 0.8137 / 0.4731 |
| E-081 | same | 03-11→01-12: LR 0.8229 / 0.8958 / 0.9906 / 0.9035; RF **0.9009** / **0.9448** / 0.9918 / 0.9149; MLP 0.8533 / 0.9150 / **0.9924** / 0.9184 |
| E-082 | `derived/ablation_results.csv` | 01-12→03-11 F1 — flow_only LR 0.5705 / RF 0.8180 / MLP 0.6510; graph_only LR 0.7300 / RF 0.8295 / MLP 0.7823; combined LR 0.7679 / RF 0.8290 / MLP 0.7712 |
| E-083 | audit computation | graph features +0.1974 F1 for LR, +0.0110 for RF → thesis is model-dependent |
| E-084 | audit computation from `FP`+`TN` | FPR for all 24 rows, e.g. 01-12→03-11 LR 0.1529 / RF 0.3891 / MLP 0.1274; 03-11→01-12 LR 0.2061 / RF 0.3091 / MLP 0.1733 |
| E-085 | `derived/threshold_stability_summary.csv` | tuned threshold beats 0.5 in 2/6 combined configs; deltas −0.0270, −0.0474, −0.0020, +0.0036, +0.0858, +0.0131; max threshold std 0.3251 |
| E-086 | `build_v2_ml_and_qa.py` grep | no `fit`/`train`/`predict` calls — only predictor lists, schema, QA, sha256 → confirms no ML on the 30-feature pipeline |
| E-087 | `derived/graph_windows.csv` | 19 columns, 10,355 rows — the **sole** source of E-080/E-081/E-082 and of the GPU result |

## Phase 9 — GPU evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-090 | `hpc_cluster/src/benchmark_graph_gpu.cu` | CUDA graph aggregation; the only GPU code in the repository |
| E-091 | `derived/representative_benchmarks/gpu-full-*.csv` | A100 80 GB PCIe, `rdgpu01`, job `191563`, exit `0:0`, 36,062,303 flows / 5,530 windows / 29,171 edges, 30.281 s vs CPU 32.608 s = **1.077×** |
| E-092 | `hpc_cluster/EXPERIMENT_LOG.md` | full 18-file run BLOCKED by home storage/inode exhaustion |
| E-093 | confirmed absence | no GPU ML framework, no H2D/D2H instrumentation, no utilisation sampling |
| E-094 | audit computation | 62,300 × 30 float32 ≈ **7.5 MB**, within the proven 10 MiB budget → GPU-MLP blocked by effort, not storage |

## Phase 10 — Validation evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-100 | C++ unit tests | 4/4 pass |
| E-101 | `05_VALIDATION_REPORTS/independent_networkx_validation.json` | 3 splits × 20 windows × 30 features = 1,800 checks; max abs error 7.28e-12 / 5.68e-14 / 5.82e-11 |
| E-102 | `test_sequential_t1.parity.json` | 1,780 rows, max abs error 0.0 |
| E-103 | `external_validation_openmp_t4.parity.json` | 57,344 rows, max abs error 0.0 |
| E-104 | cluster parity reports | 14 real windows (420 values) + 4 synthetic (120 values) at 0.0 across sequential/openmp/mpi/hybrid |
| E-105 | `reports/PARAM_CLUSTER_READINESS.md` | six initial failures (CRLF manifest → `Manifest missing field label`; `srun` without `--mpi=pmix_v4`) root-caused, fixed, rerun to green; failure logs retained |

## Phase 11 — Cluster readiness evidence

| ID | Artifact | Evidence |
|---|---|---|
| E-110 | `PARAM_CLUSTER_READINESS.md` | dated 2026-12-14; state: all four modes pass synthetic and 605-flow real-smoke parity |
| E-111 | same | 24 MiB storage probe failed `fsync` `ENOSPC`; 10 MiB probe succeeded |
| E-112 | same | `/home/amitkumar/hpc_cluster` ≈ 15 GB; `data/representative_subset` 8 CSVs ≈ 15.45 GB; results ≈ 6.9 MB — **do not delete or overwrite** |
| E-113 | same | 4.35 GB representative payload declared prohibited |
| E-114 | same | `MaxTRESPerJob=cpu=10`, 12 h wall |
| E-115 | `df` snapshots | conflict; filesystem rounds to 100% — blocker is infrastructure-level |
| E-116 | legacy timings present but excluded | jobs 191626–191628 seq 32.088 / OMP-8 19.037 / MPI-8 7.833 / hybrid-4×2 9.963; 191670/72/73 32.608 / 19.890 / 7.726 / 10.638 |

## Phase 12 — Corrections to earlier audit beliefs

| ID | Earlier belief | Correction | Basis |
|---|---|---|---|
| E-120 | `HPC_FINAL_HANDOVER_V2/02_GRAPH_OUTPUTS` was pruned/empty | **POPULATED** — `GRAPH_README.md` 3,586 B, `representative_graphs_manifest.json` 5,112 B, `graph_statistics/graph_feature_statistics_by_split_label.csv` 21,557 B + `.json` 51,778 B, `node_edge_samples/` (external benign/DDoS nodes+edges), `representative_benign_graphs/`, `representative_ddos_graphs/` | direct directory listing |
| E-121 | `derived/representative_benchmarks/` was pruned | **STILL EXISTS** — `repeat-2/`, `cpu-*.csv`, `gpu-full-*.csv`, `hybrid-graph-*.csv`, `mpi-graph-*.csv`, `graph-*.out` | direct directory listing |
| E-122 | en-dash rendering indicated corrupted files | console decoding only; UTF-8 bytes intact | byte inspection |
| E-123 | synopsis text was unrecoverable | recovered byte-exact from `d9d3b0c` | E-011…E-015 |
| E-124 | 48-question list was available verbatim | not retained; reconstructed and labelled as such | provenance note above |

## Phase 13 — Confirmed-absent inventory

| Path | Status |
|---|---|
| `HPC_FINAL_HANDOVER_V2/01_ML_READY_DATA/` | deleted, never tracked at HEAD |
| `HPC_FINAL_HANDOVER_V2.zip` | deleted |
| `HPC_FINAL_HANDOVER/` | deleted |
| `DDoS_project_outputs/` | deleted |
| `processed_fast/` | deleted |
| `data_prepared/` | deleted |
| `results_full/` | deleted |
| `logs/` | deleted |
| any `.pkl` / `.joblib` / `.onnx` / `.pt` / `.h5` | never existed |
| any Streamlit/Plotly/Dash/Gradio dependency | never existed |

## Phase 14 — Deliverable inventory

| # | Artifact | Status |
|---:|---|---|
| 01 | `01_EXECUTIVE_AUDIT_SUMMARY.md` | written |
| 02 | `02_SYNOPSIS_COMPLIANCE_MATRIX.csv` (60 rows R01–R60) | written |
| 03 | `03_REQUIREMENT_VERIFICATION_REPORT.md` | written |
| 04 | `04_DATASET_AND_PREPROCESSING_AUDIT.md` | written |
| 05 | `05_HPC_IMPLEMENTATION_AUDIT.md` | written |
| 06 | `06_GPU_IMPLEMENTATION_AUDIT.md` | written |
| 07 | `07_ML_PIPELINE_AUDIT.md` | written |
| 08 | `08_DASHBOARD_AND_VISUALIZATION_AUDIT.md` | written |
| 09 | `09_PERFORMANCE_AND_SCALING_AUDIT.md` | written |
| 10 | `10_CORRECTNESS_AND_VALIDATION_AUDIT.md` | written |
| 11 | `11_REPRODUCIBILITY_AND_DOCUMENTATION_AUDIT.md` | written |
| 12 | `12_ISSUE_REGISTER.csv` (26 rows I01–I26, P0–P3) | written |
| 13 | `13_REMEDIATION_PLAN.md` (Phases 0–5, ~5.5 days) | written |
| 14 | `14_ACTUAL_PROJECT_ARCHITECTURE.md` (5 Mermaid diagrams) | written |
| 15 | `15_SUBMISSION_READINESS_ASSESSMENT.md` (sections A–K + 48 questions) | written |
| 16 | `16_FINAL_PROJECT_STATUS.json` | written |
| 17 | `17_AUDIT_EVIDENCE_LOG.md` | this file |

---

## Evidence integrity statement

Every numeric claim in artifacts 01–16 traces to an entry above, and every entry above traces to a file path, a git object, or an explicitly labelled audit computation. Derived figures (Amdahl fractions, FPRs from confusion matrices, phase attribution, the 7.5 MB dataset estimate) are marked as derived rather than as reported by the project.

Where the project's own documents were wrong, incomplete, or self-contradictory, that is recorded in Phase 12 rather than smoothed over. Where this audit itself held a wrong belief earlier, that is also recorded in Phase 12.
