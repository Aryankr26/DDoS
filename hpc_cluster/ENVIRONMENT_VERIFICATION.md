# PARAM Rudra Environment Verification

**Evidence:** supplied cluster output and authorized read-only/benchmark
commands run on PARAM Rudra.

## Verified environment and execution

- Account/QOS: `cdacd` / `chuk_delhi`; reported `MaxWall` is `12:00:00` and `MaxTRESPerJob=cpu=10,gres/gpu=1`.
- On `login02`, GCC 12.3, Open MPI 4.1.5 (`mpicxx`, `mpirun`), and CUDA 12.3.52 (`nvcc`) were found at `/home/apps`.
- `standard` reports 36 nodes, 48 CPUs and about 192 GB RAM per node. `gpu` reports 2 nodes, each with 48 CPUs, about 192 GB RAM, and two GPUs.
- The MPI and hybrid sources compiled successfully with zero reported errors using `scripts/compile_mpi.sh` and `scripts/compile_hybrid.sh`.
- Scheduler dry-runs accepted the CPU baseline (job 191372), MPI (191373), and hybrid (191374) scripts, each requesting 8 processors on one `standard` node.
- GPU probe job 191383 ran on `rdgpu01` and returned exit code 0 with `CUDA_DEVICE=NVIDIA A100 80GB PCIe compute_capability=8.0 memory_bytes=84986691584` and `CUDA_KERNEL_RESULT=73`.
- The CUDA graph executable compiled successfully, and GPU SLURM resource allocation was accepted. Jobs 191409 and 191412 failed before correctness checks because of Python executable/3.6 compatibility issues; the runner and batch script fixes were applied. Smoke dry-run 191562 was accepted, and job 191563 completed successfully on `rdgpu01` with exit code 0:0.
- CUDA smoke correctness passed for chunk sizes 997 and 65536: 20,000 flows, 84 windows, 528 unique edges, all 19 columns, and `max_abs_float_error=0` against the independent Python reference. Empty input also produced only the 19-column header and zero benchmark counts.
- Representative-subset benchmark jobs 191626-191629 completed on PARAM Rudra. The staged dataset contained 9 CSV files and 36,062,303 flows from both `01-12` and `03-11`. The full 18-file dataset could not be staged because `/home/amitkumar` reached 100% utilization after the representative transfer.
- Sequential, OpenMP-8, MPI-8, Hybrid-4x2, and A100 GPU outputs matched the sequential output across 5,530 windows and 19 columns with `max_abs_float_error=0`.
- Serially scheduled repeat jobs 191670 (sequential/OpenMP), 191672 (MPI), 191673 (Hybrid), and 191674 (A100 GPU) completed with exit code `0:0`; each output again matched the sequential repeat across all 5,530 windows and 19 columns with zero maximum float error.
- The compute node lacks `/usr/include` and SLURM spools scripts to `/var/share/slurm/d/`. The successful GPU probe required a dereferenced copy of login-node `/usr/include` staged at `$SLURM_SUBMIT_DIR/sys_inc`, then passed to nvcc as a host compiler `-idirafter` include directory. This is a site-specific workaround, not a general CUDA setup; seek a site-supported fix before relying on CUDA builds beyond the probe.
- `/home/amitkumar` is effectively full after staging the representative subset and storing benchmark results; latest inspection showed about 1 MiB and 539 inodes available. The full dataset is about 28.9 GiB uncompressed.
- `/scratch` has about 120 TB free globally, but `/scratch/amitkumar` is absent and the account cannot write to `/scratch`. No alternate `/project`, `/projects`, `/work`, `/workspace`, or `/beegfs` user-accessible project location was found.
- Nine selected CSVs are staged under `data/representative_subset`; the remaining raw capture CSVs are available locally on Windows but could not be staged. Full 18-file benchmarking remains blocked by storage authorization/capacity.
- An attempted second isolated repeat set could not be created: NFS home had only about 1 MiB and 539 free inodes and returned `No space left on device`. Do not delete staged inputs or benchmark evidence without an explicit storage-cleanup decision.

## Still to verify

1. Obtain a permitted project/scratch directory or a home quota increase with capacity for the remaining approximately 14 GiB and benchmark artifacts.
2. Stage all 18 files, then validate full-data parity and run repeated, serially scheduled full-dataset benchmarks.

The probe in `scripts\verify_gpu_environment.slurm` is limited to one GPU and five minutes. It prints GPU/runtime details, compiles `src\cuda_environment_probe.cu`, and launches one trivial kernel. The successful run built in `SLURM_SUBMIT_DIR` and used the site-specific include workaround above. The probe is an environment check, not a production workload.

The script uses `$SLURM_SUBMIT_DIR/sys_inc` by default, or the path in `CUDA_EXTRA_INCLUDE`. The staged include directory is a runtime prerequisite on this cluster and is intentionally not part of the repository; do not commit a system-header copy.

## MPI/hybrid smoke tests

Synthetic input under `/home/amitkumar/hpc_cluster/data/smoke_data` contained five flows across two capture folders (three windows, five unique edges). Jobs 191389 (8-rank MPI) and 191390 (4 ranks × 2 OpenMP threads) both completed with exit code `0:0`. Their generated CSVs were byte-for-byte identical to the smoke reference generated by the OpenMP executable. This verifies small-input MPI/hybrid execution and aggregation parity with the OpenMP baseline; it is not an independent Python-reference comparison or a performance result.

An independent 20,000-flow sample and Python-reference output were then generated locally and transferred to `/home/amitkumar/hpc_cluster/data/cluster-smoke`. Jobs 191404 (8-rank MPI) and 191405 (4 ranks × 2 OpenMP threads) both completed with exit code `0:0`. After copying their outputs back, the local validator reported 84 windows, 19 columns, and `max_abs_float_error=0` for both. This verifies MPI/hybrid correctness on the sampled CIC data; it is not a performance result.

The cluster Python environment lacked pandas and NumPy, so the user validated copied-back outputs locally. `src/graph_reference_validation.py` now uses only the Python standard library. The OpenMPI OpenFabrics `mlx5_0` warning was non-fatal for both completed smoke runs.

CUDA graph processing was validated by smoke job 191563 and benchmarked on the 36.1M-flow representative subset in jobs 191629 and 191674. Do not describe the subset as the complete 70.4M-flow dataset.
