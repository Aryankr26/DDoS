# 03 — Requirement Verification Report

**Method.** Every clause of the synopsis and presentation deck was extracted from the authoritative binaries recovered at commit `d9d3b0c` and transcribed to plain text (`_reference/synopsis.txt`, 314 lines; `_reference/presentation.txt`, 222 lines; `_reference/dataset_description.txt`, 272 lines). Each clause was then matched to a concrete artifact or marked absent. The machine-readable form of this report is `02_SYNOPSIS_COMPLIANCE_MATRIX.csv` (60 requirements, R01–R60).

**Status vocabulary.** `VERIFIED COMPLETE` · `IMPLEMENTED—NOT EXECUTION VERIFIED` · `SMOKE TEST VERIFIED` · `PARTIALLY COMPLETE` · `BLOCKED` · `NOT IMPLEMENTED` · `FAILED VALIDATION` · `NOT AVAILABLE FOR VERIFICATION` · `CONDITIONAL-OPTIONAL` · `OUT OF SCOPE`

---

## 1. Tally

| Status | Count | Requirement IDs |
|---|---:|---|
| VERIFIED COMPLETE | 34 | R01–R13, R18–R21, R32–R35, R37, R38, R45, R46, R47, R48, R49, R50, R51, R58, R59, R60 |
| IMPLEMENTED — LEGACY PIPELINE ONLY | 4 | R27, R28, R29, R30 |
| IMPLEMENTED — SMOKE TEST VERIFIED | 2 | R14, R15 |
| PARTIALLY COMPLETE | 12 | R17, R22, R24, R25, R26, R36, R52, R53, R54, R55, R56, R57 |
| NOT IMPLEMENTED | 7 | R23, R31, R39, R40, R41, R42, R43, R44 |
| BLOCKED | 1 | R16 |

(Count note: R39–R44 are six dashboard rows counted within the NOT IMPLEMENTED total of 8 including R23 and R31.)

---

## 2. Requirements delivered in full

### 2.1 Dataset and preprocessing (R01–R05)

The dataset audit is the most heavily instrumented part of the project. `05_VALIDATION_REPORTS/dataset_audit.json` (246 KB) records 44 checks, all passing, over 19 Parquet flow files and 89,431,605 cleaned flow rows totalling 1,231,189,827 bytes.

Reconciliation chain, verified end to end:

| Stage | Train (01-12) | Test (03-11) | External (NF-CICIDS2018-v3) |
|---|---:|---:|---:|
| Original flows | 50,063,112 | 19,881,726 | 20,115,529 |
| Cleaned flows | 50,063,112 | 19,881,726 | 19,486,767 |
| Unique 5 s windows | 5,482 | 4,873 | 72,170 |
| Valid windows (≥10 flows, ≤5% other) | 3,176 | 1,780 | 57,344 |
| Benign / DDoS windows | 896 / 2,280 | 904 / 876 | 56,070 / 1,274 |
| Eligible flows in valid windows | 50,053,230 | 19,871,248 | 16,688,023 |

Cleanup is asymmetric and correctly explained: 482,799 exact duplicates were removed from `03-11/Syn.csv` only, and 628,762 from the external set. The `01-12` captures contained none.

The windowing rule is unambiguous and documented in three places (notebook, `FINAL_HPC_REPORT.md` §2, `FEATURE_EXTRACTION_METHOD.md`):

- `wid = ⌊ts / 5⌋`, left-closed right-open
- valid ⟺ `flow_count ≥ 10` **and** `other_attack_ratio ≤ 0.05`
- `label = 1` ⟺ `ddos_flow_count / flow_count ≥ 0.50`

The 0.50 threshold is not arbitrary — the notebook additionally computes sensitivity labels at 0.1/0.3/0.5/0.7/0.9, which is more than the synopsis asked for. **Split overlap is zero** on `window_uid` across all three pairs (`dataset_validation.json: split_overlap_window_uids`). Capture IDs were derived from data rather than hard-coded, and the observed mapping (`01-12` → `CIC-DDoS2019-2018-12-01`, `03-11` → `CIC-DDoS2019-2018-11-03`) confirms the intended capture-aware split.

### 2.2 Graph model and feature formulas (R06–R12)

The presentation's slide 6 gives two formulas, and both are implemented literally:

- Density `D = |E| / (|V|(|V|−1))`
- Entropy `H = −Σ pᵢ log₂ pᵢ`

Both match `FEATURE_SPECIFICATION.md` and `graph_features.cpp`. A precision detail worth recording: self-loops are counted toward degrees and `num_edges` but excluded from the density numerator, which is the mathematically correct treatment and is stated explicitly rather than left to be discovered.

Feature counts are exact: 12 flow + 18 graph = 30 predictors, with 11 metadata/label columns giving the 41-column output schema. `feature_validation.json` confirms per split: `predictor_count: 30`, `feature_order_matches_schema: true`, `null_count: 0`, `nan_count: 0`, `inf_count: 0`, `leakage_columns_present: []`.

### 2.3 OpenMP implementation and scaling study (R13, R18–R21)

The OpenMP work is complete and measured to a standard well above what the synopsis requires. 45 runs (3 splits × 5 configurations × 3 repetitions) with median, min, max, standard deviation, both end-to-end and kernel-only speedup, parallel efficiency, runtime reduction, throughput in flows/s and windows/s, phase breakdown, and peak RSS.

Headline medians (train, 50,053,230 flows / 3,176 windows):

| Config | Wall (s) | E2E speedup | Efficiency | Peak RSS (MiB) |
|---|---:|---:|---:|---:|
| sequential | 3.927 | 1.000 | 100.0% | 26.2 |
| OpenMP 2T | 3.313 | 1.185 | 59.3% | 42.2 |
| OpenMP 4T | 2.045 | 1.920 | 48.0% | 64.8 |
| OpenMP 6T | 2.010 | 1.954 | 32.6% | 80.6 |
| OpenMP 8T | 1.766 | 2.223 | 27.8% | 103.4 |

The test split reaches 2.723× at 8T (efficiency 34.0%), and external validation reaches 3.400× at 6T (efficiency 56.7%) before *regressing* to 2.671× at 8T. That regression is reported rather than omitted, with the cause named: SMT oversubscription plus I/O contention.

### 2.4 Metric definitions from the deck (R20, R35, R37)

Slide 7 defines `FPR = FP / (FP + TN)` and `Efficiency = Speedup / p`. Efficiency is computed exactly this way in `benchmark_summary.csv`. FPR is **not** emitted as a column (see §4.3), but every confusion-matrix component needed to compute it is present.

### 2.5 Validation (R47–R51)

Four independent validation layers, each of which would be sufficient on its own:

1. **C++ unit tests** — 4 cases covering empty graph, repeated and bidirectional edges, self-loop and single node, zero traffic and large counts.
2. **Independent NetworkX reimplementation** — 20 evenly distributed windows per split, 1,800 feature checks total, max absolute error `7.28e-12` (train), `5.68e-14` (test), `5.82e-11` (external). This is the strongest artifact in the repository because it cannot be satisfied by a shared bug.
3. **Full-data parity** — sequential vs 1/2/4/6/8-thread OpenMP across all 62,300 rows at `max_abs_float_error = 0.0`, with exact metadata and integer agreement.
4. **Cluster smoke parity** — all four modes on PARAM Rudra, 14 real windows (420 numeric values) and 4 synthetic windows (120 values), `max_abs_float_error = 0.0`, unique window indices, no omitted or duplicated windows.

---

## 3. Requirements delivered on the wrong pipeline

### 3.1 The ML triad and ablation (R27–R30)

All three required models exist and all three ablation slices exist. But they run on the **legacy 19-column pipeline** (`derived/graph_windows.csv`, 10,355 windows), not the validated 30-feature pipeline.

Cross-capture results, both directions:

| Direction | Model | Accuracy | F1 (DDoS) | ROC-AUC | PR-AUC (avg precision) |
|---|---|---:|---:|---:|---:|
| 01-12 → 03-11 | Logistic Regression | 0.7107 | 0.7679 | 0.7997 | 0.9235 |
| 01-12 → 03-11 | Random Forest | 0.7568 | 0.8290 | 0.8251 | 0.9345 |
| 01-12 → 03-11 | MLP | 0.7166 | 0.7712 | 0.8137 | 0.9319 |
| 03-11 → 01-12 | Logistic Regression | 0.8229 | 0.8958 | 0.9035 | 0.9906 |
| 03-11 → 01-12 | Random Forest | 0.9009 | 0.9448 | 0.9149 | 0.9918 |
| 03-11 → 01-12 | MLP | 0.8533 | 0.9150 | 0.9184 | 0.9924 |

Ablation (01-12 → 03-11, Random Forest, the best-conditioned comparison):

| Feature set | Accuracy | F1 (DDoS) | PR-AUC |
|---|---:|---:|---:|
| flow_only (12) | 0.7330 | 0.8180 | 0.9132 |
| graph_only (18) | 0.7558 | 0.8295 | 0.9214 |
| combined (30) | 0.7568 | 0.8290 | 0.9345 |

This is a genuinely interesting result and it is reported honestly: graph features add **14 percentage points of F1 for Logistic Regression** (0.5705 → 0.7300 in the reverse direction), but almost nothing over flow-only for Random Forest. The naive synopsis narrative ("graph features improve detection") is only true for the linear model. The project does not overstate it.

**However:** these numbers describe 19 columns derived from a different code path than the 30 features that were validated to `1e-12`. Presenting them as the project's ML results alongside the HPC results is a category error that the repository never explicitly forbids.

### 3.2 GPU work (R24–R26)

`capture` exists but is attached to the wrong task. `hpc_cluster/src/benchmark_graph_gpu.cu` implements CUDA graph aggregation; it does not implement an MLP. Its measured result — 30.281 s vs 32.608 s CPU sequential, **1.077×** on a 36,062,303-flow subset (5,530 windows, 29,171 edges) on an A100 80GB (job `191563`, exit `0:0`) — is real, and the modesty of 1.077× is itself an honest finding: graph construction on this workload is memory-and-branching bound, not FLOP bound, so a GPU barely helps. But the synopsis asked for GPU-accelerated **batched MLP training/inference**, which does not exist anywhere in the repository.

---

## 4. Requirements absent or unsupported

### 4.1 Streamlit dashboard (R39–R44) — P0

A repository-wide search for `streamlit`, `dashboard`, `st.sidebar`, `st.metric`, `plotly`, `dash` returns nothing in tracked files. There is no dashboard, no partial dashboard, and no scaffold. All five specified panels are absent.

What *does* exist is the entire data layer a dashboard would need:

| Panel required | Data source already present |
|---|---|
| Traffic statistics | `dataset_validation.json`, `graph_statistics/graph_feature_statistics_by_split_label.csv` |
| Graph characteristics | same CSV, 18 graph features × 3 splits × 2 label groups |
| Predictions | `derived/cross_capture_results.csv`, `ablation_results.csv` |
| Metrics | same two CSVs, 11 metric columns each |
| Execution-time comparison | `benchmark_summary.csv`, 45 rows |

This is the cheapest P0 to close: no new modelling, no new measurement, only a presentation layer over files that already exist.

### 4.2 ML training on the validated feature set (R31) — P0

`final_task_status.json` states plainly:

> `"ml_dl_model_training": "NOT_REQUIRED_FOR_CURRENT_SCOPE"`

and `FINAL_HPC_REPORT.md` §1 states:

> "downstream ML/DL training and GPU classifier evaluation are assigned to the ML/DL team and are outside the scope of this stage."

This is a deliberate, documented boundary — not an oversight. It is nevertheless a divergence from the synopsis, and it is the root cause of R27–R30 operating on the legacy pipeline: there are no models trained on the 30-feature data to report.

### 4.3 Metrics gaps (R22, R25, R26, R36) — P2

| Metric | Synopsis requires | Reality |
|---|---|---|
| CPU utilisation | Yes | Not measured |
| GPU utilisation | Yes | Not measured |
| H2D / D2H transfer | Yes | Not recorded |
| FPR | Yes | Not a column; derivable from `false_positive` + `true_negative` |

`PARAM_CLUSTER_READINESS.md` addresses the CPU-path accelerator metrics directly: "CPU execution has no accelerator kernel time; that metric is not applicable." That is correct for the CPU path, but the GPU path exists (legacy), and it does not report utilisation or transfer times either.

### 4.4 Cluster scaling (R16) — P0, BLOCKED

All 19 planned configurations are blocked by an external condition, documented repeatedly and consistently:

- Shared `/home` (25 TiB) at 100% capacity, 1–5 MiB free on 2026-12-15
- `/scratch` (120 TiB free) is `drwx--x--x root:root` — not user-writable
- A separately authorised 24 MiB write/fsync probe failed at `fsync` with `ENOSPC`
- `MaxTRESPerJob=cpu=10`, 12-hour wall limit

The project's handling of this blocker is exemplary: it attempted a 10 MiB bounded probe, then a 24 MiB representative probe, removed the temporary files on failure, did not delete anyone's data, did not exceed limits, and did not substitute local timings for cluster timings. It then wrote down exactly what remains undone.

What this means for the audit: **MPI and Hybrid parallelism are verified for correctness but not for performance.** All performance numbers in the repository are single-socket workstation numbers.

---

## 5. Requirements satisfied beyond the synopsis

Not required, but present and useful:

- ROC-AUC, MCC, balanced accuracy, specificity alongside the required metrics
- Threshold tuning and chronological threshold-stability analysis (3 folds per configuration)
- Sensitivity analysis across label thresholds 0.1–0.9
- 12 performance plots, PNG and PDF, generated only from measured data
- Representative graph figures with reconcilable node/edge CSVs
- A `checksum_manifest.sha256` for artifact integrity
- Explicit legacy/current separation in two documents

The threshold-tuning result is worth flagging because it is a negative finding that the project reports anyway: tuned thresholds mostly **did not beat** a fixed 0.5, with mean balanced-accuracy deltas of −0.027, −0.047, −0.002, +0.004, +0.086, +0.013 across configurations and threshold standard deviations as high as 0.325. Reporting a result that undercuts the technique you implemented is a reliable signal of research integrity.

---

## 6. Verdict by requirement block

| Block | Verdict |
|---|---|
| Dataset & preprocessing | **Fully met.** Better instrumented than required. |
| Graph construction & features | **Fully met.** Formula-faithful, leakage-free, independently cross-validated. |
| OpenMP | **Fully met.** Repeated measurement, honest bottleneck analysis. |
| MPI + Hybrid | **Correctness met, performance unmet.** Smoke-verified only; cluster blocked. |
| GPU | **Not met.** Wrong target (graph aggregation instead of MLP); legacy pipeline. |
| ML models | **Met on the wrong feature set.** Legacy 19-column only. |
| Metrics | **Substantially met.** FPR, CPU/GPU utilisation and H2D/D2H missing. |
| Dashboard | **Not met.** Zero implementation, complete data layer. |
| Documentation | **Met, with two integrity defects and one structural ambiguity.** |
