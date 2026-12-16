# Experiment log

## Local full-data CPU runs

All measurements below were taken on the local Windows/MSYS2 environment.
They are single-run observations, not cluster results or statistically
repeated benchmarks. `total wall` is the end-to-end measurement from the
processor. OpenMP phase worker sums are aggregate worker time and can exceed
wall time; they are not used as speedup denominators.

| Split | Mode | Threads | Eligible flows | Valid windows | Total wall (s) | Throughput (flows/s) | Peak RSS (bytes) |
|---|---|---:|---:|---:|---:|---:|---:|
| Train | Sequential | 1 | 50,053,230 | 3,176 | 4.0221 | 12,444,638 | 29,085,696 |
| Train | OpenMP | 4 | 50,053,230 | 3,176 | 2.2829 | 21,924,817 | 67,170,304 |
| Test | Sequential | 1 | 19,871,248 | 1,780 | 1.7450 | 11,387,471 | 16,220,160 |
| Test | OpenMP | 4 | 19,871,248 | 1,780 | 0.8924 | 22,268,074 | 33,030,144 |
| External validation | Sequential | 1 | 16,688,023 | 57,344 | 5.3892 | 3,096,563 | 95,633,472 |
| External validation | OpenMP | 4 | 16,688,023 | 57,344 | 4.3556 | 3,831,368 | 98,414,592 |

Throughput uses eligible flows divided by end-to-end wall time. These timings
are useful for local execution checks only; hardware, I/O cache state, compiler
and scheduling differ from PARAM. The OpenMP and sequential measurements are
not repeated enough for stable performance claims.

The implementation separately records manifest parsing, input-read worker
time, graph-build worker time, feature-extraction worker time, processing wall
time, output time, overall wall time, and peak RSS. See
`results_full/benchmark_results.csv` for the raw measurements.

## Correctness

- C++ graph-feature unit tests: passed.
- Full sequential outputs: train 3,176 rows, test 1,780 rows, external
  validation 57,344 rows.
- Independent NetworkX sample: 20 valid windows per split, 600 feature values
  checked per split (30 features/window); all identifiers/labels and integer
  features matched exactly. Maximum absolute floating errors were `7.28e-12`,
  `5.69e-14`, and `5.83e-11`, respectively.
- Full OpenMP parity: all output rows compared against sequential; exact
  identifiers, labels, integer values, and floating-point values in each split.
- Invalid windows are present in manifests but intentionally omitted from the
  feature CSV outputs.

## PARAM follow-up

The 10-file current-pipeline smoke bundle was selectively transferred to
`/home/amitkumar/hpc_cluster/current_30_feature_smoke` after the user-approved
10 MiB write/fsync/size-check passed and its temporary file was removed. The
initial transfer's ten remote sizes and SHA-256 hashes matched the local
manifest. After initial failures, the user separately approved fixes for
Python 3.6.8, LF-only manifests, the comparison script, and the site's
`pmix_v4` Slurm launcher. The final smoke code/data set is 10 files /
115,000 bytes, with all current hashes verified. Workspace usage after run
outputs and parity reports was 518,756 bytes.

GCC 12.3/Open MPI 4.1.5 compiled the sequential/OpenMP and MPI-capable
executables. Actual smoke job outcomes:

| Job IDs | Fixture/mode | State / exit code |
|---|---|---|
| 192905-192906 | Synthetic sequential/OpenMP, initial | FAILED / 1:0 (CRLF manifest header) |
| 192907-192908 | Synthetic MPI/Hybrid, initial | FAILED / 1:0 (PMI launch integration) |
| 192909-192910 | Real sequential/OpenMP | COMPLETED / 0:0 |
| 192911-192912 | Real MPI/Hybrid, initial | FAILED / 1:0 (PMI launch integration) |
| 192920-192921 | Synthetic sequential/OpenMP retries | COMPLETED / 0:0 |
| 192922-192923 | Synthetic MPI/Hybrid retries | COMPLETED / 0:0 |
| 192924-192925 | Real MPI/Hybrid retries | COMPLETED / 0:0 |

Real runs 192909, 192910, 192924, and 192925 match the preserved sequential
reference: 14 eligible windows, 41 columns, 420 numeric feature values per
run, maximum absolute float error 0.0. Synthetic MPI/OpenMP/Hybrid runs
192921-192923 match synthetic sequential 192920: four eligible windows, 41
columns, 120 numeric feature values per run, maximum absolute float error
0.0. All rows were unique by window index. The comparer enforces exact
metadata and integers and `1e-12` float tolerances. JSON parity reports are
under the remote `results_cluster/validation/`; Slurm stdout/stderr are
`graph-scale-<jobid>.out/.err`. Smoke timings are not performance evidence.

A larger local benchmark input was sliced from the already prepared train
binary and existing sequential reference: 20 complete windows, 392,515 flows,
10 benign and 10 DDoS windows, binary size 18,840,752 bytes. Exact source
record slices, manifest offsets, and 41-column reference rows passed local
validation. The 5-file transfer candidate is 18,866,132 bytes. The user
authorized a 24 MiB bounded probe and conditional transfer; the probe failed
at fsync with `No space left on device`, its exact temporary file was removed,
and no representative file was transferred. Latest `df -Pk` reports
1,024 KiB free; per-user quota remains unknown. The 4.35 GB payload remains
prohibited. No scaling benchmark, speedup, or plot is yet claimed.

Do not treat earlier DDoS project job results as validation or performance
evidence for this pipeline. The exact transfer hashes, dry-run requests, and
remaining approval-gated procedure are in `PARAM_CLUSTER_READINESS.md`.

### Compatibility audit of the earlier cluster project

The saved `D:\HPC\hpc_cluster` source consumes raw CSVs and emits 19 columns
(3 metadata/target plus 16 graph features); the current pipeline consumes
`HPCFLOW1` v1 48-byte records with a manifest and emits 41 columns (11
metadata plus 30 numeric features). Its previous CPU/OpenMP/MPI/Hybrid
outputs cannot validate or benchmark the current pipeline. Historical jobs
191389/191390 and 191404/191405 demonstrate site/toolchain execution only;
191626-191628 and 191670/191672/191673 are legacy representative-subset
measurements, not current results.

The latest inventory describes eight representative raw CSVs, but the
archived benchmark report describes a nine-file, 36,062,303-flow subset. Treat
that as an unresolved file-level discrepancy. These legacy artifacts remain
separate from the current smoke evidence. See `PARAM_CLUSTER_READINESS.md` for
verified hashes and exact gated procedure.

---

## PARAM Rudra Staged Cluster Campaign (`results_cluster_staged`, 2026-12-16)

Executed on PARAM Rudra compute node **`rdcn20`** (`2 x Intel Xeon Gold 6240R @ 2.40GHz`, `48` physical cores, GCC `12.3.0`, Open MPI `4.1.5`, Slurm `cdacd`/`chuk_delhi`, single-node `N=1`). All `12` staged SHA-256 checksums (`cluster_stage_minimal/staged_checksums.sha256`, CRLF normalized in memory) passed before execution.

- **Archive & Coverage:** `results_cluster_staged.tar.gz` (SHA-256 `2a31b30b631d7d405fe83bdc32ed80ddfd3a0eb6d5a195466e02372668829cf2`), `34` completed jobs × `3` repetitions = **`102` repetition rows** with `0` failures and `102/102` parity PASS (`max_abs_float_error = 0.0`), plus `1` accounted failed historical job (`194062`, OpenMP `1x8`, `FAILED` `exit 2:0`, `CORE_COUNT=6 != SLURM allocation (1 x 8 = 8)`, rerun cleanly as `194097`).
- **Scope & Extra Runs:** `32` planned single-node matrix configurations (`rep_500k` 4 modes, `strong_10m` 14 configs, `weak_p1..weak_p10` 14 configs) + `2` extra historical 2-CPU correctness runs (`194045` `rep_500k` OpenMP `1x2`, `194047` `rep_500k` MPI `2x1`). **Zero multi-node runs (`nodes >= 2`) and zero full `89.4M`-flow cluster runs were executed.**
- **Key Measured `strong_10m` (`10,003,107` flows, `1,305` windows) End-to-End Highlights (`cpp_total_wall_seconds`):**
  - Sequential `1x1` (`194053`): mean `1.0122s`, median `0.9946s`, `10.06M` flows/s (median), `21.0 MiB` RSS.
  - Pure MPI `10x1` (`194107`): mean `0.1394s` (**`7.26x`** mean / `7.19x` median E2E speedup, **`8.00x`** median kernel speedup, `72.32M` flows/s median, LPT imbalance `0.0006%`, `88.7 MiB` max-rank / `887.3 MiB` aggregate upper bound, `+0.599s` launcher overhead).
  - OpenMP `1x10` (`194099`): mean `0.1406s` (**`7.20x`** mean / `7.19x` median E2E speedup, `7.64x` median kernel, `72.29M` flows/s, `148.4 MiB` total RSS, `+0.117s` launcher overhead -> fastest true wall-clock incl. wrapper `0.2577s`).
  - Hybrid `2x5` (`194116`): mean `0.1415s` (**`7.15x`** mean / `7.16x` median E2E speedup, `7.89x` median kernel, `72.05M` flows/s, LPT imbalance `0.0001%`, `210.3 MiB` max-rank / `420.5 MiB` aggregate bound, `+0.570s` launcher overhead).
- Full tables & plots: `reports/cluster_analysis/HPC_PERFORMANCE_ANALYSIS.md`, `HPC_BENCHMARK_MASTER_RESULTS.csv`, `HPC_STRONG_SCALING.csv`, `HPC_WEAK_SCALING.csv`, `HPC_PARITY_SUMMARY.csv`, `HPC_WEAK_WORKLOAD_AUDIT.csv`, and `reports/cluster_analysis/performance_plots/`.
