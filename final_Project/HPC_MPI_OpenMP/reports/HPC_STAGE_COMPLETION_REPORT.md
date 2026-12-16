# Pre-ML HPC Stage Completion & Verification Report

**Project:** A Scalable Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis  
**Pipeline Covered:** Authoritative Pipeline B (`final_Project/HPC_MPI_OpenMP/`, 41 output columns / 30 ML predictors)  
**Date:** 2026-12-16  
**Status Summary:** **PARTIAL / INFRASTRUCTURE-BLOCKED AT CLUSTER SCALE** — All local C++17/OpenMP/Python/data/parity/handover requirements are **COMPLETED AND VERIFIED**; MPI and Hybrid MPI+OpenMP are **IMPLEMENTED AND CLUSTER SMOKE-TESTED** (`0.0` error); full-scale PARAM Rudra MPI/Hybrid/OpenMP benchmarking is **BLOCKED BY STORAGE** (`/home` 1–5 MiB free; `/scratch` not writable).

---

## Status Classification Legend
- **Implemented:** Source code, build rules, and SLURM scripts exist in the repository.
- **Locally tested:** Executed and verified on local Windows workstation (Intel Core i5-11400, 6C/12T, MSYS2 `g++`).
- **Cluster smoke tested:** Executed on PARAM Rudra compute node `rdcn20` via SLURM (`192909`, `192910`, `192920–192925`).
- **Cluster full-scale tested:** Executed on PARAM Rudra across full datasets (`train`/`test`/`external_validation`).
- **Performance verified:** Repeated-run wall-time, speedup, efficiency, throughput, and RSS measurements collected.
- **Blocked:** Prevented by external PARAM Rudra filesystem capacity and permissions.

---

## 1. Dataset Readiness — **COMPLETED AND VERIFIED (Locally)**
- **Canonical Input Path:** `D:\HPC\DDoS_project_outputs\processed_full` (reconciling historical audit references to `D:\HPC\final_Project\DDoS_project_outputs\processed_full`).
- **Live Verification (`reports/canonical_dataset_verification.json`):**
  - `19` flow Parquet files verified (`89,431,605` cleaned flows; `1,231,189,827` bytes).
  - `CIC-DDoS2019` train (`01-12`): `50,063,112` flows → `5,482` unique 5s windows → **`3,176` valid** (`896` benign, `2,280` DDoS; `50,053,230` eligible flows).
  - `CIC-DDoS2019` test (`03-11`): `19,881,726` flows → `4,873` unique 5s windows → **`1,780` valid** (`904` benign, `876` DDoS; `19,871,248` eligible flows).
  - `NF-CICIDS2018-v3` external validation: `19,486,767` flows → `72,170` unique 5s windows → **`57,344` valid** (`56,070` non-DDoS, `1,274` DDoS; `16,688,023` eligible flows).
  - **Total valid windows:** **`62,300`**; `0` UID overlap across splits; `0` nulls/NaNs/Infs; `0` leakage columns.

## 2. Graph Correctness — **COMPLETED AND VERIFIED (Locally + Cluster Smoke)**
- Directed weighted communication graphs (`src -> dst` forward `+1` flow, `fpk`, `fby`; `dst -> src` backward `+0` flow, `bpk`, `bby` when nonzero) verified in `src/graph_features.cpp`.
- Self-loops included in `num_edges` and degrees, excluded from `graph_density` numerator (`non_self_edges / (N * (N - 1))`).
- `uint64_t` overflow guards (`checked_add`), Welford `long double` population stddev, zero-degree nodes included in degree stddev, and empty-window zero-denominator handling all pass `tests/test_graph_features.cpp` (`4/4` unit tests).

## 3. Feature Extraction — **COMPLETED AND VERIFIED (Locally + Cluster Smoke)**
- **30 Predictors (`12` flow + `18` graph) + metadata/label columns:** verified across C++ `graph_processor.exe`, NetworkX `validate_features.py`, and Python `extract_features.py`.
- Three-way real-data parity (`reports/hpc_cli_parity_report.json`) across `257` real valid windows (`train`, `test`, `external_validation`):
  - C++ vs NetworkX: `max_abs_error = 4.66e-10`
  - C++ vs Python `extract_features.py`: `max_abs_error = 2.79e-09`, **`max_rel_error = 1.07e-13`**
  - Representative C++ edge-export reconciliation (`6` windows) + full `62,300`-window split mean reconciliation: `max_mean_diff = 2.842e-14`.

## 4. Sequential Baseline — **Implemented, Locally Tested, Performance Verified (Local), Cluster Smoke Tested**
- Canonical 1-thread reference mode (`--mode sequential` / `--mode=sequential`).
- Local 3-rep baselines (Intel Core i5-11400, MinGW `g++ -O2`): `train` `3.927s`, `test` `1.613s`, `external_validation` `6.142s`.
- Cluster SLURM script: `slurm/run_seq.slurm`.

## 5. OpenMP Correctness & Performance — **Implemented, Locally Tested, Performance Verified (Local), Cluster Smoke Tested**
- `#pragma omp parallel` with thread-local `std::ifstream`, pre-allocated `result.lines[index]`, runtime schedules (`static`, `dynamic`, `guided`), and exception capture.
- **Full-data parity:** `0.0` float error across `62,300` rows at `2/4/6/8` threads (`train`/`test`/`external_validation`) and across `static`/`dynamic`/`guided` schedules.
- **Cluster smoke:** Job `192910` (real smoke, 2T) and `192921` (synthetic, 2T) `COMPLETED 0:0`, `0.0` error. Cluster full-scale benchmark (`slurm/run_openmp_scaling.slurm`) **BLOCKED** by storage.

## 6. MPI Correctness & Performance — **Implemented, Cluster Smoke Tested; Cluster Full-Scale BLOCKED**
- `MPI_Init_thread(MPI_THREAD_FUNNELED)`, deterministic LPT greedy partitioning by descending `flow_count` (`assign_by_flow_count`), rank `.part` files, `MPI_Barrier`, `MPI_Reduce(..., MPI_MAX, 0)`, deterministic `merge_rank_parts`.
- **CLI Dispatch Defect Fixed (`D7`):** Updated `parse_arguments` and `detect_requested_mode` in `src/graph_processor.cpp` so `--mode=mpi` and `--mode=hybrid` never silently fall back to sequential (regression-tested in `verify_hpc_stage.py`).
- **Cluster smoke:** Jobs `192922` (synthetic, 2 ranks) and `192924` (real smoke, 2 ranks) `COMPLETED 0:0`, `0.0` error (`303` / `302` flows balanced across ranks 0/1).
- **Cluster performance:** **BLOCKED** (`slurm/run_mpi.slurm`, `slurm/run_scaling.slurm`).

## 7. Hybrid MPI+OpenMP Correctness & Performance — **Implemented, Cluster Smoke Tested; Cluster Full-Scale BLOCKED**
- Combines inter-rank LPT partitioning with intra-rank OpenMP threads (`MPI_THREAD_FUNNELED`).
- **SLURM Configs Prepared (`<= 10` CPUs):** `2x2`, `2x3`, `2x4`, `2x5` (`slurm/run_hybrid.slurm`) and `4x2` (`slurm/run_hybrid_4x2.slurm`), plus multi-node 10-CPU shapes in `slurm/run_scaling.slurm`.
- **Cluster smoke:** Jobs `192923` (synthetic, `2x2`) and `192925` (real smoke, `2x2`) `COMPLETED 0:0`, `0.0` error.
- **Cluster performance:** **BLOCKED** by storage.

## 8. Strong Scaling Analysis (Local Full-Data OpenMP, 3 Reps/Config)
Measured on Intel Core i5-11400 (6 physical cores / 12 logical threads, MinGW `g++ -O2 -fopenmp`, `HPC_FINAL_HANDOVER_V2/03_HPC_BENCHMARKS/benchmark_summary.csv`):

| Split | 1T Seq (s) | 2T Speedup / Eff | 4T Speedup / Eff | 6T Speedup / Eff | 8T Speedup / Eff | Key Bottleneck |
|---|---:|---:|---:|---:|---:|---|
| `train` (`50.05M` flows) | `3.927` | `1.19x` / `59.3%` | `1.92x` / `48.0%` | `1.95x` / `32.6%` | **`2.22x`** / `27.8%` | Concurrent `ifstream` reads (`1.05s -> 8.23s` worker sum) & static tail imbalance |
| `test` (`19.87M` flows) | `1.613` | `1.70x` / **`84.8%`** | `2.43x` / `60.7%` | `2.65x` / `44.2%` | **`2.72x`** / `34.0%` | File read serialization |
| `external_validation` (`16.69M` flows, `57,344` win) | `6.142` | `1.52x` / `76.1%` | `3.23x` / `80.8%` | **`3.40x`** / `56.7%` | `2.67x` / `33.4%` | Negative scaling at 8T (>6 physical cores) from SMT & allocator contention |

## 9. Weak Scaling & Scheduling Analysis (Local OpenMP, 3 Reps/Config)
Measured on deterministic `HPCFLOW1` workloads at constant `250,000` flows/thread (`250` windows × `1,000` flows per thread, `results_local_scaling/weak_scaling_summary.csv`):

| Threads | Total Windows | Total Flows | Median Wall (s) | Median Kernel (s) | Weak Eff (E2E) | Weak Eff (Kernel) | Throughput (flows/s) | Peak RSS (MiB) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `1` | `250` | `250,000` | `0.0758` | `0.0695` | `100.0%` | `100.0%` | `3,296,396` | `5.91` |
| `2` | `500` | `500,000` | `0.0897` | `0.0790` | `84.6%` | `88.0%` | `5,575,559` | `6.68` |
| `4` | `1,000` | `1,000,000` | `0.0959` | `0.0905` | `79.1%` | `76.8%` | `10,425,713` | `7.92` |
| `6` | `1,500` | `1,500,000` | `0.1055` | `0.0980` | `71.9%` | `70.9%` | `14,215,907` | `8.81` |

- **Schedule comparison (4T, 1M flows, `schedule_comparison.csv`):** `static` `0.0998s` (`10.02M` flows/s), `dynamic` `0.0921s` (`10.85M` flows/s), `guided` `0.0921s` (`10.86M` flows/s).
- **Cluster Weak Scaling:** **NOT FEASIBLE / BLOCKED** alongside full cluster scaling until PARAM Rudra writable storage is provisioned.

## 10. Output Parity — **VERIFIED**
- Local Seq vs OpenMP (`1/2/4/6/8T`, `static`/`dynamic`/`guided`): `0.0` float error across `62,300` rows.
- PARAM Rudra Seq vs OpenMP vs MPI vs Hybrid (`192909`, `192910`, `192920–192925`): `0.0` float error on `14` real + `4` synthetic windows.
- C++ vs NetworkX vs `extract_features.py`: `max_rel_error = 1.07e-13`.

## 11. Memory and Communication
- Local Peak RSS stays `< 105 MiB` even at `8` threads on `50M`-flow `train` (`26.2 -> 103.4 MiB`).
- Cluster smoke MPI RSS: `~10.3 MB` reported by `sacct` (`MaxRSS`); C++ `VmHWM` includes Open MPI runtime (`~140 MB`).
- Communication overhead on cluster scaling remains unmeasured beyond smoke checks (`0.00046–0.0040s` barriers/reductions on 14 windows).

## 12. Reproducibility — **VERIFIED (Local)**
- Frozen valid-only 30-feature ML-ready datasets (`train`: `3,176`, `test`: `1,780`, `external_validation`: `57,344`) generated into `HPC_FINAL_HANDOVER_V2/01_ML_READY_DATA/` and recorded with exact SHA-256 checksums, schemas, provenance, and commit SHA in `reports/FROZEN_FEATURE_MANIFEST.json` and `reports/FROZEN_FEATURE_CHECKSUMS.sha256`.

## 13. Storage Constraints (PARAM Rudra)
- Shared `/home` (`25 TiB`) at `100%` capacity (`1–5 MiB` free); `/scratch` (`120 TiB`) `drwx--x--x root:root` (not writable).
- Legacy `15 GiB` raw CSV directory (`/home/amitkumar/hpc_cluster/data/representative_subset`) preserved untouched pending manual user cleanup/admin scratch provisioning (`reports/PARAM_RUDRA_CLEANUP_AND_RUNBOOK.md`).

## 14. Exact Remaining Tasks (Manual User Execution on PARAM Rudra)
1. Run read-only inventory & obtain writable storage (`>= 15 GiB` via admin `/scratch` or approved cleanup of backed-up legacy CSVs).
2. Compile with `module load compiler/gcc/12.3 compiler/openmpi/4.1.5 && bash scripts/compile_cluster.sh`.
3. Validate `sbatch --test-only` and submit `run_seq.slurm`, `run_openmp_scaling.slurm`, `run_mpi.slurm`, `run_hybrid.slurm`, `run_hybrid_4x2.slurm`, and `run_scaling.slurm`.
4. Run `python3 python/validate_cluster_matrix.py` and `python3 python/summarize_cluster_benchmarks.py` on returned outputs.

---

## 15. Storage-Minimal PARAM Rudra Staging Workflow (Prepared & Locally Verified; Cluster Execution Pending User Logs)

To complete Sequential, OpenMP, Pure MPI, and Hybrid MPI+OpenMP cluster benchmarking under `/home` storage constraints (~`3.8 GB` recently free; `/scratch` non-writable) without requesting extra quota or regenerating intermediate CSVs:

1. **Local vs. Remote Hash Audit (`python/build_remote_cleanup_manifest.py`):** Computed SHA-256 checksums for all `9` CSVs under `D:\HPC\DDoS Dataset` (`15,533,594,390` bytes / `14.47 GiB`), emitted `reports/local_representative_csv_hashes.json` and `reports/remote_cleanup_manifest.csv`, and documented explicit read-only remote verification + conditional cleanup commands (preserving `current_30_feature_smoke`, legacy logs/results/code).
2. **Storage-Minimal `HPCFLOW1` Staging (`python/prepare_tiered_benchmarks.py`):** Generated binary inputs directly from `D:\HPC\DDoS_project_outputs\processed_full` via DuckDB into `cluster_stage_minimal/` (`506,671,494` bytes / `483.20 MiB` total stage dir; `506,744,844` bytes / `483.27 MiB` uncompressed with code/scripts, packed into `param_rudra_staged_bundle.tar.gz` at `35,708,651` bytes / `34.05 MiB`, SHA-256 `85bd2e913033164e3dfa8a2b7877f023dcb388b6906b42f62e09c8a72e581968`):
   - **Tier 1 (`rep_500k`):** `56` windows (`40` benign + `16` DDoS), `500,911` flows (`24,043,760` bytes).
   - **Tier 2 (`strong_10m`):** `1,305` windows (`896` benign + `409` DDoS), `10,003,107` flows (`480,149,168` bytes).
   - **Weak Scaling (`weak_p1`, `weak_p2`, `weak_p4`, `weak_p6`, `weak_p8`, `weak_p10`):** 6 manifest CSVs (`252,231` bytes each) reusing the single `strong_10m.flows.bin` binary with zero duplicated binary data (`~1.0M` eligible flows/CPU across `398` to `1,305` valid windows).
3. **Local Correctness & Subset-Parity Verification (Completed):**
   - `graph_processor.exe` Seq + OpenMP (`2, 4, 6T`) on `rep_500k` and OpenMP (`4, 6T`) on `strong_10m` matched `*.reference.features.csv` with `max_abs_float_error = 0.0`.
   - `weak_p1`, `weak_p2`, `weak_p4`, `weak_p6` executed reusing `strong_10m.flows.bin`, and `compare_feature_outputs.py --allow-subset` verified `weak_p4` (`559` valid windows, `16,770` features) against `strong_10m.reference.features.csv` with `max_abs_float_error = 0.0`.
   - Independent NetworkX validation (`validate_features.py`) passed on all `56` windows of `rep_500k` and `100` sampled windows of `strong_10m` (`max_abs_float_error = 3.638e-12`).
4. **Controller Automation & Execution Resolution:** Automated execution via `scripts/run_cluster_benchmarks.sh` (with CRLF-safe `sed 's/\r$//'` checksum normalization, `sbatch --test-only` gating, and automatic resume) completed the full staged cluster campaign on PARAM Rudra compute node `rdcn20`; verified empirical results follow in Section 16.

---

## 16. Verified PARAM Rudra Single-Node Experimental Results (`results_cluster_staged`, 34 Active Jobs / 102 Repetitions)

**Hardware & Toolchain (`env_hardware.txt`):** Compute node `rdcn20`, `2 x Intel(R) Xeon(R) Gold 6240R CPU @ 2.40GHz` (`48` cores, `2` sockets × `24` cores, HT off), GCC `12.3.0`, Open MPI `4.1.5`, Slurm `cdacd`/`chuk_delhi` (`cpu` partition, `MaxTRESPerJob=cpu=10`). **Scope:** Every active job ran with `nodes=1` (single-node); **zero multi-node (`nodes >= 2`) and zero full `89.4M`-flow cluster runs were executed.**

### 16.1 Audit of Returned Archive & Job `194062`
- **Archive:** `results_cluster_staged.tar.gz` (`48,546` B, SHA-256 `2a31b30b631d7d405fe83bdc32ed80ddfd3a0eb6d5a195466e02372668829cf2`), containing `34` completed jobs × `3` repetitions = `102` `.run.csv` / `.metrics.csv` / `.parity.json` triples (`0` failures), `57` `.rank_workload.csv` files, and `35` job `.out`/`.err` log pairs.
- **Matrix vs Extra Historical Runs:** `32` planned single-node configs (`4` `rep_500k`, `14` `strong_10m`, `14` `weak_scaling`) plus `2` extra historical 2-CPU `rep_500k` correctness runs (`194045` OpenMP `1x2`, `194047` MPI `2x1`); `0` duplicate superseded jobs.
- **Job `194062` Root Cause (`results_cluster_staged/diagnosis_194062.txt`):** Failed with Slurm `ExitCode 2:0` at `Elapsed=00:00:00` due to `CORE_COUNT=6 != SLURM allocation (1 x 8 = 8)` before worker launch; rerun cleanly by the controller as job `194097` (`3/3` PASS).
- **Parity Across All Cluster Runs (`HPC_PARITY_SUMMARY.csv`):** **`102/102` repetitions (`34/34` active jobs) PASSED with `max_abs_float_error = 0.0`.**

### 16.2 Measured `strong_10m` Scaling (`10,003,107` Flows, `1,305` Windows, Single Node `rdcn20`)
*(Using identical C++ E2E `total_wall_seconds` and kernel `processing_wall_seconds` boundaries; SLURM/PMIx launcher overhead `wrapper - total` and `ranks * max_rank_rss` aggregate memory bound reported separately.)*

| Mode | Ranks×Threads | Job ID | Mean Total (s) | Stdev (s) | Median Total (s) | E2E Spd (Mean / Med) | E2E Eff % (Mean / Med) | Kernel Spd (Med) | Med Throughput (M flows/s) | Launcher OH (s) | Max-Rank / Agg RSS (MiB) |
|---|---|---:|---:|---:|---:|---|---|---:|---:|---:|---|
| Sequential | `1x1` | `194053` | `1.0122` | `0.0305` | `0.9946` | `1.00x / 1.00x` | `100.0% / 100.0%` | `1.00x` | `10.06` | `0.0886` | `21.0 / 21.0` |
| OpenMP | `1x2` | `194055` | `0.5380` | `0.0140` | `0.5302` | `1.88x / 1.88x` | `94.1% / 93.8%` | `1.89x` | `18.87` | `0.0876` | `37.1 / 37.1` |
| OpenMP | `1x4` | `194058` | `0.2956` | `0.0097` | `0.2904` | `3.42x / 3.43x` | `85.6% / 85.6%` | `3.50x` | `34.45` | `0.0911` | `67.3 / 67.3` |
| OpenMP | `1x6` | `194061` | `0.2051` | `0.0062` | `0.2015` | `4.93x / 4.94x` | `82.2% / 82.3%` | `5.07x` | `49.64` | `0.0990` | `99.5 / 99.5` |
| OpenMP | `1x8` | `194097` | `0.1696` | `0.0040` | `0.1700` | `5.97x / 5.85x` | `74.6% / 73.1%` | `6.29x` | `58.84` | `0.1097` | `122.2 / 122.2` |
| OpenMP | `1x10` | `194099` | `0.1406` | `0.0041` | `0.1384` | `7.20x / 7.19x` | `72.0% / 71.9%` | `7.64x` | `72.29` | `0.1171` | `148.4 / 148.4` |
| Pure MPI | `2x1` | `194101` | `0.5293` | `0.0081` | `0.5262` | `1.91x / 1.89x` | `95.6% / 94.5%` | `1.92x` | `19.01` | `0.5528` | `150.8 / 301.5` |
| Pure MPI | `4x1` | `194103` | `0.2954` | `0.0193` | `0.2848` | `3.43x / 3.49x` | `85.7% / 87.3%` | `3.62x` | `35.12` | `0.5470` | `152.5 / 609.9` |
| Pure MPI | `8x1` | `194105` | `0.1626` | `0.0041` | `0.1606` | `6.22x / 6.19x` | `77.8% / 77.4%` | `6.70x` | `62.28` | `0.5887` | `88.5 / 707.9` |
| Pure MPI | `10x1` | `194107` | **`0.1394`** | `0.0032` | **`0.1383`** | **`7.26x / 7.19x`** | `72.6% / 71.9%` | **`8.00x`** | **`72.32`** | `0.5994` | `88.7 / 887.3` |
| Hybrid | `2x2` | `194109` | `0.3052` | `0.0048` | `0.3037` | `3.32x / 3.28x` | `82.9% / 81.9%` | `3.45x` | `32.94` | `0.5616` | `165.9 / 331.9` |
| Hybrid | `2x4` | `194111` | `0.1728` | `0.0070` | `0.1690` | `5.86x / 5.88x` | `73.2% / 73.5%` | `6.28x` | `59.18` | `0.5419` | `197.8 / 395.7` |
| Hybrid | `4x2` | `194114` | `0.1756` | `0.0208` | `0.1636` | `5.76x / 6.08x` | `72.0% / 76.0%` | `6.50x` | `61.13` | `0.5525` | `167.2 / 669.0` |
| Hybrid | `2x5` | `194116` | `0.1415` | `0.0059` | `0.1388` | `7.15x / 7.16x` | `71.5% / 71.6%` | `7.89x` | `72.05` | `0.5703` | `210.3 / 420.5` |

### 16.3 Weak Scaling (`weak_p1..weak_p10`, ~1.0M Flows/CPU, Single Node `rdcn20`) & Biases
- **Measured Performance (`HPC_WEAK_SCALING.csv`):** From `weak_p1` (`194118`, `0.1122s` mean / `0.1103s` median, `9.28M` flows/s) to `P=10`:
  - OpenMP `1x10` (`194128`): `0.1400s` mean / `0.1376s` median (`80.1%` / `80.2%` E2E weak eff, `78.3%` norm throughput eff, `72.68M` flows/s, `146.6 MiB` RSS).
  - Pure MPI `10x1` (`194136`): `0.1405s` mean / `0.1393s` median (`79.8%` / `79.2%` E2E weak eff, `78.0%`, `71.82M` flows/s).
  - Hybrid `2x5` (`194144`): `0.1397s` mean / `0.1375s` median (`80.3%` / `80.2%` E2E weak eff, `78.5%`, `72.75M` flows/s).
- **Methodological Biases Disclosed (`HPC_WEAK_WORKLOAD_AUDIT.csv`):**
  1. `flows_per_cpu` varies `-2.27%` (`1,023,558` at `P=1` vs `1,000,310.7` at `P=10`), while window granularity jumps `+287.2%` at `P=8` (`2,571.8` flows/window and `25.63%` DDoS at `P=1` vs `9,956.9` flows/window and `47.35%` DDoS at `P=8`), explaining why `P=8` runs slightly slower than `P=10` across all 3 parallel modes.
  2. All weak tiers seek within the same `480 MB` `strong_10m.flows.bin` file (`811`–`907` skipped windows at small `P`), so I/O cache footprint is constant rather than growing strictly proportionally with `P`.
- **Key Engineering Tradeoffs:**
  - **At 10 CPUs (C++ E2E):** MPI (`0.1394s`), OpenMP (`0.1406s`), and Hybrid (`0.1415s`) tie within `1.5%`, achieving `7.15x–7.26x` E2E speedup (`72%` efficiency) and LPT flow imbalance `0.0001%–0.0006%`.
  - **Best Practical Single-Node Production Config (`<= 10` CPUs):** OpenMP `1x10` uses **`6.0x` less aggregate RAM** (`148.4 MiB` vs `887.3 MiB` bound in `mpi 10x1` and `420.5 MiB` in `hybrid 2x5`) and **`5.1x` less launcher overhead** (`0.117s` vs `0.599s` PMIx/OpenMPI `mlx5_0` init), giving the fastest total job wall time (`0.2577s` vs `0.7388s` wrapper wall). Multi-node scaling (`nodes >= 2`) remains untested.
