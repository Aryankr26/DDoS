# 01 — Executive Audit Summary

**Project:** Design and Performance Evaluation of a Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis
**Audited artifact:** `D:\HPC` @ commit `c2073ca` (branch `main`, clean vs `origin/main`, 321 tracked files)
**Authoritative requirement sources:** `PROJECT_SYNOPSIS_DDOS_FINAL (1).docx` (recovered byte-exact from commit `d9d3b0c`), dataset description DOCX, project PPTX (9 slides)
**Audit date:** 2026-12-16
**Audit type:** Read-only. No dataset, pipeline, or repository state was modified.

---

## 1. Bottom line

The repository contains a **technically sound, precisely validated parallel graph-feature extraction engine** and an **honest, well-written research record** of it. It does **not** yet contain the full system the synopsis specifies. Three synopsis-mandated deliverables are absent, and the strongest performance claims are unsupported by cluster evidence.

| Question | Answer |
|---|---|
| Does the code that exists work and produce correct numbers? | **Yes.** Strongest validation evidence in the project. |
| Is the parallel/HPC requirement satisfied? | **Partially.** OpenMP fully measured; MPI + Hybrid verified for correctness on smoke fixtures only; no cluster scaling. |
| Is the GPU requirement satisfied? | **No, by divergence.** A CUDA kernel exists, but it accelerates graph aggregation on the *legacy* pipeline, not batched MLP training/inference as specified. |
| Is the dashboard requirement satisfied? | **No.** No Streamlit, Streamlit-adjacent, or any web-app code in the repository or its history. |
| Is the ML requirement satisfied? | **Partially, on the wrong feature set.** LR/RF/MLP + ablation are implemented and measured — but on a legacy 19-column pipeline, not the current 30-feature pipeline. |
| Can the project be submitted as "complete against synopsis"? | **No.** Submittable as "HPC feature-extraction stage complete, ML training and dashboard assigned downstream" — which is what the handover documentation itself says. |
| Is the documentation truthful? | **Yes, unusually so.** Limitations and blockers are stated rather than hidden. This is the project's strongest asset after its validation evidence. |

---

## 2. Scope divergence is the core finding

The project has, in effect, redefined its own scope. The handover package states its stage as:

> "CPU-Based HPC Graph Construction, Parallel Feature Extraction, Validation & **ML Handover**"
> — `HPC_FINAL_HANDOVER_V2/README.md`

and records ML/DL model training as:

> `"ml_dl_model_training": "NOT_REQUIRED_FOR_CURRENT_SCOPE"`
> — `05_VALIDATION_REPORTS/final_task_status.json`

The synopsis, however, requires end-to-end: LR/RF/MLP training, flow-only/graph-only/combined ablation, GPU-accelerated MLP train/inference, a Streamlit dashboard, and a metric table including FPR, PR-AUC, CPU/GPU utilisation and H2D/D2H transfer.

**This is not a defect in the engineering.** It is a mismatch between what was built and what was promised. Every downstream gap (dashboard, GPU-MLP, metrics table) follows from that single decision. The audit therefore separates the two:

- **Delivered and defensible:** dataset audit, windowing policy, graph construction, 30-feature extraction, sequential/OpenMP/MPI/Hybrid implementations, parity validation, OpenMP scaling study.
- **Promised and absent:** Streamlit dashboard, GPU-accelerated MLP, ML results on the current feature set, cluster-scale MPI/Hybrid performance, GPU utilisation and H2D/D2H metrics.

---

## 3. What is genuinely strong

1. **Validation depth.** Full-data parity across 62,300 windows at `max_abs_float_error = 0.0` (sequential vs 1/2/4/6/8-thread OpenMP), plus an *independent* NetworkX reimplementation agreeing to `7.28e-12` / `5.68e-14` / `5.82e-11`. Cross-implementation agreement at that tolerance is not something that can be faked by a matching bug in the same code path.
2. **Repeat-measured scaling.** 45 runs (3 splits × 5 configurations × 3 repetitions) with medians, min, max, standard deviation, kernel-vs-end-to-end speedup, parallel efficiency, phase breakdown, and peak RSS. Claims are traceable to `benchmark_results.csv` row by row.
3. **Bottleneck honesty.** The report names the actual causes instead of dressing up the numbers: `read_worker_seconds` rising from 1.05 s to 8.23 s on `train` (concurrent `std::ifstream` I/O contention), tail imbalance under `schedule static`, and the external split's negative scaling at 8 threads (2.299 s vs 1.807 s at 6).
4. **Legacy separation.** The project explicitly excludes old 19-column cluster jobs (`191389–191674`) from current claims rather than merging them into a stronger-looking table. `LIMITATIONS.md` §8 and `PARAM_CLUSTER_READINESS.md` both draw this line deliberately.
5. **Leakage control.** Label-derived columns (`n_ddos`, `n_other`, `attack_ratio`, `label_10..label_90`) and raw IPs are stripped from the ML handover; `feature_validation.json` records `leakage_columns_present: []` for all three splits, with zero nulls, NaN, and inf across 62,300 × 30 values.
6. **Numerical rigour in the kernel.** Welford population standard deviation, overflow-checked `uint64_t` accumulators, `long double` accumulation, sparse `std::unordered_map` instead of dense adjacency, backward counters written on `dst→src`. The `FEATURE_EXTRACTION_METHOD.md` formulas match the code.

---

## 4. What is missing or unsupported

| Gap | Evidence | Severity |
|---|---|---|
| Streamlit dashboard | `git grep` for `streamlit`/`dashboard`/`st.` returns nothing across all tracked files and history | P0 |
| GPU-accelerated MLP train/inference | No `torch`/`tensorflow` anywhere; MLP is `sklearn.neural_network.MLPClassifier`; the `.cu` file is `benchmark_graph_gpu.cu` — CUDA graph aggregation | P0 |
| ML training on the 30-feature dataset | `final_task_status.json` marks it out of scope; handover is a data drop for an ML team | P0 |
| Cluster-scale MPI/Hybrid performance | Smoke only (14 real windows / 4 synthetic); all scaling configs `BLOCKED` on `/home` at 100% (1–5 MiB free), `/scratch` not writable | P0 |
| ML-ready dataset itself | `01_ML_READY_DATA/` (62,300 × 30 CSV + Parquet) and both handover ZIPs **deleted** | P1 |
| Upstream pipeline outputs | `DDoS_project_outputs/processed_full/*.parquet` and `data_prepared/` deleted; `prepare_inputs.py` cannot be re-run | P1 |
| CPU/GPU utilisation, H2D/D2H | No measurement anywhere; `PARAM_CLUSTER_READINESS.md` states accelerator metrics "not applicable" for the CPU path | P2 |
| FPR as a reported metric | Confusion-matrix counts exist (`false_positive`, `true_negative`) so FPR is derivable, but it is not a column and not in any results table | P2 |

---

## 5. Two pipelines, one name — the highest misreading risk

This is the single most likely source of a reviewer or examiner drawing a wrong conclusion.

| | **Legacy** | **Current** |
|---|---|---|
| Location | `D:\HPC` root (`build_graph_windows.py`, `hpc_cluster/`) | `final_Project/HPC_MPI_OpenMP/` |
| Input | Raw CIC CSVs parsed directly | `HPCFLOW1` v1 binary, 48 B/record |
| Columns | 19 (3 metadata + 16 graph) | 41 (11 metadata/label + 30 predictors) |
| Windows | 10,355 (5,482 + 4,873) | 4,956 valid of 10,355 (3,176 + 1,780) |
| GPU | `benchmark_graph_gpu.cu` — the only GPU code | none |
| ML results | **all of them** (`cross_capture_results.csv`, `ablation_results.csv`) | none |
| Cluster MPI/Hybrid timings | jobs `191626–191674` | smoke only |

Every ML number in the repository comes from the legacy pipeline. Every HPC validation claim comes from the current pipeline. They are not interchangeable, and the repository contains **no single document that states this in one place**. `LIMITATIONS.md` §8 and `PARAM_CLUSTER_READINESS.md` each say it in their own section, but a reader skimming results will mix them.

---

## 6. Submission readiness

**Readiness score: 6.5 / 10 for what is claimed; 3 / 10 against the synopsis as written.**

- As an **HPC feature-engineering stage** with a companion ML handover: defensible, well-evidenced, close to submission quality.
- As **the project described in the synopsis**: three P0 deliverables are absent and one P0 (cluster scaling) is externally blocked. It cannot be presented as complete.

---

## 7. Required actions before submission (ordered)

1. **Reconcile scope in writing** (1 hour). One page: "Delivered" vs "Deferred to ML team" vs "Blocked by cluster storage", each with the evidence path. This converts three P0 absences from *unexplained gaps* into *declared boundaries*. Highest value per hour of work in the entire audit.
2. **Build the Streamlit dashboard** (1–2 days) against the existing `test.features.csv` schema and the persisted results CSVs. It needs no new modelling. This closes the most visible synopsis gap cheaply.
3. **Run LR/RF/MLP + ablation on the 30-feature dataset** (half a day) — the models and the harness already exist; only the input changes. This aligns the ML results with the HPC results.
4. **Restore or regenerate the ML-ready dataset** (hours, or blocked) — required for any third party to reproduce the handover claim.
5. **Correct the documentation integrity defects** (`FEATURE_SPECIFICATION.md` → deleted `feature_dictionary.csv`; notebook committed in smoke mode; legacy/current labelling).
6. **Attempt cluster storage escalation** (external dependency, not in the project's control). If resolved, run the prepared 19-configuration matrix.

Actions 1–3 and 5 are entirely within the project's control and would move readiness from 3/10 to roughly 7/10 against the synopsis.

---

## 8. Verdict

The engineering is better than the deliverable. A reviewer who reads the code and the validation reports will find careful, correct, honestly-measured work. A reviewer who reads the synopsis and then looks for a dashboard, a GPU-trained model, and cluster scaling plots will find none of them, and will find the ML numbers belong to a different feature set than the HPC numbers.

The gap is **scope and packaging, not competence**. See `13_REMEDIATION_PLAN.md` for the sequence that closes it.
