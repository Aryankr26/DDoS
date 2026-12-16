# 05 — HPC Implementation Audit

**Scope:** `final_Project/HPC_MPI_OpenMP/src/` — the four execution modes (sequential, OpenMP, MPI, hybrid), the feature kernel, the benchmark harness, and the cluster evidence.

**Verdict:** The OpenMP path is complete and measured to a high standard. The MPI and hybrid paths are **correct but unmeasured at scale**. No cluster performance claim in the repository is supported by cluster evidence.

---

## 1. Source inventory

| File | Bytes | Role |
|---|---:|---|
| `src/graph_features.cpp` | 12,025 | Feature kernel — graph construction + 30 features |
| `src/graph_features.hpp` | 2,185 | Kernel interface, `EdgeKey`, accumulator types |
| `src/graph_processor.cpp` | 40,434 | CLI, mode dispatch, four execution paths, benchmark output |
| `scripts/compile_cluster.sh` | 502 | Cluster build |
| `slurm/run_scaling.slurm` | 5,453 | Repetition driver, 3 reps per config |
| `tests/` | — | 4-unit C++ suite + Python parity tools |

SHA-256 values for the transferred smoke bundle are recorded in `PARAM_CLUSTER_READINESS.md` and matched at the remote end — meaning the audited source is bit-identical to what was compiled and run on PARAM Rudra. That closes a gap most projects leave open.

---

## 2. Mode dispatch — one concrete defect

`main()` decides the execution mode by scanning `argv` for bare tokens:

- `--mode sequential` → sequential ✅
- `--mode openmp` → OpenMP ✅
- `--mode mpi` → MPI ✅
- `--mode hybrid` → hybrid ✅
- `--mode=mpi` → **silently falls back to sequential**

The `--mode=value` form is the more idiomatic and more common CLI convention, and its failure is silent — no warning, no error, just a sequential run. If a benchmark driver is ever written with `--mode=mpi`, the job will complete successfully with plausible timing that is actually single-threaded. Severity **P2** because every committed script uses the space-separated form, so no existing result is contaminated; the risk is entirely forward-looking.

**Fix:** one line — accept both `--mode X` and `--mode=X`, and reject unknown mode strings rather than defaulting.

---

## 3. Feature kernel

The kernel is where the correctness of the entire project lives, and it is written with unusual care for a research artifact:

| Concern | Implementation | Assessment |
|---|---|---|
| Variance algorithm | Welford's online method | Numerically stable; correct choice over naive sum-of-squares |
| Accumulator width | `long double` for variance | Correct for values up to ~10⁹ |
| Counter overflow | `checked_add` on `uint64_t` | Explicit guards; would catch pathological inputs |
| Graph storage | `std::unordered_map` keyed by packed 64-bit `EdgeKey` | Avoids dense O(V²) adjacency; right for sparse traffic |
| Backward direction | Counters written on `dst→src` | Correct bidirectional semantics for CICFlowMeter data |
| Degree semantics | Self-loops counted in degree and `num_edges`, excluded from density numerator | Mathematically correct, and stated explicitly |
| Multiplicity | Repeated edges accumulate rather than overwrite | Required for weighted graph semantics |

Complexity per window is `O(m_w + |V_w| + |E_w|)` average case. The 64-bit `EdgeKey` packing of two IP addresses is collision-free for the address space in use, which the code relies on and documents.

**No discrepancy was found between `FEATURE_SPECIFICATION.md`, `FEATURE_EXTRACTION_METHOD.md`, and the implementation.** Given how often feature documentation drifts from code, this is worth stating positively.

---

## 4. Sequential and OpenMP paths

### 4.1 OpenMP design

- `#pragma omp parallel` over the valid-window index list
- **Thread-local `std::ifstream` handles** — necessary, since a shared stream would serialise on internal state
- **Pre-allocated result slots** at `result.lines[index]` — no locks, no critical section, deterministic output ordering
- Configurable runtime schedule: `static`, `dynamic`, `guided`
- Per-thread phase timers, reported as `*_worker_seconds`

The design is correct and lock-free. It also has exactly the bottleneck that design implies, and the project names it:

> `read_worker_seconds` grows from 1.05 s to 8.23 s as threads go 1 → 8 on `train`.

Concurrent `std::ifstream` reads saturate storage bandwidth. This is a real, quantified Amdahl term, and it explains why efficiency falls off faster than the kernel speedup suggests.

### 4.2 Measured results

All values are medians of 3 repetitions. Local hardware: Intel Core i5-11400, 6 physical cores / 12 logical, Windows, MinGW `g++ -std=c++17 -O2 -fopenmp`.

**Complete 45-run matrix — 3 splits × 5 configurations × 3 repetitions.**

### `train` — 50,053,230 flows / 3,176 windows

| Config | Wall (s) | E2E speedup | Kernel speedup | Efficiency | Flows/s | RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| seq | 3.927 | 1.000 | 1.000 | 100.0% | 12.75 M | 26.2 |
| 2T | 3.313 | 1.185 | 1.185 | 59.3% | 15.11 M | 42.2 |
| 4T | 2.045 | 1.920 | 1.926 | 48.0% | 24.47 M | 64.8 |
| 6T | 2.010 | 1.954 | 1.962 | 32.6% | 24.90 M | 80.6 |
| 8T | 1.766 | 2.223 | 2.239 | 27.8% | 28.34 M | 103.4 |

### `test` — 19,871,248 flows / 1,780 windows

| Config | Wall (s) | E2E speedup | Efficiency | Flows/s | RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| seq | 1.613 | 1.000 | 100.0% | 12.32 M | 15.7 |
| 2T | 0.950 | 1.697 | 84.8% | 20.91 M | 22.3 |
| 4T | 0.664 | 2.429 | 60.7% | 29.93 M | 32.5 |
| 6T | 0.609 | 2.649 | 44.2% | 32.65 M | 44.0 |
| 8T | 0.592 | 2.723 | 34.0% | 33.55 M | 52.9 |

### `external_validation` — 16,688,023 flows / 57,344 windows

| Config | Wall (s) | E2E speedup | Kernel speedup | Efficiency | Windows/s | RSS (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| seq | 6.142 | 1.000 | 1.000 | 100.0% | 9,337 | 91.3 |
| 2T | 4.038 | 1.521 | 1.550 | 76.1% | 14,201 | 93.2 |
| 4T | 1.899 | 3.234 | 3.568 | 80.8% | 30,193 | 94.5 |
| 6T | **1.807** | **3.400** | **3.793** | 56.7% | 31,741 | 96.3 |
| 8T | 2.299 | 2.671 | 2.882 | 33.4% | 24,941 | 97.2 |

### 4.3 What these numbers actually say

1. **Scaling is genuinely sublinear and the project says so.** Best efficiency anywhere is 84.8% (test, 2T). At 8T, efficiency is 27.8% on train and 34.0% on test.
2. **The external split scales best** (3.40× at 6T) because it has 57,344 small windows — better load balance and a much higher ratio of compute to I/O per window. It then **regresses at 8T** (2.299 s vs 1.807 s). Negative scaling is reported, not hidden.
3. **Memory scales worse than linearly**: 26.2 → 103.4 MiB (3.94× for 2.22× speedup) on train. Each thread holds its own stream and accumulator state. At 8 threads this is the dominant cost driver after I/O.
4. **Kernel speedup consistently exceeds end-to-end speedup**, correctly separating parallelised compute from serialised read/write phases.
5. **Repetition variance is recorded**: train 6T has stdev 0.350 s on a 2.010 s median — a 17% coefficient of variation. That is a noisy configuration, and publishing the stdev rather than a cherry-picked run is the right call.

---

## 5. MPI path

### 5.1 Design

| Aspect | Implementation | Assessment |
|---|---|---|
| Init | `MPI_Init_thread(..., MPI_THREAD_FUNNELED, ...)` | Correct for rank-level parallelism without intra-rank threads |
| Partitioning | `assign_by_flow_count` — LPT greedy, descending flow_count | Correct choice: heavy DDoS windows dominate runtime, so flow-count-proportional LPT is well matched to the cost model |
| Work unit | Whole window | Avoids cross-rank window merging entirely |
| Output | Per-rank `.rankX.part` files | Simple, debuggable, no collective I/O complexity |
| Sync | `MPI_Barrier` before merge | Required for timing correctness |
| Aggregation | `MPI_Reduce` over max timings and RSS | Correct — max, not sum, for peak metrics |
| Merge | Rank 0, deterministic sort by `window_index` | Reproducible output ordering |

LPT partitioning by flow count is materially better than round-robin here. Because `graph_build_worker_seconds` correlates strongly with flow count (heavy windows carry 30,000–50,000 flows versus benign windows at tens), flow-count LPT directly minimises makespan. The design notes this and the choice is justified rather than arbitrary.

### 5.2 Verification status

| Evidence | Result |
|---|---|
| Real-smoke MPI, 2 ranks, job `192924` | COMPLETED `0:0` |
| Real-smoke parity | 14 windows × 41 columns, 420 numeric values, `max_abs_float_error = 0.0` |
| Synthetic MPI, 2 ranks, job `192922` | COMPLETED `0:0` |
| Synthetic parity | 4 windows, 120 numeric values, `0.0` |
| Unique window indices, no omissions/duplicates | Passed |

**Conclusion: MPI produces byte-identical features to sequential.** Correctness is established beyond reasonable doubt.

**But:** two ranks, 605 flows, and 14 windows is a correctness fixture, not a benchmark. There is **no MPI speedup measurement in the repository**. The project states this itself: "Smoke timings are not performance evidence."

---

## 6. Hybrid path

Same partitioning scheme plus intra-rank OpenMP pools, verified on 2 ranks × 2 threads (jobs `192923`, `192925`), same `0.0` parity on 120 and 420 numeric values.

The hybrid mode guard is a real constraint worth noting: hybrid 1-core and 2-core points are rejected as infeasible, so the smallest valid hybrid configuration is 4 cores (2 ranks × 2 threads). The scaling matrix reflects this correctly — hybrid runs at 4/6/8/10 cores as 2×2, 2×3, 2×4, 2×5.

**Same verdict as MPI: correct, unmeasured.**

---

## 7. Cluster evidence

### 7.1 Environment (verified, not assumed)

| Property | Value |
|---|---|
| Cluster | PARAM Rudra, `paramrudra.cdacdelhi.in` |
| Node | `rdcn20` |
| CPU | 2 × Intel Xeon Gold 6240R @ 2.40 GHz, 24 cores/socket, 48 cores/node |
| Memory | 192,032 MB |
| Topology | 2 sockets, 24 cores/socket, 1 thread/core |
| Compiler | GCC 12.3.0 |
| MPI | Open MPI 4.1.5 |
| Slurm | 23.11.5 |
| Account / QOS | `cdacd` / `chuk_delhi` |
| Per-job cap | `MaxTRESPerJob=cpu=10`, wall 12:00:00 |
| Partition | `cpu` (36 nodes UP) |

### 7.2 Jobs actually run

8 completed, 6 failed, from `sacct_smoke_jobs.psv`:

| Jobs | Fixture | Outcome |
|---|---|---|
| `192905–192906` | synthetic seq/OMP | **FAILED 1:0** — CRLF header → `Manifest missing field label` |
| `192907–192908` | synthetic MPI/hybrid | **FAILED 1:0** — Open MPI via `srun` without PMIx |
| `192909–192910` | real seq/OMP | COMPLETED 0:0 |
| `192911–192912` | real MPI/hybrid | **FAILED 1:0** — PMIx |
| `192920–192925` | synthetic + real, all modes | COMPLETED 0:0 |

The failure mode is informative and reflects well on the process: CRLF line endings in a transferred manifest broke field parsing, and `srun` needed explicit `--mpi=pmix_v4`. Both are classic cluster-portability bugs. Both were diagnosed from logs, fixed, and **rerun to green** rather than worked around.

### 7.3 What is not there

All 19 planned scaling configurations are `BLOCKED`:

- Shared `/home` (25 TiB) at 100% capacity, 1–5 MiB free
- `/scratch` (120 TiB free) `drwx--x--x root:root`, not user-writable
- 24 MiB representative probe failed at `fsync` with `ENOSPC`
- `MaxTRESPerJob=cpu=10` caps any future study at 10 cores even after storage is resolved

Scheduler resource shapes for all 19 configurations **were** validated with `sbatch --test-only`, including two-node MPI (10 ranks, 5/node) and two-node hybrid (2 ranks, 1/node × 5 threads). That is preparation, not execution.

---

## 8. Legacy cluster results — explicitly out of scope

Jobs `191389–191674` ran a **different pipeline** (raw CSV → 19 columns) and are correctly excluded from current claims:

| Legacy group | Seq (s) | OMP-8 | MPI-8 | Hybrid-4×2 |
|---|---:|---:|---:|---:|
| `191626–191628` | 32.088 | 19.037 | 7.833 | 9.963 |
| `191670/72/73` | 32.608 | 19.890 | 7.726 | 10.638 |

These are the only multi-rank timings in the repository. They show legacy MPI at 8 ranks reaching ~4.1× over legacy sequential — a plausible result — but they **must not** be quoted as current-pipeline speedups. `LIMITATIONS.md` §8 and `PARAM_CLUSTER_READINESS.md` both say exactly this, and the phrase "deliberately excluded from current-project plots and tables" appears verbatim.

**This is the single most disciplined decision in the project.** The easiest way to make the project look finished would have been to present these numbers as the cluster scaling study. The project refuses.

---

## 9. Deviations from the presentation deck

Slide 5 states: *"Multiple nodes or GPUs are not assumed."*

The implementation goes further than the deck requires: MPI and hybrid code exists and is correctness-verified across ranks. The deck's assumption is contradicted in the project's favour — it under-promised. Worth recording because it changes how the absent multi-node *performance* evidence should be read: the deck never promised it, so its absence is a gap against the synopsis text, not against the deck.

---

## 10. Summary table

| Component | Implemented | Correctness verified | Performance measured | Cluster-verified |
|---|---|---|---|---|
| Sequential | ✅ | ✅ unit tests, NetworkX, parity | ✅ 3 reps × 3 splits | ❌ (smoke only) |
| OpenMP | ✅ | ✅ 0.0 error, all thread counts | ✅ 45 runs | ❌ (smoke only) |
| MPI | ✅ | ✅ 0.0 error, 2 ranks | ❌ **none** | ❌ **none** |
| Hybrid | ✅ | ✅ 0.0 error, 2 ranks × 2T | ❌ **none** | ❌ **none** |
| LPT partitioning | ✅ | ✅ deterministic merge | ❌ | ❌ |
| Benchmark harness | ✅ | ✅ 3 reps, full metadata | ✅ local | ❌ |
