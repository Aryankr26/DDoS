# Final project status — cluster phase pending

**Status as of 2026-12-14:** the local CPU graph-feature pipeline and ML data
handover are complete and validated. The requested PARAM Rudra MPI/hybrid
execution and cluster scaling study are **not complete**. This file is a
truthful checkpoint, not a claim that the full cluster project is finished.

## Verified local implementation

- Dataset audit: 19 Parquet files, 89,431,605 scanned rows, 44/44 integrity
  checks passed. Original processed data was not modified.
- Prepared binary inputs: all three splits; the three flow binaries total
  4,292,717,136 bytes. Full sequential and four-thread OpenMP feature outputs
  exist for all splits.
- Eligible feature windows: train 3,176; test 1,780; external validation
  57,344 (62,300 total).
- Full OpenMP outputs match sequential identifiers, labels, integer features,
  and all floating features exactly.
- Independent NetworkX validation checked 20 evenly distributed windows per
  full split, 30 features/window; maximum absolute float errors were
  `7.28e-12`, `5.69e-14`, and `5.82e-11`.
- Local synthetic fixture: 14 flows, four valid windows and one invalid empty
  window. Sequential and two-thread OpenMP CLI outputs match exactly and the
  independent reference passed.
- Local real-data train smoke: 25 windows, 14 valid, 605 eligible flows,
  including benign and DDoS labels. Sequential/OpenMP parity and independent
  checks passed for all 14 valid windows.
- Real benign and DDoS graph examples have anonymized complete weighted edge
  lists in CSV and plots in PNG/PDF. Flow counts, node/edge counts, packet and
  byte totals reconcile with the existing validated sequential rows.
- C++ unit tests, Python syntax checks, and Slurm shell syntax checks passed.

## Cluster blockers

- All four modes passed synthetic and 605-flow real-smoke validation on
  PARAM Rudra. Final jobs 192909-192910 and 192920-192925 completed `0:0`;
  six initial failures (192905-192908, 192911-192912) exposed a CRLF manifest
  and default PMI launcher issue, both fixed and rerun successfully.
- Real outputs matched the saved sequential reference for 14 eligible
  windows, 41 columns, and 420 numeric feature values per mode; max absolute
  float error was 0.0. Synthetic MPI/OpenMP/Hybrid matched synthetic
  sequential for four windows and 120 numeric feature values per mode, also
  with max error 0.0. Output rows were unique; logs and JSON parity reports
  remain in the isolated Rudra smoke directory. Smoke timings are not
  performance evidence.
- The final remote smoke code/data set is 10 files / 115,000 bytes. It was
  transferred after the authorized 10 MiB write/fsync probe, and the final
  file hashes were verified. GCC 12.3/Open MPI 4.1.5 compiled the binaries;
  Python 3.6.8 compatibility and Slurm PMIx launching were verified.
- A larger local representative workload has been prepared from existing
  binaries and validated reference rows: 20 complete train windows, 392,515
  flows, 10 benign and 10 DDoS windows, 18,840,752-byte binary. Its five-file
  transfer candidate totals 18,866,132 bytes. The user approved a 24 MiB
  probe and conditional transfer, but the probe failed at fsync with ENOSPC;
  its temporary file was removed and the representative files were not
  transferred.
- Per-user quota remains unknown and `df` snapshots conflict; latest free
  space was 1,024 KiB. The 4.35 GB full payload remains prohibited from
  transfer; scratch is not user-writable.
- The representative 19-configuration scaling plan and genuine two-node
  MPI/Hybrid dry-runs remain pending. No performance plot, speedup, or
  full-scale result is claimed.
- Audited the saved older DDoS project's source and job evidence locally.
  Those jobs consume raw CSVs and produce 19 columns (3 metadata/target plus
  16 graph features); this current pipeline consumes `HPCFLOW1` binary records
  and manifests and produces 41 columns (11 metadata plus 30 numeric
  features). The old CPU/OpenMP/MPI/Hybrid jobs are not current-pipeline
  correctness or performance results. The latest inventory's 8 remote CSVs
  also conflict with the old archived report's 9-file subset, so the exact
  files must be reconciled before reuse.
- The final remote smoke bundle contains 10 files / 115,000 bytes: current
  source/build/Slurm/reference scripts and only a 605-flow, 25-window train
  fixture plus its baseline. It excludes the full dataset and ML/handover
  artifacts. The initial focused search found none of those files in the
  legacy project tree.
- Existing `/home/amitkumar/hpc_cluster` is about 15 GB, including eight
  representative CSVs totaling about 15.45 GB and about 6.9 MB of benchmark
  results. Those files belong to other project work until compatibility is
  demonstrated; do not overwrite or delete them.
- Rudra reports GCC 12.3, Open MPI 4.1.5, Slurm 23.11.5, the `cpu` partition,
  a 12-hour QoS wall limit, and `MaxTRESPerJob=cpu=10`. Earlier generic
  `--wrap` dry-runs tested additional resource shapes, including two-node
  layouts. Actual-script test-only checks covered both smoke fixtures and all
  four modes; the representative one- and two-node configurations remain to
  be checked after transfer.
- Local Windows lacks MPI/Slurm clients, but the current MPI-capable binary
  has compiled remotely. Prior DDoS cluster results belong to a different
  implementation and cannot be substituted.
- No benchmark speedup, cluster performance, actual job ID/exit code, or
  current-pipeline MPI/Hybrid correctness result is claimed. Scheduler quote
  numbers from `--test-only` are not submitted job IDs.

## Prepared next actions

1. Obtain approval for the 24 MiB bounded write check and selective transfer
   of the five-file, 18,866,132-byte representative bundle; verify all hashes.
2. Run actual-script `sbatch --test-only` checks for the 19 planned
   configurations, including two-node MPI/Hybrid under the 10-CPU cap.
3. Request separate approval, then submit 19 configuration jobs with three
   repetitions each: sequential/1, OpenMP and MPI/1/2/4/6/8/10, Hybrid/4/6/8/10,
   plus two-node 10-core MPI and Hybrid.
4. Validate every output against the preserved sequential subset, collect
   `sacct`, logs, timing phases, memory and rank loads, then generate measured
   PNG/PDF plots with `summarize_cluster_benchmarks.py`.
6. Only after all data and plot QA passes, update the handover folder,
   `HANDOVER_MANIFEST.json`, and ZIP. The existing validated handover ZIP has
   been preserved unchanged.

See `PARAM_CLUSTER_READINESS.md` and `CLUSTER_BENCHMARK_PLAN.json` for the
manual command sequence and machine-readable blocker state.
