# 04 — Dataset and Preprocessing Audit

**Scope:** CIC-DDoS2019 (primary), NF-CSE-CIC-IDS2018-v3 (external validation), the windowing policy, the `HPCFLOW1` binary handoff format, and the integrity of the audit evidence itself.

**Verdict:** The dataset and preprocessing stage is the best-evidenced part of the project. Every number in the synopsis pipeline can be traced to a recorded check. Two artifacts required to *re-derive* those numbers have been deleted, which limits re-verification but does not invalidate what was measured.

---

## 1. Source data inventory

| Property | Value | Source |
|---|---|---|
| Flow files audited | 19 Parquet | `dataset_audit.json` |
| Cleaned flow rows | 89,431,605 | `dataset_audit.json: flow_rows_total` |
| Bytes scanned | 1,231,189,827 | `dataset_audit.json: flow_bytes_total` |
| Integrity checks | 44 / 44 passed | `dataset_audit.json: all_checks_passed` |
| Partitioned binaries | 4,292,717,136 bytes total | `FINAL_HPC_REPORT.md` §2 |

The 44-check audit covers row counts, schema conformity, duplicate detection, timestamp monotonicity, null handling, label consistency, and per-file reconciliation. `all_checks_passed: true` is asserted, and the individual findings are enumerated rather than summarised away — including one issue the audit raises against its own pipeline (see §5).

---

## 2. Per-split reconciliation

### 2.1 Train — `01-12` (capture `CIC-DDoS2019-2018-12-01`), 11 files

| Stage | Value |
|---|---:|
| Cleaned flows | 50,063,112 |
| Unique 5 s windows | 5,482 |
| Merged (collapsed) windows | 10 |
| Valid windows | **3,176** |
| Invalid (<10 flows) | 2,306 |
| Benign / DDoS | 896 / 2,280 |
| DDoS share of valid windows | 71.79% |
| Eligible flows in valid windows | 50,053,230 |
| Flows lost to invalid windows | 9,882 |

### 2.2 Test — `03-11` (capture `CIC-DDoS2019-2018-11-03`), 7 files

| Stage | Value |
|---|---:|
| Cleaned flows | 19,881,726 |
| Duplicates removed | 482,799 (from `Syn.csv`) |
| Unique 5 s windows | 4,873 |
| Merged windows | 6 |
| Valid windows | **1,780** |
| Invalid | 3,093 |
| Benign / DDoS | 904 / 876 |
| DDoS share | 49.21% |
| Eligible flows | 19,871,248 |

### 2.3 External — `NF-CICIDS2018-v3`

| Stage | Value |
|---|---:|
| Original flows | 20,115,529 |
| Duplicates removed | 628,762 |
| Cleaned flows | 19,486,767 |
| Unique 5 s windows | 72,170 |
| Valid windows | **57,344** |
| Invalid (≥15 flow / >5% other-attack) | 14,826 |
| Non-DDoS / DDoS | 56,070 / 1,274 |
| DDoS share | 2.22% |
| Eligible flows | 16,688,023 |

**Totals:** 89,431,605 flows audited, 62,300 valid windows across three splits, zero `window_uid` overlap in any pair.

---

## 3. Label and windowing policy

Three conditions define a usable window, applied in this order:

1. **Flow floor** — `flow_count ≥ 10`. Removes windows too sparse for a graph or for stable statistics (2,306 train / 3,093 test / part of 14,826 external).
2. **Contamination ceiling** — `other_attack_ratio ≤ 0.05`. Removes external windows dominated by DoS/BruteForce/Bot/Infiltration/Web attacks that are neither benign nor DDoS. This is an external-only concern; CIC-DDoS2019 has no such third class.
3. **Binary label** — `label = 1` if `ddos_flow_count / flow_count ≥ 0.50`, else `0`.

The 0.50 threshold is **documented, not discovered**: it appears in the notebook as `ATTACK_RATIO_THR = 0.5`, in `FINAL_HPC_REPORT.md` §2, and in `FEATURE_EXTRACTION_METHOD.md`. A sensitivity sweep at 0.1/0.3/0.5/0.7/0.9 was also computed, which is not required by the synopsis and which a reader can use to test how much the conclusion depends on the threshold.

### 3.1 Honest weakness in the label policy

The external split's 56,070 `label=0` windows are **"less than 50% DDoS and at most 5% other attacks"** — not guaranteed benign. `LIMITATIONS.md` §4 states this explicitly: they are "non-DDoS under the windowing policy, not guaranteed 100% pure benign." That distinction matters because it inflates apparent benign-class size in the external set and will depress any precision measurement on that set. The project says so before anyone else can.

---

## 4. Class imbalance, quantified

Two different imbalances are in play and both are real:

| Level | DDoS share | Consequence |
|---|---:|---|
| Raw flow level (CIC-DDoS2019) | 99.84% (69,835,414 / 69,944,838) | Flow-level accuracy is meaningless |
| Train windows | 71.79% (2,280 / 3,176) | Window-level accuracy is only mildly informative |
| Test windows | 49.21% (876 / 1,780) | Near-balanced, favourable |
| External windows | 2.22% (1,274 / 57,344) | **Severe inverse imbalance** |

The external set inverts the imbalance, which is why the project leans on PR-AUC, F1, and balanced accuracy rather than accuracy. `LIMITATIONS.md` §1 names this. This is the correct methodological response.

---

## 5. Findings recorded by the audit itself

The dataset audit does not merely report success. It records two findings against its own pipeline, both worth carrying forward:

**Finding 1 — repeated window IDs across per-file rows.** Windows spanning a file boundary can appear as separate rows in per-file processing. Severity is recorded as `correction_required_in_new_pipeline`. This is a genuine correctness risk for any per-file-parallel aggregation strategy: if two files are processed independently and each emits the same `window_uid`, downstream consumers must merge rather than concatenate. The observed merged-window counts (train 10, test 6) are small but non-zero, confirming the condition occurs in practice.

**Finding 2 — far-timestamp external rows.** `report_far_timestamp_rows = 14,756,848` for the external dataset, with `drop_far_timestamps_setting_from_notebook = false`. These rows are **retained, not silently dropped**. Retention is defensible (dropping 76% of the external data would be worse), but the consequence is that the external split contains rows whose timestamps are far from the capture window, and any temporal reasoning about that split must account for it. It is disclosed rather than hidden — the correct choice.

---

## 6. `HPCFLOW1` binary handoff format

The interface between preprocessing and the HPC engine is a custom binary format, and it is correctly specified and statically asserted:

| Property | Value |
|---|---|
| Magic / version | `HPCFLOW1` v1 |
| Header | 32 bytes, `<8sIIQ8s` |
| Record | 48 bytes, little-endian |
| Fields | `src` (8 B), `dst` (8 B), `fpk` (4 B), `bpk` (4 B), `fby` (8 B), `bby` (8 B), `duration_s` (8 B) |
| Assertion | `static_assert` on record size in `graph_processor.cpp` |
| Labels/metadata | Kept strictly outside the binary, in `*.windows.csv` manifests |
| Total size | 4,292,717,136 bytes for all three splits |

Separating labels from the flow payload is the right call: it makes label leakage into the feature kernel structurally impossible, and it keeps the binary dense and streamable. The 48-byte alignment is also deliberate — it allows fixed-stride reads with no per-record parse.

**Verification note:** the 38-column window manifest and the 41-column feature output are different artifacts, not a discrepancy. Manifests carry window metadata; feature outputs carry 11 metadata/label columns plus 30 predictors.

---

## 7. Deleted artifacts and their effect on re-verification

| Missing path | What it was | Effect |
|---|---|---|
| `DDoS_project_outputs/processed_full/*.parquet` | Notebook output: windowed flow tables for all 3 splits | `prepare_inputs.py` cannot be re-run; binaries must be regenerated from raw CSVs |
| `HPC_FINAL_HANDOVER_V2/01_ML_READY_DATA/` | 62,300 × 30 ML dataset, CSV + Parquet, plus `feature_dictionary.csv`, `ml_input_schema.json`, `feature_groups.json` | The handover deliverable itself cannot be inspected; README links are broken |
| `HPC_FINAL_HANDOVER_V2.zip`, `HPC_FINAL_HANDOVER.zip` | Packaged handovers | No packaged artifact to verify against |
| `processed_fast/`, `data_prepared/`, `results_full/`, `logs/` | Intermediate pipeline state | No intermediate to resume from |
| `HPC_MPI_OpenMP/results_cluster_smoke/` (partial) | Some parity outputs | Parity JSONs reference paths that no longer resolve locally |

**What survives:** `dataset_audit.json`, `dataset_validation.json`, `feature_validation.json`, `checksum_manifest.sha256`, all parity JSONs, all benchmark CSVs, all reports, all plots, the C++ sources and tests. That is enough to verify *that* the numbers were produced correctly. It is not enough to *reproduce* the numbers without a multi-hour regeneration from raw CSVs.

**Assessment:** This is a P1 packaging defect, not a P1 evidence defect. The distinction matters and should be stated that way in any submission.

---

## 8. Storage blocker interaction

The full-data binaries total 4.35 GB across the three splits (4,292,717,136 bytes). PARAM Rudra's shared `/home` is at 100% capacity with 1–5 MiB free and `/scratch` is not user-writable. The project responded by:

1. Building a 10 MiB bounded smoke bundle (**10 files, 115,000 bytes**), transferring it, and verifying every SHA-256.
2. Building a 20-window representative workload (392,515 flows, 18,840,752-byte binary, 18,866,132 bytes total across five files) and validating that every selected flow-record slice is byte-identical to the source binary.
3. Authorising a 24 MiB probe, which **failed at fsync with ENOSPC**; the temporary file was removed and nothing was transferred.
4. Refusing to transfer the 4.35 GB payload without a new authorisation.
5. Not deleting or overwriting the pre-existing 15 GiB legacy directory owned by the account holder.

That is the correct sequence under an external storage constraint, and it is documented step by step in `PARAM_CLUSTER_READINESS.md`.

---

## 9. Preprocessing reproducibility defect (P1)

The committed notebook `DDoS_Detection_Windows_Generation.ipynb` contains:

```python
MAX_ROWS_PER_FILE = 300_000
RUN_TAG = "fast"
```

Every reported number in this audit comes from `processed_full`. A reviewer who opens the notebook and runs it will produce a **smoke-scale** dataset — roughly 300,000 rows per file, not the full 5,482/4,873/72,170 windows — and then wonder why their results do not match the reports.

This is a genuine reproducibility defect, and its fix is a one-line default change plus a note in the README. It is P1 rather than P0 because the full-data path exists and is documented; it is simply not the default.

---

## 10. Summary

| Dimension | Assessment |
|---|---|
| Data integrity verification | **Excellent.** 44 checks, 89.4 M rows, all reconciled. |
| Windowing policy | **Excellent.** Three explicit conditions, documented, with sensitivity sweep. |
| Label leakage control | **Excellent.** Label-derived columns stripped; verified absent per split. |
| Binary handoff format | **Excellent.** Versioned, statically asserted, labels kept out of payload. |
| Self-critique | **Uncommon.** Audit records two findings against its own pipeline. |
| Re-derivation capability | **Degraded.** ML-ready dataset and upstream Parquet outputs deleted. |
| Committed-default reproducibility | **Defective.** Notebook defaults to smoke mode. |
| Cluster data staging | **Blocked externally**, handled correctly. |
