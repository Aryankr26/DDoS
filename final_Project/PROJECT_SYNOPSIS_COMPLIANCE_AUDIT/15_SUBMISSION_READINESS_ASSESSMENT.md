# 15 — Submission Readiness Assessment

**Assessment date:** 2026-12-16
**Commit audited:** `c2073ca`

---

## A. Project identity

| Property | Value |
|---|---|
| Title | Design and Performance Evaluation of a Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis |
| Repository | `github.com/Aryankr26/DDoS`, branch `main` |
| Tracked files | 321 |
| Primary dataset | CIC-DDoS2019 (89,431,605 cleaned flows) |
| External validation | NF-CSE-CIC-IDS2018-v3 (57,344 valid windows) |
| Valid windows produced | 62,300 (train 3,176 / test 1,780 / external 57,344) |
| Feature fingerprint | 30 predictors (12 flow + 18 graph), 41-column output |
| Implementations | sequential, OpenMP, MPI, hybrid MPI+OpenMP, CUDA prototype |

---

## B. Dataset and preprocessing — **COMPLETE**

44/44 integrity checks, 89.4M flows reconciled across three splits, zero `window_uid` overlap, leakage columns verified absent per split, windowing rule documented in three places with a 0.1–0.9 threshold sensitivity sweep. The audit records two findings against its own pipeline rather than only successes. Class imbalance is quantified at both flow and window level, including the external set's inversion to 2.22% DDoS.

Three reproduction artifacts are deleted (`processed_full`, `data_prepared`, `01_ML_READY_DATA`), which limits re-derivation but does not invalidate what was measured.

---

## C. Graph construction and features — **COMPLETE**

Directed weighted graphs from `src→dst` forward counters and `dst→src` backward counters, sparse `unordered_map` storage, 64-bit `EdgeKey` packing, Welford variance in `long double`, `uint64_t` overflow guards. All 30 features present and formula-faithful, including the self-loop density exclusion. Validated against an independent NetworkX implementation to `5.68e-14`.

---

## D. HPC implementation — **PARTIAL**

| Mode | Implemented | Correctness | Performance |
|---|---|---|---|
| Sequential | ✅ | ✅ | ✅ local |
| OpenMP | ✅ | ✅ | ✅ 45 runs |
| MPI | ✅ | ✅ 2 ranks | ❌ **none** |
| Hybrid | ✅ | ✅ 2 ranks × 2T | ❌ **none** |

OpenMP scaling is measured to a high standard: 3 repetitions per point, median/min/max/stdev, both end-to-end and kernel speedup, efficiency, throughput, phase breakdown, and peak RSS. Best result 3.400× (external, 6T); best efficiency 84.8% (test, 2T).

MPI and hybrid are **correctness-verified only**. No performance measurement exists at any scale.

---

## E. GPU — **NOT IMPLEMENTED (wrong target)**

The synopsis requires GPU-accelerated batched MLP training and inference. No torch, tensorflow, cupy, or CUDA-ML code exists. MLP is `sklearn.MLPClassifier` (CPU).

The only GPU code is `hpc_cluster/src/benchmark_graph_gpu.cu`, performing graph aggregation on the legacy pipeline. It produced a real and honest result: 30.281 s vs 32.608 s CPU sequential on a 36,062,303-flow subset — **1.077×** — which is the correct outcome for an irregular, memory-latency-bound workload on hardware designed for dense linear algebra.

That result answers a question the synopsis did not ask. It is also on the wrong pipeline.

**Audit finding:** the 30-feature ML dataset is ~7.5 MB and fits the already-proven 10 MiB transfer budget. The cluster storage blocker does **not** prevent GPU-MLP work; only implementation effort does.

---

## F. ML and metrics — **PARTIAL (wrong feature set)**

All three models and the full 3-way ablation exist and are measured, on the **legacy 19-column pipeline**. Key results:

| Direction | Best model | F1 | FPR | PR-AUC |
|---|---|---:|---:|---:|
| 01-12 → 03-11 | Random Forest | 0.8290 | 0.3891 | 0.9345 |
| 03-11 → 01-12 | Random Forest | 0.9448 | 0.3091 | 0.9918 |

Ablation finding, reported honestly: graph features add **+0.197 F1 for Logistic Regression** but only **+0.011 for Random Forest**. The project's thesis is model-dependent, and it says so.

Threshold tuning mostly failed (2 of 6 configurations improved), and that negative result is retained rather than dropped.

Missing: FPR column (derivable, and recovered by this audit for all 24 rows), PR-AUC under its own name, persisted models, and any model trained on the 30 validated features.

---

## G. Dashboard — **NOT IMPLEMENTED**

Five synopsis-mandated panels. Zero implementation. No `streamlit`/`plotly`/`dash`/`gradio` dependency anywhere in the repository or its history.

The complete data layer exists: per-split statistics, 18 graph features × 3 splits × 2 label groups, 24 model/direction/ablation result rows, 45 benchmark rows, 6 graph PDFs, 12 performance plots.

---

## H. Validation and correctness — **EXCEPTIONAL**

Four independent layers, all passing:

| Layer | Method | Result |
|---|---|---|
| L1 | C++ unit tests | 4/4 pass |
| L2 | NetworkX independent reference | max err 5.68e-14 over 1,800 checks |
| L3 | Full-data parallel parity | **0.0** across 62,300 rows × 5 thread counts |
| L4 | Cluster portability parity | **0.0** across 4 modes, 2 fixtures |

Six initial cluster failures (CRLF manifest, missing PMIx) were diagnosed from logs, root-caused, fixed, and rerun to green — with failure logs retained. This is the strongest area of the project by a wide margin.

---

## I. Performance and scaling — **PARTIAL**

Local OpenMP: complete and honest. Cluster: absent.

Audit-derived Amdahl decomposition (not in the reports):

| Split | Serial fraction | Theoretic max |
|---|---:|---:|
| train | 37.1% | 2.69× |
| test | 27.7% | 3.61× |
| external | 15.3% | 6.54× |

Phase attribution on train: graph build parallelises at **4.55×** at 8 threads; **read achieves 1.02×** — it does not parallelise and is the binding constraint. Feature extraction is 0.1% of runtime despite appearing in the project title.

No claim overstatement was found. Legacy cluster timings (MPI-8 ≈ 4.1×) are present and correctly excluded from current claims.

---

## J. Reproducibility and documentation — **PARTIAL**

Documentation: accurate, uncommonly honest, eight real limitations disclosed including three that weaken the project's own case. No overclaiming found on systematic check.

Reproducibility: 5 of 13 steps fully reproducible. Blockers are the smoke-mode notebook default, deleted ML-ready data, and a non-rerunnable `prepare_inputs.py`. The two cheapest fixes (notebook defaults, `joblib.dump`) take under an hour.

Structural risk: no single document states that the legacy and current pipelines are incomparable. This is the highest-probability misreading in the project.

---

## K. Verdict

| Framing | Score | Assessment |
|---|---:|---|
| As an HPC feature-engineering stage with ML handover | **8.5 / 10** | Excellent validation, honest measurement, well-documented limitations |
| As the project described in the synopsis | **3 / 10** | Three P0 deliverables absent, one P0 blocked |
| After ~5.5 days of remediation | **8 / 10** | Only externally blocked cluster scaling remains |

**The engineering is better than the deliverable.** A reviewer reading the code and validation reports finds careful, correct, comparatively strong work. A reviewer reading the synopsis and looking for a dashboard, a GPU-trained model, and cluster scaling plots finds none, and finds that the ML numbers describe a different feature set than the HPC numbers.

The gap is **scope and packaging, not competence**.

---

# Section L — Verification Question Set (48)

Answers derived solely from repository evidence. `YES` = present and evidenced · `NO` = absent · `PARTIAL` = present with a material qualifier.

| # | Question | Answer | Basis |
|---:|---|---|---|
| 1 | Is CIC-DDoS2019 the primary dataset? | **YES** | 89,431,605 flows, 44/44 checks |
| 2 | Are both capture days (`01-12`, `03-11`) used? | **YES** | 11 + 7 flow files |
| 3 | Is the train/test split capture-aware (no same-day leakage)? | **YES** | train = 2018-12-01, test = 2018-11-03 |
| 4 | Are 5-second windows used? | **YES** | `WINDOW_SEC=5`, `wid=⌊ts/5⌋` |
| 5 | Is the windowing rule documented? | **YES** | notebook + 2 reports |
| 6 | Is the attack-share label rule documented? | **YES** | `≥0.50` DDoS share, stated in 3 places |
| 7 | Is window overlap between splits zero? | **YES** | all three pairs = 0 |
| 8 | Is label-derived leakage prevented? | **YES** | `leakage_columns_present: []` per split |
| 9 | Is class imbalance quantified? | **YES** | 99.84% flow-level; 71.79% / 49.21% / 2.22% window-level |
| 10 | Is the optional external dataset used? | **YES** | 57,344 valid windows |
| 11 | Is the external label-purity limitation disclosed? | **YES** | `LIMITATIONS.md` §4 |
| 12 | Are directed weighted graphs constructed? | **YES** | forward on `src→dst`, backward on `dst→src` |
| 13 | Is the density formula as specified? | **YES** | `|E|/(|V|(|V|−1))`, self-loops excluded from numerator |
| 14 | Is the entropy formula as specified? | **YES** | `−Σ pᵢ log₂ pᵢ` |
| 15 | Are exactly 30 features produced? | **YES** | `predictor_count: 30` all splits |
| 16 | Are the 12 flow features present as specified? | **YES** | named and enumerated |
| 17 | Are the 18 graph features present as specified? | **YES** | named and enumerated |
| 18 | Do feature formulas match the documentation? | **YES** | no discrepancy found |
| 19 | Is a sequential implementation present? | **YES** | `--mode sequential` |
| 20 | Is an OpenMP implementation present? | **YES** | `#pragma omp parallel`, thread-local streams |
| 21 | Is an MPI implementation present? | **YES** | `MPI_Init_thread`, LPT partitioning |
| 22 | Is a hybrid MPI+OpenMP implementation present? | **YES** | 2 ranks × 2 threads verified |
| 23 | Is OpenMP scaling measured with repetitions? | **YES** | 45 runs, 3 reps/point, median+stdev |
| 24 | Is execution time compared across **all** modes? | **PARTIAL** | seq/OMP measured; MPI/hybrid smoke only |
| 25 | Is throughput measured? | **YES** | flows/s and windows/s per run |
| 26 | Is speedup measured? | **YES** | end-to-end and kernel, both reported |
| 27 | Is parallel efficiency measured? | **YES** | `speedup/p` per the deck formula |
| 28 | Is memory usage measured? | **YES** | peak RSS via `VmHWM` |
| 29 | Is CPU utilisation measured? | **NO** | not recorded anywhere |
| 30 | Is GPU utilisation measured? | **NO** | no `nvidia-smi`/DCGM sampling |
| 31 | Is H2D/D2H transfer measured? | **NO** | aggregate wall time only |
| 32 | Is MPI performance measured at any scale? | **NO** | correctness only |
| 33 | Is hybrid performance measured at any scale? | **NO** | correctness only |
| 34 | Is cluster-scale scaling measured? | **NO** | all 19 configs BLOCKED |
| 35 | Is the cluster blocker documented with evidence? | **YES** | `PARAM_CLUSTER_READINESS.md`, probes, ENOSPC |
| 36 | Is GPU used for graph aggregation? | **YES** | `benchmark_graph_gpu.cu`, 1.077× |
| 37 | Is GPU used for MLP train or inference? | **NO** | no GPU ML framework anywhere |
| 38 | Is a GPU vs CPU execution-time comparison reported? | **PARTIAL** | 1.077×, but legacy pipeline and non-MLP |
| 39 | Are LR, RF, and MLP all implemented? | **YES** | all three, plus ablation variants |
| 40 | Is the flow/graph/combined ablation present? | **YES** | 18-row table, both directions |
| 41 | Are models trained on the 30 validated features? | **NO** | legacy 19-column only |
| 42 | Are accuracy, precision, recall, and F1 reported? | **YES** | all four, all result tables |
| 43 | Is FPR reported? | **NO** | derivable from `FP`+`TN`; not a column |
| 44 | Is PR-AUC reported? | **YES** | as `average_precision` (identical for binary) |
| 45 | Is the Streamlit dashboard implemented? | **NO** | zero code, zero dependency |
| 46 | Is there an independent reference validation? | **YES** | NetworkX, max err 5.68e-14 |
| 47 | Is full-data parity achieved at zero error? | **YES** | 0.0 across 62,300 rows × 5 thread counts |
| 48 | Does the committed default reproduce reported results? | **NO** | notebook defaults to smoke mode |

**Tally: 35 YES · 2 PARTIAL · 11 NO.**

The 11 NO answers cluster into three groups: the dashboard (1), the GPU-MLP and its metrics (4), cluster/MPI/hybrid performance (3), ML feature-set alignment (1), FPR (1), and reproducibility default (1). Eight of the eleven are addressed by the ~5.5 days of remediation in `13_REMEDIATION_PLAN.md`; three depend on cluster storage.
