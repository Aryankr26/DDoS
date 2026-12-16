# 09 — Performance and Scaling Audit

**Verdict:** The local OpenMP scaling study is well-executed and honestly reported. The performance claims are internally consistent, traceable to a 45-row results file, and bounded by stated hardware. The **cluster scaling claim is unsupported** — no MPI or hybrid performance measurement exists at any scale.

---

## 1. Measurement protocol

| Property | Value |
|---|---|
| Repetitions | 3 per configuration |
| Reported statistic | median (plus min, max, stdev) |
| Configurations | sequential 1T; OpenMP 2/4/6/8T |
| Splits | train, test, external_validation |
| Total runs | **45** |
| Hardware | Intel Core i5-11400, 6 physical cores / 12 logical, Windows |
| Compiler | MinGW `g++ -std=c++17 -O2 -fopenmp` |
| Schedule | `static` |
| Peak memory source | `/proc/self/status` `VmHWM` |
| Phase scope label | `elapsed_wall` for sequential; `worker_sums_plus_elapsed_wall` for OpenMP |

Two protocol details deserve credit:

1. **Worker-summed phase times are labelled as such.** Summing per-thread phase timers across threads produces a number larger than wall time, and presenting it as "elapsed" would be wrong. The `phase_measurement_scope` column makes the distinction explicit per row. `PARAM_CLUSTER_READINESS.md` reinforces it: "Worker-summed phase measurements must not be labeled elapsed phase wall time."
2. **The OS is not a quiet real-time system.** Windows scheduling noise is real, and the stdev column exposes it rather than hiding it (train 6T: stdev 0.350 s on a 2.010 s median — 17% CoV).

---

## 2. Speedup and efficiency — complete picture

| Split | Config | Wall (s) | E2E speedup | Kernel speedup | Efficiency | Runtime reduction |
|---|---|---:|---:|---:|---:|---:|
| train | seq | 3.927 | 1.000 | 1.000 | 100.0% | 0.0% |
| train | 2T | 3.313 | 1.185 | 1.185 | 59.3% | 15.6% |
| train | 4T | 2.045 | 1.920 | 1.926 | 48.0% | 47.9% |
| train | 6T | 2.010 | 1.954 | 1.962 | 32.6% | 48.8% |
| train | 8T | 1.766 | **2.223** | 2.239 | 27.8% | 55.0% |
| test | seq | 1.613 | 1.000 | 1.000 | 100.0% | 0.0% |
| test | 2T | 0.950 | 1.697 | 1.710 | **84.8%** | 41.1% |
| test | 4T | 0.664 | 2.429 | 2.467 | 60.7% | 58.8% |
| test | 6T | 0.609 | 2.649 | 2.693 | 44.2% | 62.3% |
| test | 8T | 0.592 | **2.723** | 2.771 | 34.0% | 63.3% |
| external | seq | 6.142 | 1.000 | 1.000 | 100.0% | 0.0% |
| external | 2T | 4.038 | 1.521 | 1.550 | 76.1% | 34.3% |
| external | 4T | 1.899 | 3.234 | 3.568 | **80.8%** | 69.1% |
| external | 6T | 1.807 | **3.400** | **3.793** | 56.7% | 70.6% |
| external | 8T | 2.299 | 2.671 | 2.882 | 33.4% | 62.6% |

**Best result:** 3.400× end-to-end on external validation at 6 threads. **Best efficiency:** 84.8% on test at 2 threads. **Worst:** negative scaling on external 8T (2.299 s vs 1.807 s at 6T).

---

## 3. Amdahl decomposition — audit-derived

The repository reports speedup and efficiency but does not fit a serial fraction. This audit derives it from the measured 8-thread point using `1/S = (1−f)/p + f`:

| Split | Speedup @8T | Serial fraction `f` | Theoretical max speedup |
|---|---:|---:|---:|
| train | 2.223 | **37.1%** | 2.69× |
| test | 2.723 | **27.7%** | 3.61× |
| external (@6T) | 3.400 | **15.3%** | 6.54× |

Train's ceiling of 2.69× is being approached (2.223× achieved). The external split's ceiling is 6.54× but it collapses at 8T, so contention — not the serial fraction — becomes the binding constraint above 6 threads.

### 3.1 Phase-level attribution (train, reconciled)

Per-thread phase times derived from worker sums ÷ thread count:

| Phase | seq (s) | 8T per-thread (s) | Phase speedup | Notes |
|---|---:|---:|---:|---|
| read | 1.052 | 1.028 | **1.02×** | **No parallel speedup at all** |
| graph build | 2.576 | 0.566 | **4.55×** | Scales well (57% efficiency) |
| feature extraction | 0.0046 | 0.0016 | 2.9× | Negligible absolute cost |
| output write | 0.0064 | 0.0037 | 1.7× | Negligible |

Sum of 8T per-thread phases = 1.596 s, against a measured `processing_wall` of 1.741 s — a 0.15 s (8.4%) unattributed overhead. That reconciles.

**This is the single most useful performance finding in the project, and it is not stated in the reports explicitly:**

- Graph construction is the actual work, and it parallelises at **4.55× on 8 threads**.
- Feature extraction is **0.1% of runtime** (4.6 ms). The project's title emphasises "parallel feature extraction," but feature extraction is not the bottleneck — graph construction is.
- **I/O does not parallelise.** `read_worker_seconds` rises 1.05 → 8.23 s, meaning each thread pays roughly the full per-thread read cost. Aggregate read time is essentially flat at ~1.03 s whether 1 thread or 8.

That last point is the whole Amdahl story. A 27% serial-equivalent I/O term on a 3.9 s baseline caps train at 2.69×, and it is caused by **concurrent `std::ifstream` handles contending for storage bandwidth**, not by any awkward sequential code. The reports do name I/O contention as a cause; they do not quantify it as "read phase achieves 1.02× speedup," which is the sharper statement.

### 3.2 Actionable implication

The highest-leverage optimisation is not more threads on graph building — it already reaches 57% efficiency. It is **one read, many consumers**: a single pass that memory-maps or streams the binary once and distributes windows to threads, instead of N threads each opening the file. The `HPCFLOW1` format is already fixed-stride and streamable, so this is achievable. Expected effect: the 1.05 s read term collapses toward the I/O device limit, lifting train's Amdahl ceiling from 2.69× toward roughly 5×.

---

## 4. Throughput

| Split | seq | best | Improvement |
|---|---:|---:|---:|
| train (flows/s) | 12.75 M | 28.34 M @8T | 2.22× |
| test (flows/s) | 12.32 M | 33.55 M @8T | 2.72× |
| external (windows/s) | 9,337 | 31,741 @6T | 3.40× |

Absolute throughput is limited by single-socket workstation hardware and by the read bottleneck. These are not cluster numbers and must not be presented as such.

---

## 5. Memory scaling — the second-order cost

| Split | seq RSS | max RSS | Ratio | Speedup at that point |
|---|---:|---:|---:|---:|
| train | 26.2 MiB | 103.4 MiB @8T | **3.95×** | 2.22× |
| test | 15.7 MiB | 52.9 MiB @8T | 3.37× | 2.72× |
| external | 91.3 MiB | 97.2 MiB @8T | 1.07× | 2.67× |

Memory grows **faster than speedup** on train and test (3.95× memory for 2.22× speedup). Cause: each thread holds its own `std::ifstream`, buffer, and accumulator set. External validation is nearly flat in memory (1.07×) because its windows are small and numerous — memory per thread is dominated by fixed stream buffers rather than window state.

At 8 threads on train, 103 MiB is still trivial. But the ratio is the relevant engineering signal: if the workload were 100× larger per window, this scaling would become a real constraint well before thread count exhausted the cores.

---

## 6. The external 8-thread regression

| Config | Wall (s) | vs 6T |
|---|---:|---:|
| 6T | 1.807 | — |
| 8T | 2.299 | **+27% slower** |

This is reported, not hidden, and the stated cause is SMT oversubscription plus I/O contention. Analysis from the data supports it: i5-11400 has 6 physical cores and 12 logical. At 8 threads, 2 threads share physical cores with 6, and the workload is memory-latency bound, so SMT siblings contend for the same load/store units and cache. Once the compute is latency-bound rather than throughput-bound, adding logical threads past the physical core count makes throughput worse.

The absence of a 10-thread local point means the local curve stops at the knee. That is fine — the local machine only has 6 physical cores, and running 10 threads would only deepen the regression.

---

## 7. Cluster performance — the missing half

| What the synopsis expects | What exists |
|---|---|
| Sequential baseline on cluster | ❌ |
| OpenMP on cluster | ❌ |
| MPI on cluster (2/4/6/8/10 ranks) | ❌ |
| Hybrid on cluster (4/6/8/10 cores) | ❌ |
| Multi-node MPI (2 nodes × 5 ranks) | ❌ |
| Speedup / efficiency / throughput on cluster | ❌ |

The only cluster runs are correctness smoke tests: 605 flows / 14 windows (real) and 14 flows / 4 windows (synthetic). Those take milliseconds. The project states repeatedly that "smoke timings are not performance evidence."

**All 19 planned configurations are `BLOCKED`:** `/home` at 100% (1–5 MiB free), `/scratch` not writable, 24 MiB probe failed at `fsync` with `ENOSPC`, `MaxTRESPerJob=cpu=10`.

### 7.1 Legacy cluster timings — present but correctly excluded

The repository *does* contain real multi-rank cluster timings from the legacy pipeline:

| Legacy group | Seq (s) | OMP-8 | MPI-8 | Hybrid-4×2 | MPI speedup |
|---|---:|---:|---:|---:|---:|
| `191626–191628` | 32.088 | 19.037 | 7.833 | 9.963 | ~4.10× |
| `191670/72/73` | 32.608 | 19.890 | 7.726 | 10.638 | ~4.22× |

These would be the strongest performance evidence in the repository — legacy MPI at 8 ranks reaching ~4.1× over 8-thread OpenMP's ~1.7×. They are excluded from current claims by explicit decision, on the correct grounds that they describe different feature definitions from a different code path.

**The audit agrees with the exclusion and records the cost of it:** the project's honest scoping decision is also the reason its best cluster numbers cannot be cited.

---

## 8. Were claims ever overstated?

Checked systematically. **No.**

| Claim type | Assessment |
|---|---|
| Speedup values | Match `benchmark_summary.csv` exactly |
| Efficiency values | Match, computed as speedup/p per the deck's formula |
| Throughput values | Match |
| Memory values | Match peak RSS |
| "Full-data" qualifier | Used correctly; 62,300 windows is the full valid set |
| Smoke vs benchmark distinction | Maintained in every document examined |
| Legacy vs current distinction | Maintained in two documents |
| Hardware attribution | Local workstation stated every time a local number appears |
| GPU speedup | Reported as 1.077×, not inflated |

`experiment_log` and `PERFORMANCE_ANALYSIS.md` were checked for the common failure mode of quietly rounding a 2.22× into "over 2×" and then into "3×" in a summary. That drift is not present.

---

## 9. Summary

| Dimension | Assessment |
|---|---|
| Protocol quality | **Strong** — 3 reps, median + stdev, labelled phase scope |
| OpenMP scaling evidence | **Strong** — 45 runs, both speedup definitions, honest bottlenecks |
| Amdahl analysis | **Absent from reports**, derived by this audit (37.1% / 27.7% / 15.3% serial) |
| Bottleneck identification | **Accurate** — I/O contention and tail imbalance correctly named |
| Actionable optimisation | **Identifiable and unstated** — single-pass read would raise the ceiling materially |
| Memory scaling | **Measured** — 3.95× memory for 2.22× speedup on train |
| MPI/hybrid performance | **Entirely absent** |
| Cluster performance | **Blocked externally**, handled correctly |
| Claim accuracy | **High** — no overstatement found |
