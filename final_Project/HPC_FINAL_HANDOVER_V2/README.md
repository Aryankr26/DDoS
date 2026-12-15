# HPC Graph-Based DDoS Feature Engineering — Final Handover Package (V2)

**Project:** Design and Performance Evaluation of a Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis  
**Stage:** CPU-Based HPC Graph Construction, Parallel Feature Extraction, Validation & ML Handover  
**Status:** ML-ready datasets (`62,300` windows, `30` features) and local/smoke HPC validations **COMPLETED AND VERIFIED**; PARAM Rudra full/representative cluster scaling **BLOCKED** by `/home` storage (`1–5 MiB` free) and non-writable `/scratch`.

---

## Directory Structure

- [`01_ML_READY_DATA/`](01_ML_READY_DATA/ML_TEAM_README.md) — Validated ML-ready datasets (`train_features`, `test_features`, `external_features` in CSV and Zstd Parquet), pre-sliced flow/graph ablation variants, `feature_dictionary.csv`, `feature_groups.json`, `ml_input_schema.json`, `label_mapping.json`, `dataset_summary.csv`, `feature_ranges.csv`, and `ML_TEAM_README.md`.
- [`02_GRAPH_OUTPUTS/`](02_GRAPH_OUTPUTS/GRAPH_README.md) — Representative benign & DDoS communication graph visualizations (PNG/PDF), complete anonymized node & weighted edge CSVs across all 3 splits, and split/class-stratified graph statistics.
- [`03_HPC_BENCHMARKS/`](03_HPC_BENCHMARKS/benchmark_methodology.md) — Repeated local full-data OpenMP scaling measurements (`benchmark_results.csv`, `benchmark_summary.csv`), PNG/PDF scaling plots (`performance_plots/`), `execution_configurations.json`, and verified PARAM Rudra smoke logs & `sacct` records (`slurm_logs/`).
- [`04_SOURCE_CODE/`](04_SOURCE_CODE/build_instructions.md) — Complete C++17 MPI/OpenMP source (`cpp/`), unit tests (`tests/`), Python audit/preparation/validation/handover scripts (`python/`), build & scaling scripts (`scripts/`), and Slurm job scripts (`slurm/`).
- [`05_VALIDATION_REPORTS/`](05_VALIDATION_REPORTS/final_task_status.json) — Dataset audit, ML validation JSONs (`dataset_validation.json`, `feature_validation.json`), NetworkX/OpenMP/MPI parity reports (`output_parity_reports/`), Rudra execution evidence (`cluster_execution_evidence/`), `final_task_status.json`, and `checksum_manifest.sha256`.
- [`06_DOCUMENTATION/`](06_DOCUMENTATION/FINAL_HPC_REPORT.md) — `PROJECT_OVERVIEW.md`, `HPC_IMPLEMENTATION.md`, `FEATURE_EXTRACTION_METHOD.md`, `EXPERIMENT_LOG.md`, `PERFORMANCE_ANALYSIS.md`, `LIMITATIONS.md`, `REPRODUCIBILITY_GUIDE.md`, and `FINAL_HPC_REPORT.md`.

---

## Quick Verification Summary

| Deliverable | Status | Key Verified Metrics |
|---|---|---|
| Dataset Audit & `HPCFLOW1` Inputs | **COMPLETED AND VERIFIED** | 89,431,605 cleaned flows; 62,300 valid 5s windows (`train` 3,176; `test` 1,780; `external` 57,344) |
| Full-Data Sequential & OpenMP Features | **COMPLETED AND VERIFIED** | 41 raw cols → 30 ML predictors + 8 clean metadata/target cols; `0.0` float error across 62,300 rows |
| Independent NetworkX Reference | **COMPLETED AND VERIFIED** | 20 windows/split, max abs error `< 6e-11` |
| Local Repeated OpenMP Scaling | **COMPLETED AND VERIFIED** | 45 runs (1/2/4/6/8T x 3 reps x 3 splits); peak `3.40x` E2E (`3.79x` kernel) on external @ 6T |
| PARAM Rudra Smoke (Seq/OMP/MPI/Hybrid) | **COMPLETED AND VERIFIED** | Jobs `192909`, `192910`, `192920–192925` `COMPLETED 0:0`, `0.0` float error |
| PARAM Rudra Full/Representative Scaling | **BLOCKED** | Shared `/home` 100% full (`1–5 MiB` free); `/scratch` not writable |
| ML/DL Model Training | **NOT REQUIRED FOR CURRENT SCOPE** | Ready for immediate start by ML team via `01_ML_READY_DATA/ML_TEAM_README.md` |
