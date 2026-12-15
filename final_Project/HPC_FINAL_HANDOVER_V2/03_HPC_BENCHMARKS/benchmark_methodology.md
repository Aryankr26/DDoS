# Benchmark Methodology & Scope Separation (`03_HPC_BENCHMARKS`)

## 1. Strict Separation of Benchmark Environments

To preserve scientific integrity, three distinct categories of execution evidence are kept strictly separated:

1. **Local Full-Data Single-Node OpenMP Scaling (`benchmark_results.csv`, `benchmark_summary.csv`, `performance_plots/`)**:
   - **Hardware:** Windows workstation — 11th Gen Intel(R) Core(TM) i5-11400 @ 2.60 GHz (6 physical cores, 12 logical processors).
   - **Compiler:** MinGW/MSYS2 `g++ -std=c++17 -O2 -fopenmp`.
   - **Workload:** All 3 full prepared splits (`train`: 50,053,230 eligible flows / 3,176 windows; `test`: 19,871,248 flows / 1,780 windows; `external_validation`: 16,688,023 flows / 57,344 windows).
   - **Configurations:** Sequential (1 thread), OpenMP (2, 4, 6, 8 threads) with `--schedule static`, **3 measured repetitions per configuration** (45 total runs).
   - **Correctness:** Repetition 1 of every configuration was verified bit-for-bit (`max_abs_float_error = 0.0`) against the validated sequential reference.

2. **PARAM Rudra Current-Pipeline Cluster Smoke Validation (`slurm_logs/`, `05_VALIDATION_REPORTS/cluster_execution_evidence/`)**:
   - **Hardware:** PARAM Rudra (`cpu` partition, node `rdcn20`, dual-socket Intel(R) Xeon(R) Gold 6240R @ 2.40 GHz, 48 physical cores/node, InfiniBand, Slurm 23.11.5, account `cdacd`, QoS `chuk_delhi`, `MaxTRESPerJob=cpu=10`).
   - **Compiler & MPI:** `compiler/gcc/12.3` (`g++ -O3 -std=c++17 -fopenmp`) and `compiler/openmpi/4.1.5` (`mpicxx -DHPC_USE_MPI`, launched with `srun --mpi=pmix_v4`).
   - **Jobs Verified (`sacct_smoke_jobs.psv`):**
     - `192909` (Real smoke Sequential, 1 CPU), `192910` (Real smoke OpenMP, 2 CPUs), `192924` (Real smoke MPI, 2x1), `192925` (Real smoke Hybrid, 2x2): 14 valid windows, 605 flows, `COMPLETED 0:0`, parity `PASS` (`0.0` error).
     - `192920` (Synthetic Sequential), `192921` (Synthetic OpenMP, 2 CPUs), `192922` (Synthetic MPI, 2x1), `192923` (Synthetic Hybrid, 2x2): 4 valid windows, 14 flows, `COMPLETED 0:0`, parity `PASS` (`0.0` error).
     - Initial jobs `192905–192908`, `192911–192912` failed (`FAILED 1:0`) due to a CRLF manifest and missing `--mpi=pmix_v4` flag; both issues were resolved and retained for audit transparency.
   - **Important:** Smoke runs validate compilation, Slurm PMIx launching, and numerical parity; **smoke timings are NOT performance scaling evidence** and are excluded from speedup plots.

3. **PARAM Rudra Full-Data / Representative Cluster Scaling (BLOCKED by Storage)**:
   - Shared `/home` (`25 TiB`) is at 100% capacity (`1–5 MiB` free) and `/scratch` (`120 TiB` free) is `drwx--x--x root:root` (not user-writable).
   - No cluster scaling measurements exist for the current 41-column pipeline. Legacy 19-column raw-CSV runs (`191389–191674`) are excluded.

---

## 2. Metrics and Timing Definitions

- **End-to-End Wall Time (`total_wall_seconds`):** Covers manifest parsing, binary validation, OpenMP/MPI parallel processing, rank merge (MPI/Hybrid), and CSV output writing.
- **Processing Kernel Wall Time (`processing_wall_seconds` / `max_rank_wall_seconds`):** Elapsed wall time inside `process_indices` (slowest MPI rank in MPI/Hybrid mode).
- **Worker-Summed Phase Timings (`read_worker_seconds`, `graph_build_worker_seconds`, `feature_worker_seconds`):** Summed across OpenMP threads (or max-rank sum in MPI); these represent aggregate CPU/I/O thread work and can exceed elapsed wall time when `threads > 1`.
- **Speedup:** $\text{Speedup} = T_{\text{seq,1}} / T_{\text{parallel},P}$ (measured on identical hardware and workload).
- **Parallel Efficiency (%):** $\frac{\text{Speedup}}{P} \times 100$.
- **Runtime Reduction (%):** $(1 - T_{\text{parallel},P} / T_{\text{seq},1}) \times 100$.
- **Peak Memory (`peak_rss_bytes`):** `PeakWorkingSetSize` (`psapi`) on Windows; `/proc/self/status` `VmHWM` (max across ranks via `MPI_Reduce`) on Linux.
