# Experiment log

## 2026-12-09 — Local baseline inspection

- Inspected the local Python graph reference, C++ sequential/OpenMP benchmark, output schema, input header, and local ML feature-selection code.
- The reference output contains 10,355 capture-scoped five-second windows and 19 columns (3 metadata/target columns plus 16 features).
- Full local OpenMP and sequential outputs have been checked against the reference. Current local timings remain preliminary; see `D:\HPC\derived\hpc_benchmark_summary.csv`.
- Created the shared graph implementation and validated its 90,000-flow smoke output against an independently generated Python reference: 604 windows, 19 columns, all features within the configured tolerance.
- Added initial MPI-only and hybrid MPI/OpenMP sources plus CPU build/run scripts. PARAM Rudra compilation succeeded for both programs.

## PARAM Rudra checks supplied by user

- GCC 12.3/OpenMPI 4.1.5 and CUDA 12.3.52 were found on `login02`; MPI and hybrid builds completed successfully.
- Scheduler dry-runs passed for CPU, MPI, and hybrid scripts (jobs 191372–191374; 8 processors on one standard node). No performance benchmark has run.
- GPU probe job 191383 completed with exit code 0 on an A100 80GB, and the trivial kernel returned `CUDA_KERNEL_RESULT=73`. The compute node lacked `/usr/include`; the successful run used a dereferenced login-node include copy under the submit directory and an `-idirafter` host compiler include flag. Treat this as a temporary site-specific workaround.
- `/home/amitkumar/hpc_cluster/results` is writable for smoke outputs. Raw captures remain local; no approved full-data storage path has been confirmed. No full-data cluster benchmark has run.
- Synthetic MPI/hybrid smoke test: five flows across two capture folders produced three windows and five unique edges. MPI job 191389 (8 ranks) and hybrid job 191390 (4 ranks × 2 threads) both completed with exit code `0:0`; each CSV matched the OpenMP-generated smoke reference byte-for-byte. The tiny smoke timing is not a performance result. OpenMPI emitted a non-fatal OpenFabrics warning.
- Cluster Python lacked pandas/NumPy, so the validator could not run there; the outputs were copied back and validated locally. The validator is now standard-library-only and has focused unit tests.
- Prepared an independent local smoke fixture from 10,000 rows per capture (20,000 flows total, split into four CSV files). The Python reference produced 84 windows; local shared C++ output matched all 19 columns exactly (maximum absolute float error 0). The fixture was transferred for MPI/hybrid validation.
- Independent-reference PARAM Rudra smoke: transferred the fixture to `data/cluster-smoke`. MPI job 191404 (8 ranks) and hybrid job 191405 (4 ranks × 2 threads) completed with exit code `0:0`. Both produced 20,000 flows, 84 windows, and 528 unique edges; local validation reported exact agreement with the Python reference (maximum absolute float error 0). The reported 0.0088 s MPI and 0.0080 s hybrid times are from a tiny smoke and must not be interpreted as a speedup. The non-fatal OpenFabrics warning also appeared.
- Implemented the CUDA graph path with bounded sparse hash tables, GPU FP64 traffic aggregation, CUDA-event phase timing, and a 20,000-flow/empty-input correctness runner. Local Python tests and shell syntax checks passed.
- PARAM Rudra CUDA compilation and SLURM resource allocation/dry-run passed according to the user. Job 191409 exited 127 because `python` was unavailable; job 191412 exited 1 because the available `python3` was 3.6.8 and the runner used `text=True`/`capture_output=True`, options introduced in Python 3.7. Replaced these with Python 3.6-compatible subprocess arguments and changed the batch script to call `python3`. CUDA correctness remains unverified until the smoke job passes; no GPU performance result is claimed.
- Audited all nine project Python files: each parses with Python 3.6 grammar, and the identified subprocess/command lookup incompatibilities are fixed. The two validator unit tests pass; a mocked runner check confirms `PIPE` and `universal_newlines` capture output without Python 3.7-only arguments. Cluster-side Python verification and the corrected CUDA smoke run remain pending.
