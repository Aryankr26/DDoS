# CIC-DDoS2019 Graph HPC Experiments

This directory is the cluster-preparation area for the research project. It keeps cluster-oriented code and run artifacts separate from the validated local baseline in the project root.

## Status

- Local graph reference and Windows OpenMP baseline: validated against 10,355 reference windows.
- Shared graph aggregation code: compiled locally and smoke-validated against the Python reference.
- MPI and hybrid sources: compiled and completed both a synthetic smoke and a 20,000-flow sample run on PARAM Rudra. The sample outputs exactly matched an independently generated Python reference across 84 windows and 19 columns.
- PARAM Rudra modules and limits: supplied by the user; details are recorded in `ENVIRONMENT_VERIFICATION.md`.
- CUDA: GPU probe job 191383 successfully launched a trivial kernel on an A100 80GB (compute capability 8.0), returning `CUDA_KERNEL_RESULT=73`. It required a site-specific include-path workaround; see `ENVIRONMENT_VERIFICATION.md`.
- Scheduler dry-runs passed for CPU, MPI, and hybrid shapes of 8 processors on one `standard` node. Representative-subset performance runs and one serial repeat are documented in `reports/PERFORMANCE_REPORT.md`; the complete 18-file benchmark has not run.
- Synthetic smoke jobs 191389 (8-rank MPI) and 191390 (4 ranks × 2 threads) completed with exit code 0.
- Independent-reference jobs 191404 (8-rank MPI) and 191405 (4 ranks × 2 threads) completed with exit code 0; both matched the Python reference with zero float error. Their tiny timings are not performance evidence.
- CUDA graph-processing source, compile/run scripts, and correctness runner are complete. The corrected 20,000-flow smoke passed on PARAM Rudra with job 191563 on `rdgpu01`/NVIDIA A100 80GB PCIe. Both chunk sizes produced 84 windows, 19 columns, 528 edges, and zero maximum float error; the independent Python reference passed for both, and empty input passed. This is a correctness milestone, not a full-dataset benchmark or GPU scaling result.
- Representative-subset benchmark jobs 191626-191629 and serial repeats 191670, 191672-191674 completed on PARAM Rudra. The staged subset contains 9 CSV files and 36,062,303 flows from both capture folders. The full 18-file dataset remains unstaged because home storage/inodes are exhausted and `/scratch/amitkumar` is not writable. Outputs contain 5,530 windows and 19 columns; OpenMP, MPI, Hybrid, and CUDA matched sequential with maximum float error 0.
- Dataset storage: 9 of 18 CSVs are staged under `data/representative_subset`; the full captures remain local. The home filesystem has exhausted its available blocks/inodes, and `/scratch/amitkumar` is not writable. No alternative project storage has been identified.

## Architecture

The MPI program assigns CSV files to ranks using file-size-balanced distribution. Each rank computes sparse capture/window and directed-edge aggregates, then sends only those summaries to rank 0. Rank 0 merges summaries, finalizes the 16 features, and writes the same 19-column schema as `derived\graph_windows.csv`.

The hybrid program uses the same rank-level file distribution and reduction. Within each rank, OpenMP parses chunks and aggregates into thread-private maps, which are merged into that rank's local summary before MPI communication.

The first CPU jobs are deliberately single-node and capped at 8 CPU tasks, a shape that passed the supplied `sbatch --test-only` check. The reported QOS ceiling is 10 CPUs/job; no multi-node performance is claimed. The CUDA graph implementation uses bounded sparse per-chunk aggregation and passed its independent 20,000-flow smoke. GPU ML remains deferred until the next approved milestone.

## Inputs and result paths

Set `DATA_DIR` to the verified dataset root containing `01-12/` and `03-11/`. Set `RESULTS_DIR` to a verified writable directory. The SLURM scripts fail before running if either location is missing or invalid; they do not guess a scratch path.

`data/reference_graph_windows.csv` is the full-data correctness oracle copied from the local validated output. Synthetic and 20,000-flow independent-reference smoke tests have passed. A 9-file representative subset is staged at `/home/amitkumar/hpc_cluster/data/representative_subset`; the other 9 input CSVs and raw ZIP archives are not on the cluster. Home is out of space/inodes and `/scratch/amitkumar` is not writable. Obtain an authorized storage location before staging the remaining captures.

## Build and smoke validation

First collect current account, module, Slurm, and storage information:

```bash
bash scripts/verify_environment.sh
```

After transferring this directory and verifying the modules:

```bash
cd "$HOME/hpc_cluster"
bash scripts/compile_mpi.sh
bash scripts/compile_hybrid.sh
```

For the CUDA smoke test, use only the existing 20,000-flow fixture. The GPU
executable is already compiled; verify the updated Python runner and dry-run
the corrected batch script:

```bash
cd "$HOME/hpc_cluster"
module load compiler/gcc/12.3 cuda/12.3
export DATA_DIR="$HOME/hpc_cluster/data/cluster-smoke"
export RESULTS_DIR="$HOME/hpc_cluster/results/gpu_smoke"
mkdir -p "$RESULTS_DIR"
python3 --version
python3 -m py_compile src/graph_reference_validation.py tests/test_gpu_correctness.py tests/prepare_smoke_fixture.py
python3 -m unittest discover -s tests -t . -p 'test_graph_reference_validation.py' -v
sbatch --test-only scripts/run_gpu.slurm
```

Submit `scripts/run_gpu.slurm` only after reviewing a successful dry-run.
It validates chunk sizes 997 and 65536 against the independent reference, checks
empty input, and records timing and tracked GPU work-buffer memory. Verified
smoke job 191563 passed both chunks and empty input. Representative-subset GPU
benchmark job 191629 and isolated repeat 191674 also passed parity against
sequential. Neither is a full 18-file benchmark.

The shared non-MPI graph logic has a local smoke harness under `tests/`. Synthetic parity and independent Python-reference smoke tests have passed. For the remaining full 18-file experiment:

1. The validated 10,000-rows-per-capture fixture is documented at `D:\HPC\cluster-smoke` and transferred to `/home/amitkumar/hpc_cluster/data/cluster-smoke`. To reproduce it locally, use:

   ```bash
   python tests/prepare_smoke_fixture.py \
     --input-root /path/to/local/CIC-DDoS2019 \
     --output-root /path/to/local/cluster-smoke \
     --reference-builder /path/to/build_graph_windows.py
   ```

   The output root contains the two capture directories and `reference_graph_windows.csv`.
2. The completed jobs 191404 and 191405 used this fixture. For reruns, set `DATA_DIR` to the transferred fixture root and `RESULTS_DIR` to a verified writable directory, then run `run_mpi.slurm` and `run_hybrid.slurm` with `sbatch`.
3. Compare each output against `$DATA_DIR/reference_graph_windows.csv` using `python3 src/graph_reference_validation.py`. Require exact row/label/feature agreement within the validator's configured float tolerance.
4. After authorized full-data storage is available, run full-data correctness first, then repeat matched benchmarks serially to avoid resource contention.

## Run policy

After verifying `DATA_DIR` and `RESULTS_DIR` on the cluster, export both before submission:

```bash
export DATA_DIR=/verified/path/to/CIC-DDoS2019
export RESULTS_DIR=/verified/writable/path
sbatch --test-only scripts/run_cpu.slurm
sbatch --test-only scripts/run_mpi.slurm
sbatch --test-only scripts/run_hybrid.slurm
sbatch --test-only scripts/verify_gpu_environment.slurm
sbatch --test-only scripts/run_gpu.slurm
sbatch --test-only scripts/run_gpu_full.slurm
```

Only scheduler-test a workload; submit it after its inputs, output path, and validation plan are confirmed. The representative-subset cluster benchmark is documented in `reports/PERFORMANCE_REPORT.md`; it has one initial co-scheduled set plus one serial repeat per implementation. The repeat ratios are indicative, not statistically robust; a second isolated repeat set was blocked by the full home filesystem. Full 18-file timing is pending approved storage. The hybrid shape is 4 ranks × 2 threads. Production wall time must remain at or below 12 hours and resource requests must be based on verified site limits.
