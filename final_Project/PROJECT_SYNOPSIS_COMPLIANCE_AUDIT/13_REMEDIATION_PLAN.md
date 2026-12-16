# 13 — Remediation Plan

**Objective:** Move the project from *"HPC feature-extraction stage complete, three synopsis deliverables missing"* to *"submittable against the synopsis, with declared and defensible boundaries."*

All effort estimates assume one competent developer with the existing codebase and local data. Nothing here requires the cluster except where stated.

---

## Phase 0 — Reconcile scope in writing (2 hours, highest value per hour)

**Why first:** Three of the four P0 findings are absences. An absence explained is a boundary; an absence unexplained is a failure. This phase costs two hours and converts the project's biggest weakness into a stated limitation.

### Deliverable: `SCOPE_RECONCILIATION.md` (one page)

| Status | Item | Evidence |
|---|---|---|
| **Delivered** | Dataset audit (89.4M flows, 44/44 checks) | `dataset_audit.json` |
| **Delivered** | Windowing policy + label rule + sensitivity sweep | notebook, `FINAL_HPC_REPORT.md` §2 |
| **Delivered** | 30-feature extraction (12 flow + 18 graph) | `feature_validation.json` |
| **Delivered** | Sequential, OpenMP, MPI, hybrid implementations | `src/`, parity JSONs |
| **Delivered** | Validation: unit tests, NetworkX, 0.0 full-data parity, cluster smoke | `05_VALIDATION_REPORTS/` |
| **Delivered** | OpenMP scaling study (45 runs) | `benchmark_summary.csv` |
| **Delivered** | ML baselines + 3-way ablation (legacy feature set) | `derived/*_results.csv` |
| **Delivered** | GPU graph-aggregation prototype (1.077×) | `GPU_IMPLEMENTATION.md` |
| **Deferred** | ML training on the 30-feature set | assigned to ML team |
| **Deferred** | Streamlit dashboard | not started |
| **Deferred** | GPU MLP train/inference | not started |
| **Blocked** | Cluster MPI/hybrid scaling | `/home` 100%, `/scratch` unwritable |

**Acceptance:** a reader can determine, in under two minutes, exactly what is and is not in the project and why.

---

## Phase 1 — Close the three achievable P0s (2 days)

None of these requires the cluster, new data, or new science.

### 1.1 Align ML with the validated feature set (half day)

- Point `evaluate_models.py` and `evaluate_ablation.py` at `train_features.csv` / `test_features.csv` instead of `derived/graph_windows.csv`.
- Rerun both directions and both ablations.
- Add `fpr` as a computed column (`FP / (FP + TN)`).
- Add `joblib.dump(model, f"models/{name}_{direction}.pkl")` at the end of each fit.

**Expected outcome:** ML results that describe the same 30 features the HPC pipeline validates. May differ materially from the legacy numbers — the legacy pipeline had 16 graph features and no flow features in the combined set's ablation slice. Report whatever comes out.

**Risk:** if `train_features.csv` no longer exists (I05), this phase depends on Phase 2. Check first.

**Acceptance:** `derived/` contains results produced from the 30-feature data, with FPR and persisted models.

### 1.2 Build the Streamlit dashboard (1.5 days)

Five panels, all fed by existing files:

| Panel | Source | Widgets |
|---|---|---|
| Traffic statistics | `dataset_validation.json` | Metric cards (windows, flows, label split), bar chart per split |
| Graph characteristics | `graph_statistics/...by_split_label.csv` | Feature selector, distribution plot, per-split comparison |
| Metrics | `cross_capture_results.csv`, `ablation_results.csv` | Table, metric selector, grouped bar chart |
| Predictions | `*_predictions.csv` + persisted models | Confusion matrix heatmap, threshold slider, live scoring |
| Execution time | `benchmark_summary.csv` | Speedup line, efficiency bars, phase breakdown stacked bar |

**Acceptance:** `streamlit run dashboard/app.py` launches and all five panels render from local data with no network calls.

### 1.3 GPU MLP on the 30-feature set (3 days)

This is the only P0 that requires real implementation work, and it is the one the audit found to be **misdiagnosed as blocked**.

The 30-feature ML-ready dataset is 62,300 × 30 float32 ≈ **7.5 MB**. The 10 MiB transfer budget already succeeded once. The storage blocker that prevents 4.35 GB graph benchmarking **does not apply** to this.

| Step | Effort |
|---|---|
| `torch` MLP (30 → 64 → 32 → 2), with `sklearn` parity check on CPU | 1 day |
| Batching, pinned memory, `non_blocking=True` | 0.5 day |
| `torch.cuda.Event` timing for H2D, kernel, D2H | 0.5 day |
| `nvidia-smi dmon` or DCGM sampling for utilisation | 0.5 day |
| Run on Rudra `gpu` partition (2 nodes available) | 0.5 day |

**Acceptance:** GPU vs CPU train and inference times, H2D/D2H breakdown, GPU utilisation percentage, and a speedup figure on the validated feature set. The result may again be modest — 62,300 × 30 is a tiny MLP problem and the GPU may not win. Report it accurately either way; a 0.9× is a finding, not a failure.

---

## Phase 2 — Restore artifact integrity (half day, or blocked)

### 2.1 ML-ready dataset

Check in order:
1. Does `train_features.csv` exist anywhere on disk, outside git?
2. Does `build_v2_ml_and_qa.py` still run given the C++ outputs?
3. If neither: regenerate the full chain from raw CSVs (hours, needs the 2.33 GB + 919 MB zips present locally).

If restoration proves impossible, replace the nine broken README links with a regeneration section stating exactly what the files were and how to rebuild them. A broken promise documented is recoverable; a broken promise presented as delivered is not.

### 2.2 Notebook defaults

Change `MAX_ROWS_PER_FILE` and `RUN_TAG` so a fresh run reproduces the reported configuration, or add an explicit assertion requiring the caller to choose. Add a README line: "reported results were produced with `RUN_TAG=full`, `MAX_ROWS_PER_FILE=None`."

### 2.3 Fix documentation references

- `FEATURE_SPECIFICATION.md`: repoint to `FEATURE_EXTRACTION_METHOD.md`.
- `FINAL_HPC_REPORT.md`: `5.69e-14` → `5.68e-14`.
- `hpc_cluster/ENVIRONMENT_VERIFICATION.md`: add an inline warning header or rename with `_LEGACY`.

---

## Phase 3 — Structural clarity (2 hours)

### 3.1 Two-pipeline warning at the top of `README.md`

Place before any reproduce instructions:

> **Two pipelines exist in this repository.**
> The **legacy** pipeline (`build_graph_windows.py`, `hpc_cluster/`) produces 19 columns and is the source of all ML results, the GPU result, and the 2025 cluster timings.
> The **current** pipeline (`final_Project/HPC_MPI_OpenMP/`) produces 41 columns (30 predictors) and is the source of all HPC validation and OpenMP scaling results.
> They use different feature definitions and are not comparable. Numbers must not be mixed between them.

This single paragraph resolves I08, the highest-probability misreading risk in the project.

### 3.2 Results index

One table in `README.md` mapping each headline number to its source file and its pipeline. Twelve rows, ten minutes.

---

## Phase 4 — Cluster scaling (external, unbounded)

**Blocked.** Requires one of:

| Path | Owner | Probability |
|---|---|---|
| Admin grants writable `/scratch` | Rudra admin | Medium |
| Admin restores `/home` capacity | Rudra admin | Medium |
| Admin grants quota increase | Rudra admin | Medium |
| Reduce the payload to fit 1–5 MiB | Project | **Not feasible** — even the 18.9 MB representative subset failed |

If unblocked: run the prepared 19-configuration matrix, 3 repetitions each, using `slurm/run_scaling.slurm`. Compare every output against its sequential reference with `compare_feature_outputs.py`. Summarise with `summarize_cluster_benchmarks.py`.

If never unblocked: the submission must state that MPI and hybrid are **correctness-verified, performance-unmeasured**, with the storage evidence attached. The project already documents this properly; Phase 0 makes it presentable.

---

## Phase 5 — Optional research strengthening (2 days, not required)

These improve the research contribution but are not needed for compliance.

| Item | Value | Effort |
|---|---|---|
| Probability calibration (`CalibratedClassifierCV`) | Would test whether threshold instability is a calibration artefact, and might turn a negative result into a positive one | 0.5 day |
| Single-pass read optimisation for OpenMP | Would raise train's Amdahl ceiling from 2.69× toward ~5× by removing the 27% non-parallelising I/O term | 1 day |
| Extend NetworkX validation to all train+test windows | Converts sampled correctness into exhaustive correctness | 4 hours |
| Per-attack-type breakdown on external split | Tests whether graph features transfer across attack families | 0.5 day |

The single-pass read optimisation is the most interesting of these: the audit's phase decomposition shows `read` achieving **1.02× speedup** at 8 threads, which is the binding constraint on the whole parallel result. Fixing it is a genuine HPC contribution, not a compliance exercise.

---

## Sequencing and dependency graph

```
Phase 0 (scope doc) ──────────────────────────► submission-ready narrative
   │
   ├─► Phase 1.1 (ML on 30 features) ──┐
   │        │                          │
   │        └─► Phase 1.2 (dashboard) ─┤
   │                                   ├─► Phase 3 (README clarity)
   ├─► Phase 1.3 (GPU MLP) ────────────┘
   │
   └─► Phase 2 (artifact restore) ── blocks 1.1 if data missing
                │
                └─► Phase 4 (cluster) ── external, unbounded
```

**Critical path:** Phase 2 must be resolved (or accepted) before Phase 1.1, because Phase 1.1 needs the 30-feature data.

---

## Effort summary

| Phase | Effort | Dependency | Closes |
|---|---:|---|---|
| 0 Scope doc | 2 h | none | I08 partially, narrative |
| 1.1 ML on 30 features | 0.5 d | Phase 2 | I03, I12, I15, I18 |
| 1.2 Dashboard | 1.5 d | 1.1 (for live panel) | I01 |
| 1.3 GPU MLP | 3 d | Phase 2 | I02, I13, I14 |
| 2 Artifact restore | 0.5 d | local data | I05, I06, I07, I17, I22, I24 |
| 3 README clarity | 2 h | none | I08, I23 |
| 4 Cluster scaling | unbounded | **external** | I04, I09, I10 |
| **Total controllable** | **~5.5 days** | | **13 of 26 issues** |

---

## Projected readiness after each phase

| State | Score vs synopsis | Rationale |
|---|---:|---|
| Current | **3 / 10** | Three P0 absences, one P0 blocked |
| After Phase 0 | 4 / 10 | Absences explained but not closed |
| After Phases 0+2+3 | 5 / 10 | Artifacts and narrative integrity restored |
| After Phases 0–3 | **8 / 10** | Only cluster scaling remains open, and it is externally blocked |
| After Phases 0–4 | 9.5 / 10 | Full compliance |

**Five and a half days of controllable work moves the project from 3/10 to 8/10.** That is the entire argument of this remediation plan.
