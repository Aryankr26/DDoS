# HPC Project Inspection

**Inspection date:** 2026-12-09  
**Project root:** `D:\HPC`  
**Scope:** Existing local baseline only. No cluster connection or cluster execution was attempted.

## Current audit update (2026-12-11)

The inspection below records the initial 2026-12-09 snapshot. Its working-tree
and cluster-history statements describe that date; this update records the
current verified state.

- The local primary dataset contains 18 CIC-DDoS2019 CSV files (31,055,543,940
  bytes). The full Python/SQLite build processed 70,427,637 flows and produced
  10,355 windows and 19 columns. Its output matched
  `derived\graph_windows.csv` byte-for-byte; the independent output validator
  reported `max_abs_float_error=0`.
- Both root and HPC OpenMP C++ sources compiled locally with GCC 16.1/OpenMP.
  Their sequential and OpenMP smoke outputs, the shared C++ graph smoke, and
  the Python builder matched the independent 20,000-flow reference across 84
  windows and 19 columns with zero float error.
- Python syntax checks and the two HPC reference-validator unit tests passed.
  All 11 HPC compile/run/verification shell scripts passed `bash -n`.
  Cross-capture evaluation, flow/graph ablation, threshold tuning, and
  threshold-stability workflows all ran on the 10,355-window reference. Their
  results contained the expected 6, 18, 18, 54, and 18 rows respectively, with
  finite numeric metrics. Local versions were Python 3.13.7, NumPy 2.3.2,
  pandas 2.3.2, and scikit-learn 1.7.2.
- PARAM Rudra MPI, Hybrid, and CUDA smoke/representative-subset results are
  documented in `README_CLUSTER.md` and `reports\PERFORMANCE_REPORT.md`.
  Full-dataset cluster timings remain blocked by exhausted home storage and
  unavailable writable scratch; subset results must not be presented as
  full-dataset performance.
- The local environment has no `mpicxx` or `nvcc`, so MPI/CUDA were not
  rebuilt locally. Their builds and executions rely on the recorded PARAM
  Rudra job evidence.
- The untracked `DDoS Dataset\` folder contains additional CIC capture copies
  and a separate NF-CICIDS2018 dataset; it was not used by this workflow.
  Untracked user research files were preserved and not added to Git.

## 1. Project state inspected

The project is a CIC-DDoS2019 graph-window feature pipeline and cross-capture DDoS classification study. The local tree contains raw captures in `01-12\` and `03-11\`, their ZIP archives, the Python graph reference and ML scripts, the C++ OpenMP benchmark, and derived datasets/results.

Verified local files and roles:

- `build_graph_windows.py`: pandas/SQLite reference graph-window builder.
- `benchmark_graph_openmp.cpp`: C++17 sequential/OpenMP implementation; accepts `--input`, `--output`, `--benchmark`, `--mode`, `--threads`, `--chunk-size`, and `--max-rows-per-file`.
- `derived\graph_windows.csv`: validated reference output, 10,355 rows and 19 columns.
- `evaluate_models.py` and `evaluate_ablation.py`: shared capture-aware model evaluation and flow/graph feature ablations.
- `tune_thresholds.py` and `threshold_stability.py`: threshold selection and stability evaluations.
- `README.md`, `requirements.txt`, project synopsis and dataset-description DOCX files.

The working tree was not clean at inspection: `benchmark_graph_openmp.cpp` is modified, and multiple benchmark outputs under `derived\` are untracked. Those files were preserved. `hpc_cluster\` did not exist before this report was created.

## 2. Data and output contract

The raw capture CSV header has 88 columns. The Python reference validates and uses these nine:

- `Timestamp`
- `Source IP`, `Destination IP`
- `Label`
- `Flow Duration`
- `Total Fwd Packets`, `Total Backward Packets`
- `Total Length of Fwd Packets`, `Total Length of Bwd Packets`

The C++ benchmark is specialized to this CIC-DDoS2019 layout: it reads the first 13 CSV fields and the final `Label` field. It does not implement a general quoted-CSV parser.

Both implementations assign each flow to a **five-second, capture-scoped window** by flooring its timestamp to a five-second boundary. A directed edge is keyed by `(window, source IP, destination IP)` and accumulates flow count, packet count, and byte count. The window label is positive when any flow label is not `BENIGN`.

The output contains the metadata/target columns `capture`, `window_start`, and `label`, plus 16 features:

- Flow volume: `flow_count`, `total_packets`, `total_bytes`, `mean_flow_duration`.
- Graph size: `source_ip_count`, `destination_ip_count`, `node_count`, `directed_edge_count`.
- Graph concentration: `max_out_degree`, `max_in_degree`, `max_edge_flow_count`, `max_edge_flow_share`, `max_edge_packet_share`, `max_edge_byte_share`, `max_destination_flow_count`, `max_destination_flow_share`.

Degrees count distinct directed edges/neighbors; destination concentration sums edge flow counts by destination. Shares divide the relevant maximum by the window total. Output is ordered by `capture`, then `window_start`. The current CSV has 5,482 `01-12` windows and 4,873 `03-11` windows; 8,594 labels are positive and 1,761 negative.

The Python implementation reads chunks, floors timestamps with pandas, and uses SQLite window/edge upserts. This makes its aggregation independent of input row order. It writes the output via a temporary file and removes its temporary database on completion/failure. The existing CSV reference is therefore the correctness oracle for ported implementations.

## 3. Sequential and OpenMP implementation

Sequential mode reads and parses each row serially, interns IP/window identifiers serially, and aggregates each chunk in one local map.

OpenMP mode still reads each file serially. It buffers rows in chunks (default 200,000), parses row fields in parallel, interns identifiers serially, aggregates flows into per-thread window/edge maps, then merges those maps serially into global aggregates. Graph feature finalization and CSV writing are serial. This is real shared-memory parallel work, but it is not MPI, multi-node execution, or GPU execution.

Both modes have previously been checked against the Python reference on smoke and full datasets. The latest full results also match the reference for 10,355 windows. The consolidated `derived\hpc_benchmark_summary.csv` contains 10 runs: four sequential, four OpenMP/6-thread, one OpenMP/2-thread, and one OpenMP/4-thread. The local four-run means were approximately 141.3 seconds sequential and 127.3 seconds OpenMP/6-thread (apparent 1.11x speedup); timing variance is high, so this is preliminary, not a confirmed performance claim.

## 4. Safely reusable components

1. Keep `build_graph_windows.py` and `derived\graph_windows.csv` as the authoritative semantic and output reference.
2. Reuse the C++ field extraction, five-second window assignment, flow/edge aggregates, and feature calculations only after extracting shared definitions into a portable header. Replace platform-specific default paths with explicit Linux CLI paths in cluster runs.
3. Use the existing Python validation/model code for correctness checks and downstream experiments; `evaluate_models.py` explicitly excludes `capture`, `window_start`, and `label` from model features.
4. Do not copy the Windows `.exe` to Linux. Compile from source on the target system with its verified compiler and OpenMP/MPI/CUDA modules.

## 5. Initial transfer plan

After storage and software are verified, the minimal baseline validation transfer is:

- `benchmark_graph_openmp.cpp`
- `build_graph_windows.py`
- `derived\graph_windows.csv` as the small golden output
- Required run/validation scripts once they are generated

The raw capture CSVs are large and are not tracked by Git. Do not transfer the ZIP archives or duplicate raw CSV data until you verify whether the dataset is already available on PARAM Rudra and identify a writable storage location. No Windows executable should be transferred.

## 6. Local versus cluster environment

Locally, `g++` and Python are available. `mpicxx`, `mpic++`, `mpiexec`, `nvcc`, and `nvidia-smi` were not found on the local PATH during this inspection. The OpenMP baseline was previously compiled and run locally.

Cluster details are recorded in `ENVIRONMENT_VERIFICATION.md`. CPU, MPI, hybrid, and CUDA jobs completed on PARAM Rudra. CUDA correctness passed the independent 20,000-flow reference smoke. A 9-file/36,062,303-flow representative subset was benchmarked across sequential, OpenMP, MPI, hybrid, and GPU; outputs matched across all methods. One isolated repeat set was completed, but a second repeat and the full 18-file experiment remain blocked by exhausted home space/inodes and lack of write permission to `/scratch/amitkumar`.

### MPI and module discovery

```bash
printf '%s\n' '--- identity ---'; hostname; whoami
printf '%s\n' '--- module command ---'; type module
printf '%s\n' '--- MPI/CUDA modules ---'
(module avail 2>&1 || true) | grep -Ei 'mpi|openmpi|mpich|intel.*mpi|hpc.?x|cuda'
printf '%s\n' '--- available MPI tools ---'
for c in mpicxx mpic++ mpicc mpiexec mpirun; do command -v "$c" || true; done
```

### CPU, partition, account, and QOS limits

```bash
printf '%s\n' '--- partition summary ---'
sinfo -o '%P|%a|%l|%D|%c|%m|%G'
printf '%s\n' '--- partition limits ---'
scontrol show partition
printf '%s\n' '--- required QOS limits ---'
sacctmgr -nP show qos where name=chuk_delhi format=Name,MaxWall,MaxTRESPerJob,MaxTRESPerUser,MaxJobsPU,MaxSubmitPU,GrpTRES
printf '%s\n' '--- user associations ---'
sacctmgr -nP show assoc where user="$USER" format=User,Account,Partition,QOS,MaxWall,GrpTRES,MaxJobs,MaxSubmit
```

### Writable storage check

This only probes existing candidate directories with a tiny temporary file; it does not create `/scratch/$USER` or copy data.

```bash
printf 'HOME=%s SCRATCH=%s TMPDIR=%s\n' "$HOME" "${SCRATCH:-}" "${TMPDIR:-}"
ls -ld /scratch "/scratch/$USER" "$HOME" 2>&1
df -h /scratch "$HOME" 2>&1
for d in "${SCRATCH:-}" "${TMPDIR:-}" "/scratch/$USER"; do
  [ -n "$d" ] && [ -d "$d" ] && [ -w "$d" ] || continue
  p="$d/.rudra_write_probe_${USER}_$$"
  if (umask 077; printf 'probe\n' > "$p") 2>/dev/null; then
    rm -f -- "$p"
    printf 'verified_writable=%s\n' "$d"
  fi
done
```

### GPU and CUDA compiler discovery

```bash
printf '%s\n' '--- CUDA modules ---'
(module avail 2>&1 || true) | grep -i cuda
printf '%s\n' '--- GPU visibility ---'
if command -v nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=name,compute_cap,memory.total --format=csv
else
  echo 'nvidia-smi is not available in this shell'
fi
printf '%s\n' '--- CUDA compiler ---'
if command -v nvcc >/dev/null 2>&1; then nvcc --version; else echo 'nvcc is not available in this shell'; fi
```

If `sacctmgr` or GPU visibility is restricted on the login node, return the exact message and do not infer missing limits or hardware. The user-provided scheduling requirements are `--account=cdacd`, `--qos=chuk_delhi`, and a wall time no greater than 12 hours. The supplied output reports a 10-CPU/job and 1-GPU/job QOS cap, with 8 CPU tasks and 1 GPU passing `sbatch --test-only`; see `ENVIRONMENT_VERIFICATION.md` for remaining checks before production SLURM requests.
