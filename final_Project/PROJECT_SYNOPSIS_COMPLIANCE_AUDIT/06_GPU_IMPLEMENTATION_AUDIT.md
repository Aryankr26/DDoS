# 06 — GPU Implementation Audit

**Verdict:** The synopsis requirement — GPU-accelerated batched MLP training and inference — is **NOT IMPLEMENTED**. A CUDA kernel exists, but it accelerates graph aggregation on the legacy pipeline. It is not an MLP, it is not on the current 30-feature pipeline, and it does not report the metrics the synopsis asks for.

This is a **P0 divergence**. It is, however, a divergence with an interesting and honestly-reported result attached to it.

---

## 1. What the synopsis asked for

From `_reference/synopsis.txt` and the presentation deck:

1. GPU acceleration of **batched MLP training and inference**.
2. GPU vs CPU **execution-time comparison**.
3. **H2D and D2H transfer** timing.
4. **GPU utilisation** measurement.

The intent is clear from the wording: the GPU is meant to speed up the *learning and prediction* stage, i.e. the numerically dense matrix operations in MLP forward and backward passes.

## 2. What actually exists

### 2.1 The only GPU code

| Property | Value |
|---|---|
| File | `hpc_cluster/src/benchmark_graph_gpu.cu` |
| Function | CUDA graph aggregation over flow records |
| Pipeline | **Legacy 19-column** pipeline |
| ML involvement | **None** |

There is no other `.cu`, `.cuh`, CUDA, HIP, SYCL, or device-kernel source file in the repository. `git grep` for `cudaMalloc`, `__global__`, `cudaMemcpy` finds hits only in this legacy file.

### 2.2 ML framework check

| Framework | Present? | Consequence |
|---|---|---|
| `torch` / PyTorch | ❌ | No `nn.Module`, no `DataLoader`, no `torch.cuda` |
| `tensorflow` / Keras | ❌ | Absent |
| `cupy`, `numba.cuda` | ❌ | Absent |
| `sklearn` | ✅ | `MLPClassifier` — CPU only |

`requirements.txt` at repository root lists `pandas`, `numpy`, `scikit-learn`. There is no CUDA-enabled dependency anywhere in the project.

`evaluate_models.py` instantiates the MLP as `sklearn.neural_network.MLPClassifier`. That is a CPU implementation using BLAS. It will use multiple threads, but it is not GPU code and cannot be device-accelerated without a rewrite.

---

## 3. The one GPU result that does exist

`hpc_cluster/reports/GPU_IMPLEMENTATION.md` records a real, executed measurement:

| Property | Value |
|---|---|
| Hardware | NVIDIA A100 80 GB PCIe, node `rdgpu01` |
| Job | `191563`, exit `0:0` |
| Workload | 36,062,303 flows (representative subset) |
| Windows | 5,530 |
| Edges | 29,171 |
| GPU time | 30.281 s |
| CPU sequential time | 32.608 s |
| **End-to-end speedup** | **1.077×** |
| Full 18-file benchmark | BLOCKED — home storage and inode exhaustion |

### 3.1 Interpretation

**1.077× is the correct and expected result, and it is more valuable than an inflated number would be.**

Graph construction from flow records is pointer-chasing, hash-map insertion, and branch-heavy — it is *memory-latency bound and irregular*, not FLOP bound. A GPU with 6,912 FP32 cores and ~2 TB/s of HBM bandwidth cannot exploit either resource on a workload dominated by dependent, irregular memory access. Getting 1.08× from a device designed for dense linear algebra on an irregular graph workload is a realistic outcome, and it is the finding a competent HPC engineer would predict.

Reporting 1.077× honestly is better research than reporting a fabricated 10×. But it answers a question the synopsis **did not ask**. The synopsis asked whether a GPU speeds up the MLP. The project answered whether a GPU speeds up graph aggregation — on a pipeline that has since been superseded.

### 3.2 Why the full benchmark is blocked

The full 18-file run requires staging all 18 legacy CSVs on the GPU node. PARAM Rudra's home filesystem was at inode and byte capacity, so only a representative subset could be staged. The 1.077× figure is therefore a subset measurement whose representativeness is asserted rather than proven.

---

## 4. Metrics the synopsis asked for and their status

| Metric | Required | Measured | Notes |
|---|---|---|---|
| GPU vs CPU execution time | ✅ | ✅ 30.281 s vs 32.608 s | Legacy pipeline only |
| Speedup | ✅ | ✅ 1.077× | Subset workload |
| GPU utilisation (%) | ✅ | ❌ | No `nvidia-smi` or DCGM sampling |
| H2D transfer time | ✅ | ❌ | Not separated |
| D2H transfer time | ✅ | ❌ | Not separated |
| GPU memory usage | ✅ | ❌ | Not recorded |
| MLP train time on GPU | ✅ | ❌ | No GPU MLP exists |
| MLP inference time on GPU | ✅ | ❌ | No GPU MLP exists |

`PARAM_CLUSTER_READINESS.md` addresses the general case correctly — "CPU execution has no accelerator kernel time; that metric is not applicable" — which is true for the current pipeline. It does not address why the legacy GPU run has no utilisation or transfer metrics.

---

## 5. What would be required to close this gap

There are two honest routes, and they differ enormously in cost.

### Route A — implement GPU MLP on the current 30-feature pipeline

| Step | Effort |
|---|---|
| Restore or regenerate `01_ML_READY_DATA` (62,300 × 30) | hours, or blocked |
| Replace `sklearn.MLPClassifier` with a `torch` implementation | 1 day |
| Add device transfer, batching, and pinned memory | 1 day |
| Instrument H2D/D2H with `torch.cuda.Event` or `nsys` | half day |
| Instrument GPU utilisation (DCGM or `nvidia-smi dmon`) | half day |
| Run it on PARAM Rudra GPU partition (2 nodes available) | blocked by the same storage constraint for the dataset, though the dataset is small (62,300 × 30 floats ≈ 7.5 MB, which **would** fit in the 10 MiB budget) |

Note the last point carefully: **the 30-feature ML-ready dataset is only about 7.5 MB.** Unlike the 4.35 GB flow binaries, it would fit comfortably within the 10 MiB transfer budget that already succeeded. The storage blocker that prevents cluster *graph* benchmarking does **not** prevent cluster *GPU MLP* benchmarking. This is a significant and previously unstated observation: **the GPU-MLP requirement is blocked by implementation effort, not by the external storage constraint.**

### Route B — declare the divergence explicitly

State in the submission that GPU acceleration was implemented for graph aggregation (with the 1.077× finding), that GPU MLP was descoped in favour of a handover to an ML team, and that the synopsis clause remains open. Cheap, honest, and defensible — but it leaves a P0 open.

**Recommendation:** Route A. It is the only P0 in the audit that is fully within the project's control *and* whose blocker is a misperception rather than a constraint.

---

## 6. Cross-reference to the legacy-pipeline confusion

The GPU work compounds the two-pipeline problem described in `01_EXECUTIVE_AUDIT_SUMMARY.md` §5. The chain is:

1. The only ML results come from the legacy 19-column pipeline.
2. The only GPU results also come from the legacy 19-column pipeline.
3. The only HPC validation comes from the current 41-column pipeline.

So the GPU *and* ML evidence sit on one side of the divide, and the HPC correctness and scaling evidence sit on the other. A reader who assumes these are the same system will conclude the project delivered GPU-accelerated ML on validated HPC features. It did not deliver any one of those three things joined together.

This is the most consequential documentation risk in the repository, and it is why `12_ISSUE_REGISTER.csv` carries it as P1-3 rather than P2.

---

## 7. Summary

| Question | Answer |
|---|---|
| Does GPU MLP training exist? | **No.** |
| Does GPU MLP inference exist? | **No.** |
| Does any GPU code exist? | **Yes** — `benchmark_graph_gpu.cu`, graph aggregation, legacy pipeline. |
| Was it executed? | **Yes** — job `191563`, A100 80GB, exit `0:0`. |
| Is the result meaningful? | **Yes** — 1.077× is a correct and honest finding about irregular graph workloads. |
| Does it satisfy the synopsis? | **No.** |
| Is it blocked by the cluster storage problem? | **No** — the 30-feature ML dataset (~7.5 MB) fits the already-proven 10 MiB budget. |
| Effort to close | **~3 days** of implementation, not an infrastructure problem. |
