# PARAM Rudra Staged Pre-ML HPC Performance Analysis (Audited)

All tables below are computed directly from verified `results_cluster_staged/` artifacts on compute node **`rdcn20`** (`2 x Intel Xeon Gold 6240R @ 2.40GHz`, `48` physical cores, GCC `12.3.0`, OpenMPI `4.1.5`). **Zero multi-node runs were executed (`nodes=1` on all `34` active jobs).**

## 1. Execution Inventory & Methodological Audit
- **Active repetition rows:** `102` rows across `34` completed `0:0` jobs × `3` repetitions (`6` `rep_500k` jobs = `18` reps; `14` `strong_10m` jobs = `42` reps; `14` `weak_scaling` jobs = `42` reps), plus `1` accounted failed historical job (`194062`, `exit 2`).
- **Duplicate job IDs detected:** `0` (no `(tier, mode, nodes, ranks, threads)` tuple ran more than once; however, `rep_500k` contains `2` extra historical 2-CPU configs [`194045` `openmp 1x2`, `194047` `mpi 2x1`] in addition to the `32` planned matrix configs).
- **Timing Boundaries:** `cpp_total_wall_seconds` covers the identical full C++ process boundary across all modes; `cpp_processing_wall_seconds` isolates parallel kernel compute/read (`process_indices`); `launcher_overhead_seconds = wrapper_wall_seconds - cpp_total_wall_seconds` isolates SLURM `srun` + PMIx + `MPI_Init_thread`/`MPI_Finalize` startup cost (`0.088s–0.117s` Seq/OpenMP vs `0.542s–0.599s` MPI/Hybrid with `mlx5_0` OpenFabrics single-node init warning).
- **Cold Page-Cache Effect (Rep 1 vs Reps 2–3):** Repetition 1 reads uncached pages slightly slower on `strong_10m` (e.g., `hybrid 4x2`: `0.1996s` rep 1 vs `0.1636s` reps 2–3), so **both** Mean and Median speedups are reported.
- **Memory Semantics:** Sequential/OpenMP `peak_rss_mib` measures total single-process memory; MPI/Hybrid `peak_rss_mib` is `MPI_MAX` per rank (`max_per_rank`), so `est_aggregate_rss_upper_bound_mib = ranks * mean_max_rank_rss_mib` is reported alongside it.

## 2. Historical & Diagnostic Notes (Including Job 194062)
```text
=== sacct preflight (2026-12-16T15:32:58+05:30) ===
JobID|JobName|Account|QOS|Partition|NNodes|AllocCPUS|Elapsed|MaxRSS|State|ExitCode
194041|graph-staged|cdacd|chuk_delhi|cpu|1|1|00:00:01||COMPLETED|0:0
194045|graph-staged|cdacd|chuk_delhi|cpu|1|2|00:00:01||COMPLETED|0:0
194047|graph-staged|cdacd|chuk_delhi|cpu|1|2|00:00:03||COMPLETED|0:0
194049|graph-staged|cdacd|chuk_delhi|cpu|1|4|00:00:02||COMPLETED|0:0
194053|graph-staged|cdacd|chuk_delhi|cpu|1|1|00:00:06||COMPLETED|0:0
194055|graph-staged|cdacd|chuk_delhi|cpu|1|2|00:00:04||COMPLETED|0:0
194058|graph-staged|cdacd|chuk_delhi|cpu|1|4|00:00:04||COMPLETED|0:0
194061|graph-staged|cdacd|chuk_delhi|cpu|1|6|00:00:03||COMPLETED|0:0
194062|graph-staged|cdacd|chuk_delhi|cpu|1|8|00:00:00||FAILED|2:0

=== 194062 logs check ===
--- /home/amitkumar/hpc_cluster/cluster_stage_minimal/graph-staged-194062.out ---
==========================================
SLURM_CLUSTER_NAME = paramrudra
SLURM_ARRAY_JOB_ID = 
SLURM_ARRAY_TASK_ID = 
SLURM_ARRAY_TASK_COUNT = 
SLURM_ARRAY_TASK_MAX = 
SLURM_ARRAY_TASK_MIN = 
SLURM_JOB_ACCOUNT = cdacd
SLURM_JOB_ID = 194062
SLURM_JOB_NAME = graph-staged
SLURM_JOB_NODELIST = rdcn20
SLURM_JOB_USER = amitkumar
SLURM_JOB_UID = 56311
SLURM_JOB_PARTITION = cpu
SLURM_TASK_PID = 1163050
SLURM_SUBMIT_DIR = /home/amitkumar/hpc_cluster/cluster_stage_minimal
SLURM_CPUS_ON_NODE = 8
SLURM_NTASKS = 1
SLURM_TASK_PID = 1163050
==========================================
--- /home/amitkumar/hpc_cluster/cluster_stage_minimal/graph-staged-194062.err ---
CORE_COUNT=6 != SLURM allocation (1 x 8 = 8)

=== job_194062 directories matching ===
```

## 3. Tier-1 Correctness Summary (`rep_500k`, 500,911 Flows, 56 Windows, Single Node)

| Config | Class | Mode | Ranks x Threads | Job ID | Mean Total (s) | Median Total (s) | Mean Kernel (s) | Launcher OH (s) | Rank Imb (%) | Max/Agg RSS (MiB) | Parity |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `rep500k_seq_1x1` | PLANNED_MATRIX | sequential | 1x1 | 194041 | 0.0549 | 0.0535 | 0.0515 | 0.0663 |  | 8.3 / 8.3 | 3/3 PASS |
| `rep_500k_openmp_n1_r1_t2` | EXTRA_HISTORICAL | openmp | 1x2 | 194045 | 0.0343 | 0.0338 | 0.0309 | 0.0862 |  | 13.3 / 13.3 | 3/3 PASS |
| `rep500k_omp_1x4` | PLANNED_MATRIX | openmp | 1x4 | 194093 | 0.0242 | 0.0238 | 0.0215 | 0.0748 |  | 18.5 / 18.5 | 3/3 PASS |
| `rep_500k_mpi_n1_r2_t1` | EXTRA_HISTORICAL | mpi | 2x1 | 194047 | 0.0341 | 0.0342 | 0.0287 | 0.4935 | 0.0022 | 139.8 / 279.6 | 3/3 PASS |
| `rep500k_mpi_4x1` | PLANNED_MATRIX | mpi | 4x1 | 194095 | 0.0224 | 0.0225 | 0.0164 | 0.5253 | 4.417 | 140.0 / 559.9 | 3/3 PASS |
| `rep500k_hyb_2x2` | PLANNED_MATRIX | hybrid | 2x2 | 194049 | 0.0265 | 0.0254 | 0.0199 | 0.5251 | 0.0022 | 142.9 / 285.9 | 3/3 PASS |

## 4. Strong Scaling Summary (`strong_10m`, 10,003,107 Flows, 1,305 Windows, Single Node `rdcn20`)

| Config | Mode | Ranks x Threads | Job ID | Mean Total (s) | Stdev (s) | Median Total (s) | Mean Kernel (s) | Launcher OH (s) | E2E Spd (Mean / Med) | E2E Eff % (Mean / Med) | Kernel Spd (Med) | Throughput (M flows/s, Med) | Max-Rank / Agg RSS (MiB) | Rank Imb (%) | Status |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|---|
| `strong10m_seq_1x1` | sequential | 1x1 | 194053 | 1.0122 | 0.0305 | 0.9946 | 1.0030 | 0.0886 | 1.00x / 1.00x | 100.0% / 100.0% | 1.00x | 10.06 | 21.0 / 21.0 |  | **VERIFIED** |
| `strong10m_omp_1x2` | openmp | 1x2 | 194055 | 0.5380 | 0.0140 | 0.5302 | 0.5282 | 0.0876 | 1.88x / 1.88x | 94.1% / 93.8% | 1.89x | 18.87 | 37.1 / 37.1 |  | **VERIFIED** |
| `strong10m_omp_1x4` | openmp | 1x4 | 194058 | 0.2956 | 0.0097 | 0.2904 | 0.2860 | 0.0911 | 3.42x / 3.43x | 85.6% / 85.6% | 3.50x | 34.45 | 67.3 / 67.3 |  | **VERIFIED** |
| `strong10m_omp_1x6` | openmp | 1x6 | 194061 | 0.2051 | 0.0062 | 0.2015 | 0.1971 | 0.0990 | 4.93x / 4.94x | 82.2% / 82.3% | 5.07x | 49.64 | 99.5 / 99.5 |  | **VERIFIED** |
| `strong10m_omp_1x8` | openmp | 1x8 | 194097 | 0.1696 | 0.0040 | 0.1700 | 0.1586 | 0.1097 | 5.97x / 5.85x | 74.6% / 73.1% | 6.29x | 58.84 | 122.2 / 122.2 |  | **VERIFIED** |
| `strong10m_omp_1x10` | openmp | 1x10 | 194099 | 0.1406 | 0.0041 | 0.1384 | 0.1314 | 0.1171 | 7.20x / 7.19x | 72.0% / 71.9% | 7.64x | 72.29 | 148.4 / 148.4 |  | **VERIFIED** |
| `strong10m_mpi_2x1` | mpi | 2x1 | 194101 | 0.5293 | 0.0081 | 0.5262 | 0.5155 | 0.5528 | 1.91x / 1.89x | 95.6% / 94.5% | 1.92x | 19.01 | 150.8 / 301.5 | 0.0001 | **VERIFIED** |
| `strong10m_mpi_4x1` | mpi | 4x1 | 194103 | 0.2954 | 0.0193 | 0.2848 | 0.2753 | 0.5470 | 3.43x / 3.49x | 85.7% / 87.3% | 3.62x | 35.12 | 152.5 / 609.9 | 0.0002 | **VERIFIED** |
| `strong10m_mpi_8x1` | mpi | 8x1 | 194105 | 0.1626 | 0.0041 | 0.1606 | 0.1493 | 0.5887 | 6.22x / 6.19x | 77.8% / 77.4% | 6.70x | 62.28 | 88.5 / 707.9 | 0.0004 | **VERIFIED** |
| `strong10m_mpi_10x1` | mpi | 10x1 | 194107 | 0.1394 | 0.0032 | 0.1383 | 0.1254 | 0.5994 | 7.26x / 7.19x | 72.6% / 71.9% | 8.00x | 72.32 | 88.7 / 887.3 | 0.0006 | **VERIFIED** |
| `strong10m_hyb_2x2` | hybrid | 2x2 | 194109 | 0.3052 | 0.0048 | 0.3037 | 0.2888 | 0.5616 | 3.32x / 3.28x | 82.9% / 81.9% | 3.45x | 32.94 | 165.9 / 331.9 | 0.0001 | **VERIFIED** |
| `strong10m_hyb_2x4` | hybrid | 2x4 | 194111 | 0.1728 | 0.0070 | 0.1690 | 0.1599 | 0.5419 | 5.86x / 5.88x | 73.2% / 73.5% | 6.28x | 59.18 | 197.8 / 395.7 | 0.0001 | **VERIFIED** |
| `strong10m_hyb_4x2` | hybrid | 4x2 | 194114 | 0.1756 | 0.0208 | 0.1636 | 0.1541 | 0.5525 | 5.76x / 6.08x | 72.0% / 76.0% | 6.50x | 61.13 | 167.2 / 669.0 | 0.0002 | **VERIFIED** |
| `strong10m_hyb_2x5` | hybrid | 2x5 | 194116 | 0.1415 | 0.0059 | 0.1388 | 0.1270 | 0.5703 | 7.15x / 7.16x | 71.5% / 71.6% | 7.89x | 72.05 | 210.3 / 420.5 | 0.0001 | **VERIFIED** |

## 5. Weak Scaling Workload Comparability & Composition Bias Audit

| Tier | CPUs (P) | Valid Windows | Eligible Flows | Flows / CPU | Dev vs P=1 (%) | Benign / DDoS Win | Mean Flows/Win | Min..Max Win Flows |
|---|---:|---:|---:|---:|---:|---|---:|---|
| `weak_p1` | 1 | 398 | 1,023,558 | 1,023,558.0 | +0.000% | 296 / 102 (25.63%) | 2,571.8 | 10..44,695 |
| `weak_p2` | 2 | 471 | 2,022,704 | 1,011,352.0 | -1.193% | 326 / 145 (30.79%) | 4,294.5 | 10..44,695 |
| `weak_p4` | 4 | 559 | 4,027,572 | 1,006,893.0 | -1.628% | 344 / 215 (38.46%) | 7,205.0 | 10..44,695 |
| `weak_p6` | 6 | 772 | 6,007,367 | 1,001,227.8 | -2.182% | 411 / 361 (46.76%) | 7,781.6 | 10..47,013 |
| `weak_p8` | 8 | 811 | 8,075,045 | 1,009,380.6 | -1.385% | 427 / 384 (47.35%) | 9,956.9 | 10..157,900 |
| `weak_p10` | 10 | 1305 | 10,003,107 | 1,000,310.7 | -2.271% | 896 / 409 (31.34%) | 7,665.2 | 10..165,288 |

## 6. Weak Scaling Performance Summary (Single Node `rdcn20`)

| Config | Tier | Mode | Ranks x Threads | Job ID | Flows / CPU | Mean Total (s) | Median Total (s) | Weak Eff Mean / Med (%) | Norm Thr Eff (%) | Throughput (M flows/s, Med) | Max-Rank / Agg RSS (MiB) | Status |
|---|---|---|---|---|---:|---:|---:|---|---|---:|---|---|
| `weak_seq_p1` | `weak_p1` | sequential | 1x1 | 194118 | 1,023,558 | 0.1122 | 0.1103 | 100.0% / 100.0% | 100.0% | 9.28 | 9.3 / 9.3 | **VERIFIED** |
| `weak_omp_p2` | `weak_p2` | openmp | 1x2 | 194120 | 1,011,352 | 0.1155 | 0.1128 | 97.1% / 97.8% | 96.0% | 17.94 | 13.4 / 13.4 | **VERIFIED** |
| `weak_omp_p4` | `weak_p4` | openmp | 1x4 | 194122 | 1,006,893 | 0.1207 | 0.1180 | 93.0% / 93.5% | 91.5% | 34.15 | 22.8 / 22.8 | **VERIFIED** |
| `weak_omp_p6` | `weak_p6` | openmp | 1x6 | 194124 | 1,001,228 | 0.1250 | 0.1225 | 89.8% / 90.0% | 87.8% | 49.03 | 32.9 / 32.9 | **VERIFIED** |
| `weak_omp_p8` | `weak_p8` | openmp | 1x8 | 194126 | 1,009,381 | 0.1431 | 0.1415 | 78.4% / 78.0% | 77.3% | 57.09 | 110.3 / 110.3 | **VERIFIED** |
| `weak_omp_p10` | `weak_p10` | openmp | 1x10 | 194128 | 1,000,311 | 0.1400 | 0.1376 | 80.1% / 80.2% | 78.3% | 72.68 | 146.6 / 146.6 | **VERIFIED** |
| `weak_mpi_p2` | `weak_p2` | mpi | 2x1 | 194130 | 1,011,352 | 0.1204 | 0.1199 | 93.2% / 92.0% | 92.0% | 16.86 | 140.7 / 281.4 | **VERIFIED** |
| `weak_mpi_p4` | `weak_p4` | mpi | 4x1 | 194132 | 1,006,893 | 0.1305 | 0.1310 | 86.0% / 84.2% | 84.5% | 30.73 | 140.3 / 561.4 | **VERIFIED** |
| `weak_mpi_p8` | `weak_p8` | mpi | 8x1 | 194134 | 1,009,381 | 0.1357 | 0.1327 | 82.7% / 83.1% | 81.6% | 60.85 | 88.0 / 704.4 | **VERIFIED** |
| `weak_mpi_p10` | `weak_p10` | mpi | 10x1 | 194136 | 1,000,311 | 0.1405 | 0.1393 | 79.8% / 79.2% | 78.0% | 71.82 | 89.2 / 891.8 | **VERIFIED** |
| `weak_hyb_p4_2x2` | `weak_p4` | hybrid | 2x2 | 194138 | 1,006,893 | 0.1291 | 0.1249 | 86.9% / 88.3% | 85.7% | 32.24 | 145.6 / 291.3 | **VERIFIED** |
| `weak_hyb_p8_2x4` | `weak_p8` | hybrid | 2x4 | 194140 | 1,009,381 | 0.1378 | 0.1362 | 81.4% / 81.0% | 80.3% | 59.28 | 191.5 / 382.9 | **VERIFIED** |
| `weak_hyb_p8_4x2` | `weak_p8` | hybrid | 4x2 | 194142 | 1,009,381 | 0.1454 | 0.1430 | 77.2% / 77.2% | 76.1% | 56.49 | 164.1 / 656.4 | **VERIFIED** |
| `weak_hyb_p10_2x5` | `weak_p10` | hybrid | 2x5 | 194144 | 1,000,311 | 0.1397 | 0.1375 | 80.3% / 80.2% | 78.5% | 72.75 | 209.7 / 419.5 | **VERIFIED** |

## 7. Parity Summary (`34/34` Active Jobs = `102/102` Repetitions PASS, Max Abs Float Error = `0.0`)

| Config | Class | Tier | Mode | Cores | Job ID | Rows | Features/Row | Passed Reps | Max Abs Error | Status |
|---|---|---|---|---:|---:|---:|---:|---|---:|---|
| `rep500k_seq_1x1` | PLANNED_MATRIX | `rep_500k` | sequential | 1 | 194041 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `rep_500k_openmp_n1_r1_t2` | EXTRA_HISTORICAL | `rep_500k` | openmp | 2 | 194045 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `rep_500k_mpi_n1_r2_t1` | EXTRA_HISTORICAL | `rep_500k` | mpi | 2 | 194047 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `rep500k_hyb_2x2` | PLANNED_MATRIX | `rep_500k` | hybrid | 4 | 194049 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `strong10m_seq_1x1` | PLANNED_MATRIX | `strong_10m` | sequential | 1 | 194053 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_omp_1x2` | PLANNED_MATRIX | `strong_10m` | openmp | 2 | 194055 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_omp_1x4` | PLANNED_MATRIX | `strong_10m` | openmp | 4 | 194058 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_omp_1x6` | PLANNED_MATRIX | `strong_10m` | openmp | 6 | 194061 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `rep500k_omp_1x4` | PLANNED_MATRIX | `rep_500k` | openmp | 4 | 194093 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `rep500k_mpi_4x1` | PLANNED_MATRIX | `rep_500k` | mpi | 4 | 194095 | 56 | 1680 | 3/3 | 0.0 | **PASS** |
| `strong10m_omp_1x8` | PLANNED_MATRIX | `strong_10m` | openmp | 8 | 194097 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_omp_1x10` | PLANNED_MATRIX | `strong_10m` | openmp | 10 | 194099 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_mpi_2x1` | PLANNED_MATRIX | `strong_10m` | mpi | 2 | 194101 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_mpi_4x1` | PLANNED_MATRIX | `strong_10m` | mpi | 4 | 194103 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_mpi_8x1` | PLANNED_MATRIX | `strong_10m` | mpi | 8 | 194105 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_mpi_10x1` | PLANNED_MATRIX | `strong_10m` | mpi | 10 | 194107 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_hyb_2x2` | PLANNED_MATRIX | `strong_10m` | hybrid | 4 | 194109 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_hyb_2x4` | PLANNED_MATRIX | `strong_10m` | hybrid | 8 | 194111 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_hyb_4x2` | PLANNED_MATRIX | `strong_10m` | hybrid | 8 | 194114 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `strong10m_hyb_2x5` | PLANNED_MATRIX | `strong_10m` | hybrid | 10 | 194116 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `weak_seq_p1` | PLANNED_MATRIX | `weak_p1` | sequential | 1 | 194118 | 398 | 11940 | 3/3 | 0.0 | **PASS** |
| `weak_omp_p2` | PLANNED_MATRIX | `weak_p2` | openmp | 2 | 194120 | 471 | 14130 | 3/3 | 0.0 | **PASS** |
| `weak_omp_p4` | PLANNED_MATRIX | `weak_p4` | openmp | 4 | 194122 | 559 | 16770 | 3/3 | 0.0 | **PASS** |
| `weak_omp_p6` | PLANNED_MATRIX | `weak_p6` | openmp | 6 | 194124 | 772 | 23160 | 3/3 | 0.0 | **PASS** |
| `weak_omp_p8` | PLANNED_MATRIX | `weak_p8` | openmp | 8 | 194126 | 811 | 24330 | 3/3 | 0.0 | **PASS** |
| `weak_omp_p10` | PLANNED_MATRIX | `weak_p10` | openmp | 10 | 194128 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `weak_mpi_p2` | PLANNED_MATRIX | `weak_p2` | mpi | 2 | 194130 | 471 | 14130 | 3/3 | 0.0 | **PASS** |
| `weak_mpi_p4` | PLANNED_MATRIX | `weak_p4` | mpi | 4 | 194132 | 559 | 16770 | 3/3 | 0.0 | **PASS** |
| `weak_mpi_p8` | PLANNED_MATRIX | `weak_p8` | mpi | 8 | 194134 | 811 | 24330 | 3/3 | 0.0 | **PASS** |
| `weak_mpi_p10` | PLANNED_MATRIX | `weak_p10` | mpi | 10 | 194136 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |
| `weak_hyb_p4_2x2` | PLANNED_MATRIX | `weak_p4` | hybrid | 4 | 194138 | 559 | 16770 | 3/3 | 0.0 | **PASS** |
| `weak_hyb_p8_2x4` | PLANNED_MATRIX | `weak_p8` | hybrid | 8 | 194140 | 811 | 24330 | 3/3 | 0.0 | **PASS** |
| `weak_hyb_p8_4x2` | PLANNED_MATRIX | `weak_p8` | hybrid | 8 | 194142 | 811 | 24330 | 3/3 | 0.0 | **PASS** |
| `weak_hyb_p10_2x5` | PLANNED_MATRIX | `weak_p10` | hybrid | 10 | 194144 | 1305 | 39150 | 3/3 | 0.0 | **PASS** |

## 8. Generated Plots

- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\strong_scaling_runtime_speedup.png`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\strong_scaling_runtime_speedup.pdf`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\strong_scaling_efficiency_throughput.png`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\strong_scaling_efficiency_throughput.pdf`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\memory_and_overhead_breakdown.png`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\memory_and_overhead_breakdown.pdf`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\weak_scaling_efficiency_throughput.png`
- `D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis\performance_plots\weak_scaling_efficiency_throughput.pdf`
