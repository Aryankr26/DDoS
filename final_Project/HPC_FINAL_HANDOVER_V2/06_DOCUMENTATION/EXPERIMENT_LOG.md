# Experiment Log

## 1. Local Full-Data Repeated OpenMP Scaling (2026-12-15)

- **Environment:** Windows workstation, 11th Gen Intel(R) Core(TM) i5-11400 @ 2.60 GHz (6 physical cores, 12 logical threads), MinGW/MSYS2 `g++ -std=c++17 -O2 -fopenmp`.
- **Protocol:** 3 repetitions per configuration across all 3 full splits (`train`, `test`, `external_validation`), `--schedule static`, repetition 1 parity-checked against validated sequential reference (`max_abs_float_error = 0.0` in every run).

| Split | Mode | Threads | Eligible Flows | Valid Windows | Median Wall (s) | Min–Max Wall (s) | Speedup (E2E) | Speedup (Kernel) | Efficiency (%) | Median Throughput (M flows/s) | Peak RSS (MiB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `train` | `sequential` | 1 | 50,053,230 | 3,176 | 3.927 | 3.913–3.946 | 1.00x | 1.00x | 100.0 | 12.75 | 26.2 |
| `train` | `openmp` | 2 | 50,053,230 | 3,176 | 3.313 | 3.257–3.384 | 1.19x | 1.18x | 59.3 | 15.11 | 42.2 |
| `train` | `openmp` | 4 | 50,053,230 | 3,176 | 2.045 | 2.031–2.093 | 1.92x | 1.93x | 48.0 | 24.47 | 64.8 |
| `train` | `openmp` | 6 | 50,053,230 | 3,176 | 2.010 | 1.837–2.512 | 1.95x | 1.96x | 32.6 | 24.90 | 80.6 |
| `train` | `openmp` | 8 | 50,053,230 | 3,176 | 1.766 | 1.715–1.798 | 2.22x | 2.24x | 27.8 | 28.34 | 103.4 |
| `test` | `sequential` | 1 | 19,871,248 | 1,780 | 1.613 | 1.532–1.652 | 1.00x | 1.00x | 100.0 | 12.32 | 15.7 |
| `test` | `openmp` | 2 | 19,871,248 | 1,780 | 0.950 | 0.931–0.960 | 1.70x | 1.71x | 84.8 | 20.91 | 22.3 |
| `test` | `openmp` | 4 | 19,871,248 | 1,780 | 0.664 | 0.644–0.708 | 2.43x | 2.47x | 60.7 | 29.93 | 32.5 |
| `test` | `openmp` | 6 | 19,871,248 | 1,780 | 0.609 | 0.584–0.635 | 2.65x | 2.69x | 44.2 | 32.65 | 44.0 |
| `test` | `openmp` | 8 | 19,871,248 | 1,780 | 0.592 | 0.591–0.629 | 2.72x | 2.77x | 34.0 | 33.55 | 52.9 |
| `external_validation` | `sequential` | 1 | 16,688,023 | 57,344 | 6.142 | 6.111–6.196 | 1.00x | 1.00x | 100.0 | 2.72 | 91.3 |
| `external_validation` | `openmp` | 2 | 16,688,023 | 57,344 | 4.038 | 2.995–6.127 | 1.52x | 1.55x | 76.1 | 4.13 | 93.2 |
| `external_validation` | `openmp` | 4 | 16,688,023 | 57,344 | 1.899 | 1.893–2.187 | 3.23x | 3.57x | 80.8 | 8.79 | 94.5 |
| `external_validation` | `openmp` | 6 | 16,688,023 | 57,344 | 1.807 | 1.762–1.884 | 3.40x | 3.79x | 56.7 | 9.24 | 96.3 |
| `external_validation` | `openmp` | 8 | 16,688,023 | 57,344 | 2.299 | 2.237–2.392 | 2.67x | 2.88x | 33.4 | 7.26 | 97.2 |

## 2. Independent Correctness & Parity Verification

- **C++ Unit Tests (`test_graph_features.exe`):** `PASS` (empty window, repeated & bidirectional edges, self-loops, zero-counter flow, `uint64` max & overflow guard).
- **NetworkX Independent Reference (`independent_networkx_validation.json`):** Checked 20 evenly spaced valid windows per split (600 features/split). Exact metadata & integer agreement; max absolute float error: `7.28e-12` (train), `5.68e-14` (test), `5.82e-11` (external).
- **Full-Data OpenMP vs Sequential Parity:** All 62,300 rows across `train`, `test`, `external_validation` verified at `max_abs_float_error = 0.0` (100% bit-for-bit identical).

## 3. PARAM Rudra Cluster Smoke Validation (Verified via `sacct` & Logs)

- **Environment:** `paramrudra.cdacdelhi.in`, node `rdcn20` (2x Intel Xeon Gold 6240R @ 2.40 GHz, 48 cores/node, GCC 12.3, Open MPI 4.1.5, `srun --mpi=pmix_v4`, account `cdacd`, QoS `chuk_delhi`).
- **Jobs `192905–192908`, `192911–192912`:** Initial failures (`FAILED 1:0`) due to CRLF manifest and missing `--mpi=pmix_v4`.
- **Jobs `192909`, `192910`, `192920–192925`:** All `COMPLETED 0:0`.
  - Real smoke (14 valid windows, 605 flows): Sequential (`192909`), OpenMP 2T (`192910`), MPI 2x1 (`192924`), Hybrid 2x2 (`192925`) all passed parity vs saved reference (`max_abs_float_error = 0.0`, 420 numeric values checked).
  - Synthetic smoke (4 valid windows, 14 flows): Sequential (`192920`), OpenMP 2T (`192921`), MPI 2x1 (`192922`), Hybrid 2x2 (`192923`) all passed parity (`max_abs_float_error = 0.0`, 120 numeric values checked).
- **Full / Representative Cluster Scaling:** `BLOCKED` by `/home` storage exhaustion (`1–5 MiB` free) and non-writable `/scratch`.
