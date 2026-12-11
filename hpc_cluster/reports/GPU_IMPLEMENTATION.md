# CUDA graph aggregation

## Status

The CUDA source, build/run scripts, and correctness runner are implemented and
validated with the existing 20,000-flow smoke fixture. PARAM Rudra CUDA graph
dry-run 191562 was accepted. Job 191563 completed successfully on `rdgpu01`
with an NVIDIA A100 80GB PCIe and exit code `0:0`.

## Python compatibility

The cluster test runner uses `stdout=subprocess.PIPE`,
`stderr=subprocess.PIPE`, and `universal_newlines=True`, supported by Python
3.6. The SLURM script invokes `python3` explicitly and prints its version.
Other project Python scripts were audited for Python 3.6 syntax and standard
library APIs; the smoke-fixture helper now invokes its reference builder with
`sys.executable` rather than assuming a `python` command is installed.

## Local completion matrix

| Item | Result |
|---|---|
| CUDA implementation | Complete and compiled on PARAM Rudra |
| Python 3.6 syntax audit | Passed for all project Python files |
| Validator unit tests | 2 passed |
| GPU runner CLI | Passed |
| Shell/SLURM syntax | 10 scripts passed |
| Dataset discovery | 18 `.csv` files; 1 `.csv#` lock file excluded |
| PARAM Rudra CUDA build | Passed |
| PARAM Rudra CUDA correctness | Passed against independent Python reference |
| CUDA smoke correctness | Passed: 20,000 flows, two chunk sizes, empty input |
| Representative subset | 36,062,303 flows; benchmarked on A100 |
| End-to-end speedup vs sequential | 1.077x for the single isolated subset repeat (30.281 s vs 32.608 s) |
| Full 18-file benchmark | Blocked by exhausted home storage/inodes and no writable project path |

## First representative-subset benchmark set (co-scheduled)

The `/home/amitkumar` filesystem allowed staging only 9 of 18 CSV files before
available blocks and inodes were exhausted: 36,062,303 flows, 5,530
capture-scoped windows, and 29,171 unique directed edges.

| Implementation | Allocated shape | End-to-end seconds | Flows/s | Observed ratio vs sequential |
|---|---:|---:|---:|---:|
| Sequential | 1 thread | 32.08778762 | 1,123,863.802 | 1.000x |
| OpenMP | 8 threads | 19.03731105 | 1,894,296.044 | 1.686x |
| MPI | 8 ranks | 7.832867236 | 4,603,972.200 | 4.097x |
| Hybrid | 4 ranks x 2 threads | 9.963023575 | 3,619,614.340 | 3.221x |
| CUDA A100 | 1 GPU, 65,536 chunk | 30.176437077 | 1,195,048.405 | 1.063x |

## Serially scheduled repeat

Jobs 191670, 191672, 191673, and 191674 were submitted and completed one at a
time to reduce CPU/file-system contention. Each job exited `0:0`.

| Implementation | Shape | Job | End-to-end seconds | Flows/s | Ratio vs sequential |
|---|---|---:|---:|---:|---:|
| Sequential | 1 thread | 191670 | 32.60798683 | 1,105,934.665 | 1.000x |
| OpenMP | 8 threads | 191670 | 19.89018096 | 1,813,070.634 | 1.639x |
| MPI | 8 ranks | 191672 | 7.726175687 | 4,667,548.922 | 4.220x |
| Hybrid | 4 ranks x 2 threads | 191673 | 10.63840108 | 3,389,823.594 | 3.065x |
| CUDA A100 | 1 GPU, 65,536 chunk | 191674 | 30.280616273 | 1,190,936.891 | 1.077x faster than sequential |

CUDA repeat phase times: CSV parsing 20.4202767296 s, CPU preprocessing
4.4261539612 s, buffer setup 1.972063273 s, host-to-device 0.123527487837 s,
kernel 0.320725887656 s, device-to-host 0.00718476799643 s, and graph
finalization 0.084928104 s. Peak tracked GPU work-buffer memory was
19,922,956 bytes.

OpenMP, MPI, Hybrid, and CUDA outputs matched the sequential output across
5,530 windows and 19 columns with maximum absolute float error 0. GPU elapsed
time is compared with sequential end-to-end time, not its kernel-only interval.
The first set was co-scheduled; the second was serially scheduled. Only one
serial repeat was completed before home filesystem blocks/inodes were
exhausted, so these observed ratios are indicative, not statistical claims.
These are representative-subset cluster results, not 70,427,637-flow results.

## Verified smoke results

| Chunk size | Windows | Columns | Unique edges | Max float error | Peak tracked GPU buffer |
|---:|---:|---:|---:|---:|---:|
| 997 | 84 | 19 | 528 | 0 | 307,852 bytes |
| 65536 | 84 | 19 | 528 | 0 | 8,327,180 bytes |

The end-to-end smoke runtimes were 0.297190005 s and 0.215067379 s,
respectively. CSV parsing, preprocessing, buffer setup, transfer, kernel,
device-to-host, and finalization phases are recorded separately in the job
output. These results establish independent-reference CUDA correctness and
empty-input handling only. They must not be interpreted as full-dataset
throughput, scaling, or a speedup over sequential/OpenMP/MPI implementations.

## Final project status

The implementation and supporting scripts are complete. CUDA smoke correctness
passed, and the 36.1M-flow representative subset has been benchmarked with
parity across implementations. The remaining project milestone is obtaining
authorized storage for the full 18-file dataset and then running full-data
correctness plus repeated serially scheduled performance experiments.

## Semantics to preserve

- Each flow belongs to a capture-scoped window starting at the timestamp
  floored to a five-second boundary.
- A directed edge key is `(capture, window_start, source_ip, destination_ip)`.
- A window label is positive if any row in the window has a label other than
  `BENIGN`.
- Packet/byte flow weights sum forward and backward counts. Duration is the
  input `Flow Duration`.
- The output retains the exact 19-column schema and feature definitions used
  by `build_graph_windows.py` and `graph_common.hpp`.

## Sparse aggregation strategy and trade-offs

The CPU reads and parses each CSV row, interns IP addresses and window keys to
32-bit IDs, and sends bounded chunks of compact flow records to the GPU. The
GPU inserts each record into two per-chunk open-addressed hash tables: one
keyed by the full `(window_id, source_id, destination_id)` tuple and one keyed
by `window_id`. Full keys are compared after hashing, so hash collisions only
cause probing; they never combine distinct graph entities. The table capacity
is a power of two sized for at most a 0.5 load factor. Unique slots are
compacted and copied back; CPU hash maps merge them across chunks and files.

This avoids a dense adjacency matrix and bounds device workspace by the
configured chunk size. Both tables are sized to at least twice the maximum
number of possible entries in a chunk (maximum load factor 0.5). It also avoids
global sorting and its temporary workspace. The trade-off is atomic contention for repeated/hot edges and
nondeterministic order of floating-point additions. Flow and edge counts use
64-bit integers; traffic and duration sums use FP64 atomics. The verified A100
supports native FP64 atomic addition. Integer results are exact; floating-point
results are checked with the existing validator tolerance. CUDA kernel errors,
table overflow, and CUDA runtime failures terminate the run explicitly.

CPU finalization reuses `graph::writeGraphOutput`, which computes node/edge
degrees, concentration features, labels, sorting, and CSV serialization
consistently with the established implementation.

## Work split

**CPU:** file discovery, line reading, CIC-specific CSV parsing, timestamp
window flooring, IP/window interning, chunk formation, cross-chunk/file merge,
final graph feature calculation, output writing, and validation.

**GPU:** full-tuple directed-edge aggregation, per-window count/label/traffic/
duration aggregation, and compaction of unique per-chunk summaries.

No raw flow rows or IP strings are copied to the device.

## Instrumentation

The benchmark row reports CSV reading/parsing, CPU preprocessing, CUDA buffer
setup, host-to-device transfer, GPU aggregation kernels, device-to-host
transfer, graph finalization, end-to-end wall time, flows/second, and the
high-water mark of explicitly allocated GPU work buffers. CUDA events measure
copy and GPU-device intervals; each interval is synchronized before its event
elapsed time is read. The memory figure excludes CUDA context/runtime
allocations and describes this process's tracked work buffers. Do not compare
the smoke run's timings to full sequential or OpenMP timings.

## Verified smoke phase measurements

### Chunk size 997

| Phase | Seconds |
|---|---:|
| CSV read/parse | 0.018181078 |
| CPU preprocessing | 0.003049342 |
| CUDA buffer setup | 0.016600715 |
| Host-to-device | 0.0002776319999 |
| CUDA kernel | 0.0008408640046 |
| Device-to-host | 0.0002481919988 |
| Graph finalization | 0.00325679 |
| End-to-end | 0.297190005 |
| Peak tracked GPU work buffer | 307,852 bytes |

### Chunk size 65536

| Phase | Seconds |
|---|---:|
| CSV read/parse | 0.009578933 |
| CPU preprocessing | 0.002736949 |
| CUDA buffer setup | 0.001325145 |
| Host-to-device | 0.00008665599674 |
| CUDA kernel | 0.0003167679906 |
| Device-to-host | 0.00001603200054 |
| Graph finalization | 0.003892249 |
| End-to-end | 0.215067379 |
| Peak tracked GPU work buffer | 8,327,180 bytes |

## Validation plan

`tests/test_gpu_correctness.py` runs the 20,000-flow fixture with both a
non-dividing chunk size and a larger chunk size, validating each output against
the independent Python reference. It also checks that empty capture folders
produce a header-only 19-column output. The dataset itself contains duplicate
directed edges across files; the small chunk run exercises merging repeated
edges across chunks as well.

Job 191563 verified this validation plan on PARAM Rudra: both 20,000-flow
outputs matched the independent reference, and the empty-input output passed.

## Manual PARAM Rudra commands

Transfer only the changed Python/SLURM files and updated documentation. The
CUDA source and executable do not need to be recopied or rebuilt; the smoke
data is already present at `/home/amitkumar/hpc_cluster/data/cluster-smoke`.

From PowerShell, transfer only the required files (set `$ClusterHost` to the
same SSH host or alias used for your authenticated PARAM Rudra login):

```powershell
$ClusterHost = "amitkumar@YOUR_VERIFIED_LOGIN_HOST"
$RemoteRoot = "/home/amitkumar/hpc_cluster"
scp -P 4422 D:\HPC\hpc_cluster\scripts\run_gpu.slurm "${ClusterHost}:$RemoteRoot/scripts/"
scp -P 4422 D:\HPC\hpc_cluster\tests\test_gpu_correctness.py D:\HPC\hpc_cluster\tests\prepare_smoke_fixture.py "${ClusterHost}:$RemoteRoot/tests/"
scp -P 4422 D:\HPC\hpc_cluster\reports\GPU_IMPLEMENTATION.md D:\HPC\hpc_cluster\reports\EXPERIMENT_LOG.md "${ClusterHost}:$RemoteRoot/reports/"
scp -P 4422 D:\HPC\hpc_cluster\README_CLUSTER.md "${ClusterHost}:$RemoteRoot/"
scp -P 4422 D:\HPC\hpc_cluster\ENVIRONMENT_VERIFICATION.md "${ClusterHost}:$RemoteRoot/"
```

Do not copy the full dataset. If `scp` on port 4422 remains
unavailable as previously reported, use the same authenticated SSH transport
that succeeded for the fixture transfer. This PowerShell tar-over-SSH fallback
streams only the files listed below and expands them under `/home/amitkumar`:

```powershell
$Files = @(
  "hpc_cluster/scripts/run_gpu.slurm",
  "hpc_cluster/tests/test_gpu_correctness.py",
  "hpc_cluster/tests/prepare_smoke_fixture.py",
  "hpc_cluster/reports/GPU_IMPLEMENTATION.md",
  "hpc_cluster/reports/EXPERIMENT_LOG.md",
  "hpc_cluster/README_CLUSTER.md",
  "hpc_cluster/ENVIRONMENT_VERIFICATION.md"
)
tar.exe -czf - -C D:\HPC @Files | ssh.exe -p 4422 $ClusterHost "tar -xzf - -C /home/amitkumar"
```

Use the already verified host/port from your authenticated login, and do not
run this transfer from the assistant environment.

On the authenticated cluster terminal:

```bash
cd "$HOME/hpc_cluster"
module load compiler/gcc/12.3 cuda/12.3
python3 --version
python3 -m py_compile src/graph_reference_validation.py tests/test_gpu_correctness.py tests/prepare_smoke_fixture.py
python3 -m unittest discover -s tests -t . -p 'test_graph_reference_validation.py' -v
```

Only Python and the batch script changed after the reported successful CUDA
compile, so no rebuild is needed. Dry-run the updated job:

```bash
export DATA_DIR="$HOME/hpc_cluster/data/cluster-smoke"
export RESULTS_DIR="$HOME/hpc_cluster/results/gpu_smoke"
mkdir -p "$RESULTS_DIR"
sbatch --test-only scripts/run_gpu.slurm
```

Submit only if the exact dry-run passes:

```bash
sbatch scripts/run_gpu.slurm
sacct -j JOBID --format=JobID,State,ExitCode,Elapsed
python3 src/graph_reference_validation.py \
  --reference "$DATA_DIR/reference_graph_windows.csv" \
  --candidate "$RESULTS_DIR/gpu-correctness-JOBID/gpu-output-997.csv"
python3 src/graph_reference_validation.py \
  --reference "$DATA_DIR/reference_graph_windows.csv" \
  --candidate "$RESULTS_DIR/gpu-correctness-JOBID/gpu-output-65536.csv"
```

Replace `JOBID` with the submitted job ID. The batch correctness runner also
checks the empty-input output and both benchmark rows. Do not start a
full-dataset run or make a GPU speedup claim from this smoke test.
