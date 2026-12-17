# HPC graph feature pipeline

This isolated workspace turns the processed CIC-DDoS2019 and NF-CICIDS2018-v3
flow tables into per-window flow and sparse-graph features. It does not modify
the source Parquet files or run model training.

## Dataset and policy

The canonical cleaned dataset resides at `D:\HPC\DDoS_project_outputs\processed_full` (reconciling earlier references to `final_Project\DDoS_project_outputs\processed_full`). Live verification (`reports/canonical_dataset_verification.json`) confirmed **19** flow Parquet files and **89,431,605** cleaned flow rows (`1,231,189,827` bytes). Duplicate CIC window-table entries are coalesced by split, capture, and five-second window (`3,176` valid train, `1,780` valid test, `57,344` valid external = `62,300` total valid windows).

Full audit details, verification reports, and frozen manifest:
- [`reports/dataset_audit/dataset_validation_report.md`](reports/dataset_audit/dataset_validation_report.md)
- [`reports/canonical_dataset_verification.json`](reports/canonical_dataset_verification.json)
- [`reports/FROZEN_FEATURE_MANIFEST.json`](reports/FROZEN_FEATURE_MANIFEST.json)
- [`reports/HPC_STAGE_COMPLETION_REPORT.md`](reports/HPC_STAGE_COMPLETION_REPORT.md)

## Local build and tests (Windows/MSYS2)

The prepared binaries and full outputs are local working products and are not
required to build the executable. From PowerShell:

```powershell
.\scripts\test_local.ps1
```

The script builds the sequential/OpenMP executable and C++ unit tests, runs
the unit tests, and checks preparation/audit Python syntax. Additional verification scripts:
- `python .\python\verify_hpc_stage.py`: CLI `--mode=mpi`/`--mode=hybrid` dispatch + CRLF regression, 3-way real-data parity (`C++` vs `NetworkX` vs `extract_features.py`, `max_rel_error=1.07e-13`), local OpenMP weak scaling (`1/2/4/6T`), and OpenMP schedule comparison (`static`/`dynamic`/`guided`).
- `python .\python\freeze_canonical_outputs.py`: exports and checksums the frozen 62,300-row valid-only 30-feature ML-ready CSV/Parquet handover.
- `python .\python\test_e2e_pipeline.py`: full end-to-end verification (C++ tests, schemas, parity, ML inference, 5-panel Streamlit `AppTest`, SLURM static checks).

The supported processor arguments are shown by:

```powershell
.\build\graph_processor.exe --help
```

## Input preparation and execution

`python/audit_dataset.py` performs the bounded-batch Parquet audit.
`python/prepare_inputs.py` creates the sorted binary flow records and per-window
manifest. For full data, preparation requires several GB of local disk and
temporary space. Do not copy or replace source data in place.

Sequential and OpenMP runs use the same binary and manifest:

```powershell
.\build\graph_processor.exe --mode sequential --input .\data_prepared\train.flows.bin --manifest .\data_prepared\train.windows.csv --output .\results_full\train.features.csv --benchmark .\results_full\benchmark_results.csv
.\build\graph_processor.exe --mode openmp --threads 4 --schedule static --input .\data_prepared\train.flows.bin --manifest .\data_prepared\train.windows.csv --output .\results_full\train.openmp.features.csv --benchmark .\results_full\benchmark_results.csv
```

MPI/hybrid code is compiled on PARAM Rudra by `scripts/compile_cluster.sh`.
The single-run Slurm scripts cover sequential, OpenMP, MPI, and hybrid
execution; `slurm/run_scaling.slurm` supports repeated runs with validated
allocation/mode guards. The scaling runner supports full, representative,
synthetic, and real-smoke inputs. See
[`reports/PARAM_CLUSTER_READINESS.md`](reports/PARAM_CLUSTER_READINESS.md) for
fresh read-only environment checks, payload staging, smoke tests, scaling
commands, and post-run validation/accounting. The earlier transfer helper was
removed; the focused search found none of the smoke-bundle files in the
legacy project. The full 4.35 GB payload is not to be transferred.
The saved prior CPU/MPI/Hybrid project was audited locally and produces a
different 19-column raw-CSV output; its jobs and speedups cannot validate or
benchmark this 41-column, 30-feature pipeline. The final 10-file, 115,000-byte
smoke set is transferred and hash-verified after the bounded 10 MiB storage
probe passed. The Python 3.6.8 generator/comparator and Slurm PMIx launcher
compatibility fixes were verified remotely.
`python/validate_cluster_matrix.py` compares every full-data repetition against
the preserved local sequential outputs and checks the requested configuration
matrix; `python/summarize_cluster_benchmarks.py` generates measured-only
benchmark summaries and plots after results are returned.

Remote compilation and synthetic fixture generation have completed:

```bash
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
bash scripts/compile_cluster.sh
python3 python/create_mpi_smoke_fixture.py --output-dir data_prepared_synthetic
```

All four modes completed on both smoke fixtures on PARAM Rudra. Real outputs
matched the saved 41-column reference for 14 windows and 420 numeric feature
values per mode; synthetic parallel outputs matched sequential for four
windows and 120 numeric values per mode. Every maximum absolute float error
was zero. The first six failed attempts and successful retries are documented
in the experiment log; smoke timings are not performance evidence.

A separate local representative workload has also been prepared from
existing processed binaries: 20 complete train windows, 392,515 flows, and
10 windows per label. Its five-file, 18,866,132-byte transfer was conditionally
approved. The authorized 24 MiB probe failed at fsync with
`No space left on device`; its temporary
file was removed and the latest home-free report is 1,024 KiB. No
representative files were transferred. No full-scale benchmark or speedup
claim has been made.

## Features and correctness

The processor emits 12 flow features and 18 directed sparse-graph features
(30 numeric features total), together with identifiers, split metadata,
validity, and the binary label. The graph is sparse: directed edges are
aggregated in maps, not a dense adjacency matrix. Forward counters contribute
to `src -> dst`; backward counters contribute to `dst -> src`. Source and
destination entropy/concentration retain original flow orientation. Degree
statistics include self-loops; graph-density numerator excludes them.

`python/validate_features.py` is an independent NetworkX reference checker.
`python/compare_feature_outputs.py` checks exact row/metadata/integer parity
and tolerant floating-point parity between implementations. Full local
sequential outputs were checked on 20 evenly distributed valid windows per
split against the independent reference, with all 30 features checked and
maximum absolute floating-point errors below `6e-11`. Full four-thread OpenMP
outputs matched sequential outputs on every identifier and feature for every
window in all three splits.

The local synthetic CLI fixture exercises repeated and reverse edges,
self-loops, a zero-counter flow, an invalid empty window, and both labels. The
local test script runs it through sequential and OpenMP modes and the
independent NetworkX validator. Actual representative benign and DDoS train
graphs with anonymized weighted edge lists and PNG/PDF plots are in
`results_full/graph_examples/train`; totals reconcile with the validated
sequential features. Cluster MPI/hybrid runs remain pending.

## ML handover

Run `python/build_ml_handover.py` with the feature, manifest, audit, and
handover directories to write flow-only, graph-only, and combined CSV/Parquet
variants, feature metadata, ranges, summaries, and SHA-256 checksums. The
generated handover keeps `label` separate from the feature lists and excludes
identifiers, timestamps, capture information, validity, and attack-category
metadata from `X`. See `HPC_FINAL_HANDOVER/README.md` after generation.

After generation and full local validation, assemble the source, reports,
figures, and archive with:

```powershell
.\.venv\Scripts\python.exe .\python\package_handover.py --project-dir . --handover-dir ..\HPC_FINAL_HANDOVER --archive ..\HPC_FINAL_HANDOVER.zip
```

External validation is not guaranteed to be semantically identical to CIC:
NF input direction/counter definitions can differ from CIC forward/backward
fields. The binary label is DDoS versus non-DDoS under the stated window
policy; do not interpret the external "benign" label as an assurance that
every retained window contains benign-only traffic.

## Project status

Measured local timings, correctness scope, remaining PARAM validation and
next steps are documented in
[`reports/PROJECT_STATUS.md`](reports/PROJECT_STATUS.md) and
[`reports/EXPERIMENT_LOG.md`](reports/EXPERIMENT_LOG.md). Exact cluster blockers
and the run/approval procedure are in
[`reports/PARAM_CLUSTER_READINESS.md`](reports/PARAM_CLUSTER_READINESS.md).
The machine-readable current state is
[`reports/CLUSTER_BENCHMARK_PLAN.json`](reports/CLUSTER_BENCHMARK_PLAN.json).
The current completion checkpoint is
[`reports/FINAL_PROJECT_STATUS.md`](reports/FINAL_PROJECT_STATUS.md).
Automated storage-minimal PARAM Rudra execution (`scripts/run_cluster_benchmarks.sh`, `slurm/run_staged_benchmark.slurm`) and post-run aggregation/plotting (`python/analyze_staged_cluster_results.py`) are documented in
[`reports/PARAM_RUDRA_STORAGE_MINIMAL_GUIDE.md`](reports/PARAM_RUDRA_STORAGE_MINIMAL_GUIDE.md),
[`reports/HPC_STAGE_COMPLETION_REPORT.md`](reports/HPC_STAGE_COMPLETION_REPORT.md),
[`reports/PARAM_RUDRA_GPU_RUNBOOK.md`](reports/PARAM_RUDRA_GPU_RUNBOOK.md), and
[`reports/GPU_MLP_EXPERIMENT_REPORT.md`](reports/GPU_MLP_EXPERIMENT_REPORT.md).
Local Windows timings
are not PARAM cluster performance results and must not be used as cluster
speedup claims.
