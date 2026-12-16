# 08 — Dashboard and Visualisation Audit

**Verdict:** The Streamlit dashboard — an explicit, itemised synopsis deliverable with five named panels — is **entirely absent**. Zero code, zero stub, zero dependency. Every one of the five panels is `NOT IMPLEMENTED`.

The mitigating fact is that **the complete data layer the dashboard would consume already exists and is validated.** This is not a "we couldn't build it" situation; it is a "we didn't build it" situation, and it is the cheapest P0 in the audit to close.

---

## 1. What the synopsis requires

Five named panels:

| # | Panel | Purpose per synopsis |
|---|---|---|
| D1 | Traffic statistics | Flow/window volume, protocol and traffic distribution |
| D2 | Graph characteristics | Nodes, edges, degrees, density, entropy per window |
| D3 | Predictions | Model output per window / per capture |
| D4 | Metrics | Accuracy, precision, recall, F1, FPR, PR-AUC |
| D5 | Execution-time comparison | Sequential vs OpenMP vs MPI vs GPU timings |

---

## 2. What exists

### 2.1 Code search

Repository-wide search across all tracked files and all history for:

- `streamlit`
- `import st`
- `st.sidebar`, `st.metric`, `st.plotly_chart`, `st.dataframe`
- `dash`, `plotly-dash`
- `gradio`, `panel`, `bokeh`
- `.streamlit/config.toml`, `pages/`, `app.py`

**Result: zero matches.** No dashboard of any kind exists. This is not a partial implementation that was descoped mid-way; there is no trace that the work was started.

### 2.2 Dependencies

`requirements.txt` (repository root): `pandas`, `numpy`, `scikit-learn`.

`final_Project/HPC_MPI_OpenMP/` requirements: also lacks `streamlit`.

Confirmed absent: `streamlit`, `plotly`, `altair`, `dash`, `bokeh`, `gradio`.

---

## 3. The data layer is complete and ready

This is the important finding. Build the dashboard and every panel has a verified data source waiting:

| Panel | Available source | Content |
|---|---|---|
| **D1 Traffic statistics** | `05_VALIDATION_REPORTS/dataset_validation.json`<br>`02_GRAPH_OUTPUTS/graph_statistics/graph_feature_statistics_by_split_label.csv` | Per-split window counts, valid/invalid, label distribution, flow counts, 18 graph features × mean/std/min/p25/median/p75/p95/max for each split × label group |
| **D2 Graph characteristics** | same CSV + `02_GRAPH_OUTPUTS/representative_graphs_manifest.json` + 6 PDF figures + 12 node/edge CSVs | Full distributional statistics, representative graphs per split and class, anonymised complete weighted edge lists |
| **D3 Predictions** | `derived/cross_capture_results.csv`<br>`derived/ablation_results.csv`<br>`derived/*_predictions.csv` | Per-model per-direction outcomes; prediction files exist but models themselves are not persisted (see §5) |
| **D4 Metrics** | same two CSVs — 11 metric columns each | Acc, balanced acc, precision, recall, F1, specificity, ROC-AUC, PR-AUC (`average_precision`), MCC, plus confusion matrix components → FPR derivable |
| **D5 Execution-time comparison** | `03_HPC_BENCHMARKS/benchmark_summary.csv` (45 rows)<br>`03_HPC_BENCHMARKS/performance_plots/` (12 files) | Median/min/max/stdev wall time, E2E and kernel speedup, efficiency, throughput, RSS, phase breakdown — across 3 splits × 5 configurations × 3 reps |

**Concretely:** a working dashboard needs eight CSV/JSON reads, roughly five Streamlit widgets, and zero new measurement. The measured content already spans 62,300 windows, 30 features, 3 splits, 45 benchmark runs, and 24 model/direction/ablation combinations.

---

## 4. Visualisation that *does* exist

The project has substantial static visualisation — just no interactive dashboard.

### 4.1 Representative graphs

`02_GRAPH_OUTPUTS/`:

| Artifact | Count | Notes |
|---|---:|---|
| Benign graph PDFs | 3 | train, test, external |
| DDoS graph PDFs | 3 | train, test, external |
| Node CSVs | 6 | one per split × label |
| Edge CSVs (weighted) | 6 | one per split × label |
| Manifest | 1 | `representative_graphs_manifest.json`, 5,112 B |
| Graph statistics | 2 | CSV + JSON, 18 features × 3 splits × 2 groups |

The edge CSVs are complete and **anonymised** — real topology is preserved without exposing the actual IP addresses, which is the right call for a dataset with only 10 attacking source IPs. `FINAL_HPC_REPORT.md` confirms the node/edge/packet/byte totals **reconcile with the validated sequential feature rows**, meaning the pictures are consistent with the numbers rather than decorative.

### 4.2 Performance plots

`03_HPC_BENCHMARKS/performance_plots/` — 12 files (6 metrics × PNG + PDF):

| Plot | Basis |
|---|---|
| `local_execution_time` | measured wall times |
| `local_speedup` | measured vs ideal |
| `local_parallel_efficiency` | measured |
| `local_throughput` | measured flows/s and windows/s |
| `local_memory_usage` | measured peak RSS |
| `local_phase_breakdown` | measured read/graph/feature/write phases |

**Every plot is generated exclusively from measured data.** `PARAM_CLUSTER_READINESS.md` is explicit about the constraint: "It emits only measured PNG/PDF plots." There are no idealised or illustrative curves. Given how often research figures contain unlabelled or fabricated lines, this is worth noting.

---

## 5. What blocks a real prediction panel

Panel D3 is the only one with a genuine technical obstacle, and it is small:

**No trained model is persisted anywhere.** The repository contains no `.pkl`, `.joblib`, `.onnx`, `.pt`, or `.h5` file. `evaluate_models.py` trains, evaluates, writes predictions, and discards the estimator.

Consequences:

1. A prediction panel can display the *precomputed* predictions in `derived/*_predictions.csv` — this works today.
2. A prediction panel **cannot** score a newly uploaded window, because there is no model to load.

**Fix:** add `joblib.dump(model, ...)` at the end of `evaluate_models.py`. One line. It converts D3 from "display historical predictions" to "score live input," which is what a dashboard panel is normally expected to do.

---

## 6. Implementation estimate

| Task | Effort | Blocker |
|---|---:|---|
| `streamlit` + `plotly` dependencies | 10 min | none |
| D1 traffic statistics panel | 2 h | none |
| D2 graph characteristics panel | 3 h | none |
| D4 metrics panel | 2 h | none |
| D5 execution-time panel | 2 h | none |
| D3 predictions panel (historical only) | 2 h | none |
| Persist models (`joblib.dump`) | 10 min | none |
| D3 predictions panel (live scoring) | 3 h | needs §5 fix |
| **Total** | **~1.5 days** | **none** |

No blocked dependency, no cluster access needed, no new measurement. The dataset is 62,300 × 30 floats; the results are CSV; the plots are already generated. Everything required is on local disk.

---

## 7. Why this gap is P0 despite being easy

Severity is not effort. It is impact on the submission claim.

1. The synopsis names the dashboard as a deliverable with five itemised panels. It is the **most visible** thing an examiner will look for, because it is the only interactive component.
2. Its absence is **immediately observable** — a demo either opens a dashboard or it does not. Unlike a missing GPU kernel or an unrun MPI benchmark, there is no way to explain it away as an internal detail.
3. It is **entirely within the project's control**. The cluster storage blocker does not apply. The ML feature-set mismatch does not apply. The data is local and validated.

Three P0s share this profile — the dashboard, the GPU MLP, and aligning ML with the 30 features — and all three are ~1–3 days each with no external dependency. Together they address the majority of the synopsis gap.

---

## 8. Summary

| Panel | Status | Data ready | Code | Effort to close |
|---|---|---|---|---|
| D1 Traffic statistics | NOT IMPLEMENTED | ✅ | ❌ | 2 h |
| D2 Graph characteristics | NOT IMPLEMENTED | ✅ | ❌ | 3 h |
| D3 Predictions | NOT IMPLEMENTED | ✅ (historical) | ❌ | 2–5 h |
| D4 Metrics | NOT IMPLEMENTED | ✅ | ❌ | 2 h |
| D5 Execution time | NOT IMPLEMENTED | ✅ | ❌ | 2 h |

| Static visualisation | Status |
|---|---|
| Representative graph figures + data | ✅ 6 PDFs, 12 CSVs, reconcilable |
| Performance plots | ✅ 12 files, measured-only |
| Graph statistics tables | ✅ 18 features × 3 splits × 2 groups |
