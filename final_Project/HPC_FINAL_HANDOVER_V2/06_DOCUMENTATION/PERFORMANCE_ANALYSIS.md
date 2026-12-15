# Performance Analysis

## 1. Local Full-Data OpenMP Scaling Behavior

Measured across 3 repetitions per configuration on an Intel Core i5-11400 (6 physical cores, 12 logical threads, Windows/MinGW `g++ -O2 -fopenmp`):

1. **Best Speedup on High-Window-Count Workloads (`external_validation`):**
   - `external_validation` (57,344 valid windows, ~291 flows/window average) scaled from `6.142s` (1T) to `1.807s` (6T), achieving **`3.40x` end-to-end speedup** (`3.79x` kernel speedup, `70.6%` runtime reduction, `31,741` windows/s).
   - At 8 threads (exceeding the 6 physical cores via SMT/Hyper-Threading), end-to-end time **regressed** to `2.299s` (`2.67x` speedup, `33.4%` efficiency). This demonstrates negative scaling from SMT execution-unit sharing, OS page-cache/I/O contention, and concurrent `std::unordered_map` allocations.

2. **Load Imbalance & I/O Contention on Skewed Heavy Windows (`train` and `test`):**
   - `train` (50.05M flows across 3,176 windows, average 15,760 flows/window with heavy DDoS burst windows) reached **`2.22x` speedup at 8T** (`3.927s -> 1.766s`, `28.34M` flows/s, `55.0%` runtime reduction), while `test` reached **`2.72x` at 8T** (`1.613s -> 0.592s`, `33.55M` flows/s).
   - Notice `read_worker_seconds` on `train` jumped from `1.048s` (1T) to `8.225s` (8T): simultaneous `std::ifstream` seeks/reads from 8 threads saturate disk/OS-cache bandwidth and serialize behind OS I/O locks.
   - Furthermore, `--schedule static` divides windows evenly by count rather than `flow_count`. When a few huge DDoS windows cluster onto one thread's static slice in `train`, tail latency limits parallel efficiency (`48.0%` at 4T, `32.6%` at 6T). Using `--schedule dynamic` or `--schedule guided` (or sorting windows by descending `flow_count` as the MPI LPT allocator already does) is a clear optimization target for future cluster scaling.

3. **Memory Footprint:**
   - Peak RSS remains compact across all runs: `26.2–103.4 MiB` on `train` (50M flows), `15.7–52.9 MiB` on `test` (19.9M flows), and `91.3–97.2 MiB` on `external_validation` (57,344 windows; dominated by pre-allocated `std::vector<std::string> lines` of size 72,170).

## 2. PARAM Rudra Cluster Observations & Bottlenecks

- On PARAM Rudra (`rdcn20`, dual-socket Xeon Gold 6240R, 48 physical cores/node), Open MPI 4.1.5 emitted `OpenFabrics mlx5_0` warnings during single-node smoke jobs `192922–192925` (`graph-scale-*.err`) before falling back cleanly and completing `0:0`.
- Smoke rank-workload logs confirm `assign_by_flow_count` balanced the 605 real-smoke flows across 2 ranks as `303` flows / `7` windows (rank 0) and `302` flows / `7` windows (rank 1) — `<0.2%` flow imbalance!
- Full-data and representative cluster scaling remain **blocked** by shared `/home` storage exhaustion (`1–5 MiB` free) and non-writable `/scratch`, so no cluster speedup or multi-node InfiniBand scaling numbers are claimed.
