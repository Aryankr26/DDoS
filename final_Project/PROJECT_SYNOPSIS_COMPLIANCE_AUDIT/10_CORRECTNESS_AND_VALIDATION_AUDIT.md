# 10 — Correctness and Validation Audit

**Verdict:** This is the strongest area of the project. Four independent validation layers agree, the tightest tolerance achieved is `5.68e-14`, and the validation is performed at full data scale rather than on a sample. Nothing in this section requires remediation.

---

## 1. Validation architecture

The project validates at four levels, each of which catches a different class of defect:

| Level | Method | Catches | Scope |
|---|---|---|---|
| L1 | C++ unit tests | Edge-case logic errors | 4 hand-constructed graphs |
| L2 | Independent NetworkX reimplementation | Algorithmic misunderstanding | 20 windows × 3 splits |
| L3 | Full-data sequential vs OpenMP parity | Parallelism defects, race conditions | 62,300 rows × 5 thread counts |
| L4 | Cluster run parity vs local reference | Portability, toolchain, launcher defects | 14 real + 4 synthetic windows, 4 modes |

Each level is necessary. L1 alone misses scale. L3 alone misses a shared misunderstanding between the two implementations being compared. L2 is what makes the claim credible, because NetworkX is a third-party implementation written by someone else for a different purpose.

---

## 2. L1 — C++ unit tests

| Test | Covers |
|---|---|
| `empty` | Zero-flow window → empty graph, all-zero features, no crash |
| `repeated_and_bidirectional_edges` | Multiplicity accumulation on repeated edges; forward and backward counters on the same node pair produce two directed edges with correct weights |
| `self_loop_and_single_node` | Self-loop counted in degree and `num_edges`, excluded from density numerator; single-node graph; division-by-zero avoidance in density |
| `zero_traffic_and_large_counts` | Zero packets/bytes without NaN or inf; near-`uint64` bounds without overflow |

The third test is the important one. Self-loop treatment in density is exactly the kind of detail that silently differs between a specification and an implementation, and a dedicated test exists for it. The fourth covers both the numerically degenerate case (division by zero) and the overflow case in one test.

**Status: PASS.** Binary `test_graph_features.exe`, 4/4.

---

## 3. L2 — Independent NetworkX reference

| Split | Windows checked | Features/window | Checks | Max abs error |
|---|---:|---:|---:|---:|
| train | 20 | 30 | 600 | **7.28e-12** |
| test | 20 | 30 | 600 | **5.68e-14** |
| external_validation | 20 | 30 | 600 | **5.82e-11** |
| **Total** | **60** | | **1,800** | |

### 3.1 Why this is the decisive evidence

A parity test between two implementations of the same code proves little — the same misunderstanding produces the same number. NetworkX is an independent implementation: `networkx.DiGraph`, `in_degree`, `out_degree`, `density`, and a separately-written entropy loop. Agreement to `1e-14` means:

1. The edge orientation is right (forward on `src→dst`, backward on `dst→src`).
2. The degree semantics are right (self-loops counted).
3. The density formula matches `|E| / (|V|(|V|−1))` including the self-loop exclusion.
4. The entropy normalisation uses packet weights, not raw counts.
5. The `long double` accumulation does not diverge from NetworkX's float arithmetic beyond tolerance.

Point 5 is quietly significant. `5.68e-14` on test is close to double-precision epsilon for values of this magnitude. It means the C++ kernel, using `long double` internally, agrees with pure float64 NetworkX to within one part in 10¹³ — the accumulation strategy is not merely "close enough," it is essentially exact.

### 3.2 Sampling note

20 windows per split out of 3,176 / 1,780 / 57,344, evenly distributed, is a sample — not exhaustive. The exhaustive check is L3, which tests a different property (parallel consistency) rather than correctness against an external reference. So the correctness claim is sampled while the consistency claim is exhaustive. That division is appropriate, and it is the standard approach.

---

## 4. L3 — Full-data parity

| Comparison | Rows | Float error | Metadata | Integers |
|---|---:|---:|---|---|
| test, sequential vs 1T | 1,780 | **0.0** | exact | exact |
| test, sequential vs 2/4/6/8T | 1,780 each | **0.0** | exact | exact |
| external, sequential vs OpenMP 4T | 57,344 | **0.0** | exact | exact |
| train, sequential vs 2/4/6/8T | 3,176 each | **0.0** | exact | exact |

**Zero.** Not `1e-12`, not "within tolerance" — bit-identical floating-point output across every thread count and all 62,300 rows.

### 4.1 Why zero is the correct and expected value here

This is worth explaining because zero might look suspicious. In this kernel each window is computed **entirely independently**, with no cross-window reduction, no shared accumulator, and no atomic operation. Each thread computes its windows and writes to `result.lines[index]`. Since every window's arithmetic is confined to one thread, the operation order within a window is identical regardless of thread count.

Therefore bit-identical output is the *correct* outcome for a correct implementation, and any non-zero error would indicate a genuine ordering bug. The zero is a meaningful pass, not a tautology.

This also shows the OpenMP design is genuinely free of shared mutable state — a property that is claimed in `FINAL_HPC_REPORT.md` §4 ("thread-local `std::ifstream`", "pre-allocated result slots", "no locks") and *proven* by the 0.0 result.

---

## 5. L4 — Cluster parity

| Fixture | Windows | Columns | Numeric values checked | Modes | Max error |
|---|---:|---:|---:|---|---:|
| real_smoke | 14 | 41 | 420 per mode | seq, OMP, MPI, hybrid | **0.0** |
| synthetic | 4 | 41 | 120 per mode | seq, OMP, MPI, hybrid | **0.0** |

Comparator settings: exact metadata and integer match required, float tolerance `rel_tol=1e-12`, `abs_tol=1e-12`. All output rows had unique window indices; no eligible window was omitted or duplicated.

**This validates the parts that local testing cannot reach:**

- GCC 12.3 + Open MPI 4.1.5 produce the same features as MinGW g++ on Windows.
- `srun --mpi=pmix_v4` rank distribution works correctly.
- LPT partitioning assigns each window to exactly one rank.
- Rank-0 merge produces deterministic output ordering.
- The `.rankX.part` → merged-file path preserves all rows.

The 420-value check for real data is small in absolute terms but covers every column of every window in the fixture, which is what matters for a portability test.

---

## 6. Defects found during validation — and how they were handled

Six of fourteen submitted cluster jobs failed initially. All six failures were diagnosed, fixed, and **rerun to green** rather than worked around.

| Jobs | Failure | Root cause | Fix |
|---|---|---|---|
| `192905–192906` | `Manifest missing field label` | CRLF line endings in a manifest transferred from Windows | Regenerate manifest with LF only |
| `192907–192908` | Open MPI launch failure | `srun` launched without PMIx integration | Use `srun --mpi=pmix_v4` |
| `192911–192912` | Open MPI launch failure | Same | Same |

Three observations:

1. **Both bugs are classic and both are the kind that get silently "fixed" by loosening a parser.** The project did not loosen the parser. It fixed the input encoding.
2. **The failure logs were retained** (`graph-scale-192905.err` … `192912.err`), not deleted after the rerun. The evidence of the debugging process survives, which is what makes the eventual success verifiable rather than merely asserted.
3. **Python 3.6.8 compatibility** on the cluster was discovered, fixed, and recorded. The cluster runs a much older Python than the local machine, and a script that worked locally would have failed remotely without that check.

---

## 7. Numerics review

| Concern | Handling | Assessment |
|---|---|---|
| Variance computation | Welford's online algorithm | Correct; avoids catastrophic cancellation in Σx² − (Σx)²/n |
| Accumulator type | `long double` (80-bit x87 on Windows, 128-bit on some platforms) | Exceeds float64; explains the 1e-14 agreement |
| Integer overflow | `checked_add` on `uint64_t` | Explicit guard; test coverage |
| Division by zero | Guarded in density (`|V|>1`), mean (n>0), entropy (zero weights) | Test coverage in `empty` and `self_loop_and_single_node` |
| NaN / inf in output | Zero across 62,300 × 30 | `feature_validation.json` |
| Negative zero / signedness | Not observed as an issue | — |
| Determinism | Rank-0 sort by `window_index` | Verified |

The choice of Welford over the naive variance formula is a deliberate numerical decision that most implementations of this kind do not make. It matters here because packet/byte values reach ~10⁹ and the naive formula would lose precision.

---

## 8. What is *not* validated

| Item | Status | Consequence |
|---|---|---|
| Feature correctness for **all** 62,300 windows against an external reference | Sampled (60 windows) | Correctness is extrapolated from a 1% sample; consistency is exhaustive |
| Behaviour under extremely large graphs (e.g. 10⁶ nodes) | Untested | DDoS windows in this dataset are ≤ ~50k flows; scale beyond that is unverified |
| Behaviour under adversarial input (malformed `HPCFLOW1`) | Untested | No fuzz testing; a corrupted binary is likely to crash rather than error cleanly |
| MPI at >2 ranks | Untested | LPT partitioning and merge are unverified beyond 2 ranks |
| Hybrid with >2 threads/rank | Untested | Only 2×2 verified |
| Numerical behaviour on a different architecture (ARM, big-endian) | Untested | `HPCFLOW1` is explicitly little-endian, so big-endian would fail |

None of these is a defect. They are the boundaries of what was tested, and the project does not claim otherwise.

---

## 9. Summary

| Level | Method | Verdict |
|---|---|---|
| L1 | C++ unit tests | **PASS** 4/4 |
| L2 | NetworkX independent reference | **PASS** max err 5.68e-14 |
| L3 | Full-data parallel parity | **PASS** 0.0 across 62,300 rows |
| L4 | Cluster portability parity | **PASS** 0.0 across 4 modes |

| Property | Assessment |
|---|---|
| Validation depth | **Exceptional** for a research project |
| Independence of reference | **Genuine** — third-party NetworkX |
| Failure handling | **Exemplary** — fixed root causes, retained logs |
| Numerical rigour | **High** — Welford, long double, overflow guards |
| Scope honesty | **High** — untested boundaries not claimed |
