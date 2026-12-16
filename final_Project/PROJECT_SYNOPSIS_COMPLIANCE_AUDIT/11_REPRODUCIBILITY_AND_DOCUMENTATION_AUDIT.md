# 11 — Reproducibility and Documentation Audit

**Verdict:** Documentation quality is unusually high — limitations are stated rather than hidden, legacy and current pipelines are explicitly separated, and no claim was found to exceed its evidence. Reproducibility is **materially degraded** by deleted artifacts and by a committed notebook whose defaults do not match the reported results.

---

## 1. Documentation inventory

| Location | Files | Quality |
|---|---:|---|
| `HPC_FINAL_HANDOVER_V2/06_DOCUMENTATION/` | 8 | Strong |
| `HPC_MPI_OpenMP/reports/` | 5+ | Strong |
| `hpc_cluster/reports/` | 3 | Mixed (legacy-scoped) |
| Root `README.md` | 1 | Accurate but legacy-centric |
| `02_GRAPH_OUTPUTS/GRAPH_README.md` | 1 | Adequate |
| `03_HPC_BENCHMARKS/benchmark_methodology.md` | 1 | Adequate |

Core documents reviewed: `FINAL_HPC_REPORT.md` (9,019 B), `FEATURE_EXTRACTION_METHOD.md` (4,599 B), `HPC_IMPLEMENTATION.md` (4,341 B), `LIMITATIONS.md` (3,824 B), `PERFORMANCE_ANALYSIS.md` (2,914 B), `PROJECT_OVERVIEW.md` (2,634 B), `REPRODUCIBILITY_GUIDE.md` (1,824 B), `EXPERIMENT_LOG.md` (4,208 B), `PARAM_CLUSTER_READINESS.md` (~large), `GPU_IMPLEMENTATION.md`.

---

## 2. Documentation strengths

### 2.1 Limitations are disclosed, not buried

`LIMITATIONS.md` lists eight substantive limitations. Every one is real and every one would be found by a competent examiner:

1. Extreme flow-level class imbalance (99.84% DDoS), with the consequence stated: "Accuracy alone is misleading."
2. Concentrated laboratory topology (external DDoS from 10 source IPs to 2 destinations), with the consequence stated: "Graph structural features may exploit testbed topology shortcuts."
3. Exporter counter semantics differ between CICFlowMeter and NetFlow.
4. External non-DDoS attack contamination policy, with the key admission: external `label=0` windows are "non-DDoS under the windowing policy, **not guaranteed 100% pure benign**."
5. Capture-day separation with differing attack subsets per day.
6. Label-derived leakage risk, and that it was mitigated.
7. PARAM Rudra storage and CPU allocation blockers, with exact figures.
8. Smoke tests vs full-data benchmarks, and legacy separation.

Item 4 is the most impressive, because it is a limitation of the *label definition itself* that weakens the project's own external-validation claim. It is stated voluntarily.

### 2.2 No overclaiming found

Systematic check of every quantitative claim against its source:

| Claim | Source | Match |
|---|---|---|
| "2.22× speedup, train, 8T" | `benchmark_summary.csv` | ✅ exact |
| "3.40× E2E, external, 6T" | `benchmark_summary.csv` | ✅ exact |
| "62,300 valid windows" | `dataset_validation.json` | ✅ exact |
| "89,431,605 cleaned flows" | `dataset_audit.json` | ✅ exact |
| "44/44 checks passed" | `dataset_audit.json` | ✅ exact |
| "0.0 float error" | parity JSONs | ✅ exact |
| "max abs err 7.28e-12 / 5.69e-14 / 5.82e-11" | `independent_networkx_validation.json` | ✅ (one 5.68 vs 5.69 rounding in a secondary doc) |
| "1.077× GPU" | `GPU_IMPLEMENTATION.md` | ✅ exact |

The one tiny discrepancy — `5.68e-14` (JSON) vs `5.69e-14` (one markdown file) — is a transcription rounding, not a misrepresentation. Worth fixing for tidiness.

### 2.3 The legacy exclusion is explicit and repeated

`LIMITATIONS.md` §8:

> "Legacy raw-CSV 19-column jobs (`191389–191674`) are a separate, incompatible pipeline and are strictly excluded from current-pipeline validation and performance claims."

`PARAM_CLUSTER_READINESS.md`:

> "Their performance numbers must not be mixed into plots or speedup tables for this 30-feature project."

`benchmark_methodology.md` reinforces it. A project that had something to hide would not be this emphatic about excluding its own best-looking cluster numbers.

### 2.4 Environment verification is concrete

Not "we used a cluster" but: `paramrudra.cdacdelhi.in`, `rdcn20`, 2× Xeon Gold 6240R, 24 cores/socket, 1 thread/core, 192,032 MB, GCC 12.3.0, Open MPI 4.1.5, Slurm 23.11.5, account `cdacd`, QOS `chuk_delhi`, `MaxTRESPerJob=cpu=10`, 12h wall. Node topology was verified rather than assumed, including the physical-core-per-socket count — which matters because SMT oversubscription is the stated cause of the 8-thread regression.

---

## 3. Reproducibility defects

### 3.1 Committed notebook defaults to smoke mode (P1)

```python
MAX_ROWS_PER_FILE = 300_000
RUN_TAG = "fast"
```

All reported results come from `processed_full`. A reader who runs the committed notebook gets a drastically smaller dataset — roughly 300k rows per file rather than the full 89M cleaned flows — and will wonder why their numbers disagree with every table in the repository.

The full-data path exists and is documented in `FINAL_HPC_REPORT.md`. It is simply not the default. **Fix:** change the default to match the reported configuration, or add an explicit guard that requires `RUN_TAG` to be set, plus a README note stating which tag produced the reported results.

Severity is P1 rather than P0 because the correct path is documented and reachable; it is a defaulting problem, not a missing capability.

### 3.2 ML-ready dataset deleted (P1)

`HPC_FINAL_HANDOVER_V2/01_ML_READY_DATA/` is referenced by the handover README as the primary deliverable:

> "Validated ML-ready datasets (`train_features`, `test_features`, `external_features` in CSV and Zstd Parquet), pre-sliced flow/graph ablation variants, `feature_dictionary.csv`, `feature_groups.json`, `ml_input_schema.json`, `label_mapping.json`, `dataset_summary.csv`, `feature_ranges.csv`, and `ML_TEAM_README.md`."

Directory is absent. Nine links in the README resolve to nothing. The `.gitignore` excludes large handover data, so this content was never tracked.

Consequence: the project's stated primary output cannot be inspected by anyone cloning the repository. `checksum_manifest.sha256` survives, which allows a *future* verification if the files are ever restored, but not a present one.

**Fix:** regenerate from `train_features.csv` if the pipeline outputs survive anywhere, or regenerate the whole chain from raw CSVs (hours), or replace the README links with a clearly labelled "regenerate with `build_v2_ml_and_qa.py`" instruction.

### 3.3 Upstream pipeline cannot be re-run (P1)

`python/prepare_inputs.py` requires `dataset_root/flows/*.parquet`. That directory was deleted along with `DDoS_project_outputs/processed_full/`.

Consequence: the `HPCFLOW1` binaries cannot be rebuilt without first re-running the notebook over raw CSVs. That is a multi-hour operation requiring the 2.33 GB + 919 MB source zips that are present locally but untracked.

**Fix:** none required if the binaries are archived; otherwise document the exact regeneration sequence and time cost.

### 3.4 Broken documentation reference (P2)

`FEATURE_SPECIFICATION.md` points to:

```
HPC_FINAL_HANDOVER/01_ML_READY_DATA/feature_dictionary.csv
```

Two problems: the directory is deleted, and the path names `HPC_FINAL_HANDOVER` (V1) rather than `HPC_FINAL_HANDOVER_V2`. So the reference is stale *and* broken.

**Fix:** point to `FEATURE_EXTRACTION_METHOD.md` (which contains the formulas inline and is present) or embed the dictionary.

### 3.5 No persisted models (P2)

No `.pkl` / `.joblib` / `.onnx` / `.pt` / `.h5` in the tree. Reproducing a prediction requires retraining. Blocks a live dashboard prediction panel. **Fix:** one line of `joblib.dump`.

### 3.6 Legacy/current ambiguity has no single source of truth (P1)

The separation is stated in `LIMITATIONS.md` §8 and `PARAM_CLUSTER_READINESS.md`, both buried in document bodies. The root `README.md` describes the legacy pipeline in its "Reproduce" section and the current pipeline under "HPC / final pipeline" without ever stating that the two produce **different features from different code and cannot be compared**.

A reader who follows the root README's `evaluate_models.py` instructions will produce legacy 19-column results and reasonably believe they have reproduced the project's ML numbers — which are, in fact, legacy numbers, so they will succeed while learning nothing about the 30-feature pipeline.

**Fix:** one paragraph in root `README.md` at the top, before any reproduce instructions. See `13_REMEDIATION_PLAN.md` item 1.

### 3.7 Missing intermediate state (P2)

`results_full/`, `logs/`, `processed_fast/`, `data_prepared/` are absent. Any parity JSON referencing these paths resolves to nothing locally. The claims in those JSONs remain valid (they record the result of a comparison that ran), but they cannot be independently re-executed against the original files.

### 3.8 `ENVIRONMENT_VERIFICATION.md` hazard (P3, already mitigated)

`hpc_cluster/ENVIRONMENT_VERIFICATION.md` records other DDoS programs on the same cluster. `PARAM_CLUSTER_READINESS.md` explicitly warns:

> "records other DDoS programs and must not be used as evidence that this processed-Parquet MPI/hybrid implementation ran successfully."

The warning is correct and should be preserved. Without it, that file is an accidental misrepresentation vector.

---

## 4. Reproducibility scorecard

| Step | Reproducible? | Blocker |
|---|---|---|
| Clone repository | ✅ | — |
| Read synopsis / requirements | ✅ | Recovered from git history |
| Install dependencies | ✅ | `requirements.txt` adequate for legacy path |
| Obtain raw dataset | ⚠️ | Present locally, untracked, 3.2 GB |
| Run notebook to full data | ⚠️ | Defaults to smoke mode |
| Build `HPCFLOW1` binaries | ❌ | `prepare_inputs.py` needs deleted Parquet |
| Compile C++ pipeline | ✅ | Documented, `build_local.ps1` |
| Reproduce OpenMP benchmarks | ❌ | Needs rebuilt binaries |
| Reproduce ML results | ✅ | `derived/graph_windows.csv` tracked, 10,355 rows |
| Reproduce GPU result | ❌ | Legacy subset data + cluster GPU node |
| Reproduce cluster smoke | ❌ | Needs Rudra access + storage |
| Reproduce cluster scaling | ❌ | Blocked externally |
| Inspect ML handover | ❌ | Deleted |

**Five of thirteen steps fully reproducible. Two more conditional on notebook defaults.**

Given that the repository is public and the stated purpose is a handover, this is the most consequential non-P0 defect. The fix for the two cheapest items (§3.1, §3.5) takes under an hour and moves the count to seven.

---

## 5. Documentation quality assessment

| Dimension | Rating | Note |
|---|---|---|
| Accuracy | **High** | Spot-checked claims all matched sources |
| Completeness of limitations | **High** | 8 real limitations, voluntarily stated |
| Legacy/current separation | **High in documents, absent at entry point** | Structural placement problem |
| Formula documentation | **High** | Matches code; independently verified |
| Reproducibility instructions | **Medium** | Present but defaults wrong, paths broken |
| Link integrity | **Low** | Multiple dead references after deletion |
| Overclaiming | **None found** | Notable |
| Failure documentation | **High** | Six cluster failures documented with causes |

---

## 6. Summary

The documentation is the project's second-strongest asset after its validation. It tells the truth about what was done and what was not, including three admissions that weaken its own case (external label purity, threshold instability, RF ablation null result).

What it lacks is **structural clarity at the entry point** and **artifact completeness**. Both are fixable in days, and neither requires the cluster, the GPU, or any new science.
