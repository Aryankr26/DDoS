# Final HPC Research Report — Graph-Based DDoS Detection Feature Extraction

**Project Title:** Design and Performance Evaluation of a Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis  
**Stage Covered:** CPU-Based HPC Graph Construction, Parallel Feature Extraction (Sequential, OpenMP, MPI, Hybrid), Validation, and ML Handover  
**Date:** 2026-12-15

---

## 1. Project Objective & Pipeline Scope

This report documents the design, verification, parallel execution, and ML dataset handover of the CPU-based HPC graph construction and feature extraction stage. Upstream preprocessing produces cleaned, 5-second temporally windowed flow tables; downstream ML/DL training and GPU classifier evaluation are assigned to the ML/DL team and are outside the scope of this stage.

## 2. Input Datasets, Preprocessing Assumptions & Temporal Windowing

- **Primary Dataset (`CIC-DDoS2019`):** 70,427,637 original flows → **69,944,838 cleaned flows** (482,799 exact duplicates removed in `03-11/Syn.csv`; 69,835,414 DDoS flows and 109,424 benign flows).
  - **Train Split (`01-12`, 11 files):** 50,063,112 cleaned flows → 5,482 unique 5s windows → **3,176 valid windows** (896 benign, 2,280 DDoS; 50,053,230 eligible flows; 2,306 windows excluded for `<10` flows).
  - **Test Split (`03-11`, 7 files):** 19,881,726 cleaned flows → 4,873 unique 5s windows → **1,780 valid windows** (904 benign, 876 DDoS; 19,871,248 eligible flows; 3,093 windows excluded for `<10` flows).
- **External Validation Dataset (`NF-CICIDS2018-v3`):** 20,115,529 original flows → **19,486,767 cleaned flows** (628,762 exact duplicates removed) → 72,170 unique 5s windows → **57,344 valid windows** (56,070 non-DDoS, 1,274 DDoS; 16,688,023 eligible flows; 14,826 windows excluded for `<10` flows or `>5%` non-DDoS attack flows).
- **Windowing Rules (`DDoS_Detection_Windows_Generation.ipynb`):**
  - Window assignment: $\text{wid} = \lfloor \text{ts} / 5 \rfloor$ (left-closed, right-open 5-second windows).
  - Validity: `flow_count >= 10` and `other_attack_ratio <= 0.05`.
  - Binary target: `label = 1` if `ddos_flow_count / flow_count >= 0.50`, else `0`.
- **Sorted Binary Format (`HPCFLOW1` v1):** 32-byte header + contiguous 48-byte little-endian `FlowRecord` structs (`src`, `dst`, `fpk`, `bpk`, `fby`, `bby`, `duration_s`) totaling `4,292,717,136` bytes across all three splits. Labels and metadata reside strictly in `*.windows.csv` manifests.

## 3. Graph Representation & Feature Extraction Methodology

For each eligible window $w$:
- **Graph Representation:** Sparse directed weighted communication graph $G_w = (V_w, E_w)$ using `std::unordered_map` (avoiding dense $O(|V_w|^2)$ adjacency matrices). Forward flow counters add $(1, \text{fpk}, \text{fby})$ to $\text{src} \to \text{dst}$; nonzero backward counters add $(0, \text{bpk}, \text{bby})$ to $\text{dst} \to \text{src}$. Self-loops count toward degrees and `num_edges`, and are excluded from the `graph_density` numerator.
- **Extracted Columns (41 total):** 11 metadata/label columns + **12 flow statistical features** + **18 graph structural/entropy features** = **30 numerical predictors**. See `FEATURE_EXTRACTION_METHOD.md` and `01_ML_READY_DATA/feature_dictionary.csv` for exact formulas.
- **Computational Complexity:** $O(m_w + |V_w| + |E_w|)$ average-case per window using Welford's online algorithm in `long double` and overflow-checked `uint64_t` accumulators.

## 4. Parallel Implementations & Workload Distribution

- **Sequential (`--mode sequential`):** Single-process, single-thread reference path over `valid_indices(windows)`.
- **OpenMP (`--mode openmp`):** `#pragma omp parallel` with thread-local `std::ifstream` handles, pre-allocated result slots `result.lines[index]`, and configurable OpenMP runtime scheduling (`static`, `dynamic`, `guided`).
- **MPI (`--mode mpi`):** Uses Longest Processing Time (LPT) greedy partitioning (`assign_by_flow_count`) sorting valid windows by descending `flow_count` across ranks, eliminating rank-to-rank flow dispersion. Each rank writes `.rankX.part`, synchronizes at `MPI_Barrier`, aggregates max timings/RSS via `MPI_Reduce`, and rank 0 merges/sorts deterministically by `window_index`.
- **Hybrid MPI–OpenMP (`--mode hybrid`):** Initializes `MPI_Init_thread(..., MPI_THREAD_FUNNELED, ...)` combining inter-node/inter-rank LPT distribution with intra-rank OpenMP thread pools.

## 5. Correctness Validation

- **C++ Unit Tests (`test_graph_features.exe`):** Passed (`empty`, `repeated_and_bidirectional_edges`, `self_loop_and_single_node`, `zero_traffic_and_large_counts`).
- **Independent NetworkX Validation (`independent_networkx_validation.json`):** 20 evenly distributed valid windows per split (1,800 feature checks total): exact metadata/integers; max absolute float errors `7.28e-12` (`train`), `5.68e-14` (`test`), `5.82e-11` (`external_validation`).
- **Full-Data OpenMP Parity:** Exact `0.0` float error and 100% metadata/integer match across all 62,300 rows on all splits (`1, 2, 4, 6, 8` threads).
- **PARAM Rudra Cluster Smoke Parity:** All four modes (`sequential`, `openmp`, `mpi`, `hybrid`) passed (`COMPLETED 0:0`, `max_abs_float_error = 0.0`) on synthetic (4 windows, 14 flows: jobs `192920–192923`) and real-smoke (14 windows, 605 flows: jobs `192909`, `192910`, `192924`, `192925`) inputs.

## 6. PARAM Rudra Execution Environment & Storage Blocker

- **Verified Environment:** `paramrudra.cdacdelhi.in`, `cpu` partition (36 nodes, dual-socket Intel Xeon Gold 6240R @ 2.40 GHz, 48 cores/node, 192,032 MB RAM), GCC 12.3, Open MPI 4.1.5, Slurm 23.11.5 (`account=cdacd`, `qos=chuk_delhi`, `MaxTRESPerJob=cpu=10`, max wall 12 hours).
- **Storage Blocker:** Shared `/home` (`25 TiB`) is at 100% capacity (`1–5 MiB` free on 2026-12-15), `/scratch` (`120 TiB` free) is `drwx--x--x root:root` (not user-writable), and the existing 15 GiB legacy CSV directory is preserved untouched per user directive. Thus, **full-data and representative-subset MPI/Hybrid cluster scaling benchmarks are BLOCKED**.
- **Legacy Separation:** Earlier raw-CSV 19-column jobs (`191389–191674`) in `/home/amitkumar/hpc_cluster` belong to a different pipeline and are excluded from all current-pipeline results.

## 7. Measured Performance Results (Local Workstation OpenMP Scaling)

Repeated 3-run measurements on local Intel Core i5-11400 (6C/12T, Windows/MinGW `g++ -O2 -fopenmp`) show:
- **`train` (50.05M flows / 3,176 windows):** `3.927s` (1T) → `1.766s` (8T), **`2.22x` speedup**, `28.34M` flows/s, `55.0%` runtime reduction.
- **`test` (19.87M flows / 1,780 windows):** `1.613s` (1T) → `0.592s` (8T), **`2.72x` speedup**, `33.55M` flows/s, `63.3%` runtime reduction.
- **`external_validation` (16.69M flows / 57,344 windows):** `6.142s` (1T) → `1.807s` (6T), **`3.40x` end-to-end speedup** (`3.79x` kernel speedup, `31,741` windows/s), followed by negative scaling at 8T (`2.299s`) due to SMT oversubscription and I/O contention.
- **Primary Bottlenecks Identified:** Concurrent `std::ifstream` reads saturate storage bandwidth as thread count rises (`read_worker_seconds` grows `1.05s -> 8.23s` on `train`), and `--schedule static` suffers tail imbalance on heavy DDoS windows in `train`.

## 8. Research Risks & Dataset Limitations

1. **Extreme Flow Imbalance vs Window Class Distribution:** `CIC-DDoS2019` flows are 99.84% DDoS, yielding 71.79% DDoS windows in `train` vs 2.22% DDoS windows in `external_validation`.
2. **Concentrated Lab Topology:** `NF-CICIDS2018-v3` DDoS traffic uses only 10 source IPs and 2 destination IPs; graph features can memorize lab topology if evaluated without cross-dataset testing.
3. **Exporter Counter Semantics (`CIC` vs `NF`):** Bidirectional forward/backward vs NetFlow `IN`/`OUT` semantics introduce external distribution shift.
4. **Capture-Day Separation:** `train` (`01-12`) and `test` (`03-11`) separate capture days cleanly, with distinct attack subsets across days.
5. **Leakage Prevention:** All label-derived counts/ratios and raw IPs are removed from `01_ML_READY_DATA/`.
6. **Scope Boundaries:** Smoke timings are not scaling results; local Windows timings are not cluster benchmarks.

## 9. Final ML-Ready Outputs & Next Steps for ML/DL Team

The ML/DL team can immediately begin training and ablation evaluation (`flow_only` 12 features, `graph_only` 18 features, `combined` 30 features) using `01_ML_READY_DATA/{train,test,external}_features.{csv,parquet}`. Recommended priorities for the ML team:
1. Fit all scalers/imputers strictly on `train_features` only.
2. Evaluate class-weighted / cost-sensitive objectives and report PR-AUC, F1, and FPR on `test` and `external_validation`.
3. Perform the flow-only vs graph-only vs combined feature ablation study and inspect feature robustness under cross-dataset shift.
4. Once PARAM Rudra storage is provisioned by cluster administrators, execute the prepared 19-configuration scaling matrix via `04_SOURCE_CODE/slurm/run_scaling.slurm`.
