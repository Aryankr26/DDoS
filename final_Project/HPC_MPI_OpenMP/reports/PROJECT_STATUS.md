# Project status

## Completed locally

- Audited all 19 Parquet files (89,431,605 rows) with bounded batches; all
  44 recorded integrity checks passed.
- Prepared all three splits as sorted binary input plus manifests and reconciled
  their window flow counts.
- Implemented the shared C++ feature engine and sequential/OpenMP execution.
- Completed full-data sequential and four-thread OpenMP runs for train, test,
  and external validation.
- Independent NetworkX validation checked 20 evenly distributed valid
  windows per split, all 30 features per window. Maximum absolute floating
  error was `7.28e-12` (train), `5.69e-14` (test), and `5.83e-11`
  (external validation). Integer features and identifiers matched exactly.
- Full OpenMP outputs matched the sequential outputs for all windows, metadata,
  integer features, and floating-point features in all splits (maximum absolute
  error `0`).
- Local C++ unit tests and Python syntax checks passed.
- Added a deterministic 14-flow synthetic CLI fixture. Sequential and
  two-thread OpenMP executions passed the independent NetworkX reference and
  exact full-output parity checks.
- Re-ran the existing 25-window train smoke fixture locally: 14 valid windows,
  605 eligible flows, 11 benign and 3 DDoS windows. This fixture is suitable
  for later cluster smoke testing after approval.
- Exported actual representative benign and DDoS CIC train-window weighted
  edge lists with anonymized node IDs and PNG/PDF plots. Edge counts, packet
  totals, byte totals, and forward record counts reconcile with the existing
  validated sequential feature rows.
- Prepared a repeated-run Slurm driver, cluster readiness checklist, and
  actual-results-only benchmark plotter. No transfer helper is retained.
- The ML handover generator creates CSV and Parquet flow-only, graph-only, and
  combined variants with split manifests, feature dictionary, ranges, and
  checksums.

## Not completed / not claimed

- Full-dataset MPI/Hybrid execution and cluster scaling are not complete.
  Current-pipeline smoke validation passed for sequential, OpenMP, MPI, and
  Hybrid on both synthetic and 605-flow real inputs.
- Actual smoke jobs 192905-192912 included six initial failures from the
  synthetic CRLF manifest and Slurm/Open MPI PMI mismatch. After fixes,
  192909-192910 and retries 192920-192925 completed `0:0`; all final parity
  checks passed. The first failures are retained and documented.
- Real smoke outputs matched the saved 41-column sequential reference for
  14 windows and 420 numeric feature values per mode (max float error 0.0).
  Synthetic parallel outputs matched sequential for four windows and 120
  numeric values per mode (max float error 0.0). Smoke timings are not
  performance claims.
- The final smoke bundle contains 10 files / 115,000 bytes; hashes were
  verified. Workspace usage after smoke outputs/reports was 518,756 bytes.
  The 10 MiB storage probe passed, but personal quota remains unknown.
- A local representative subset of 20 complete train windows / 392,515 flows
  (10 windows per label) was sliced from existing prepared binaries and
  validated against the preserved sequential output. Its proposed five-file
  transfer totals 18,866,132 bytes. The separately authorized 24 MiB probe
  failed at fsync with ENOSPC; its temporary file was removed and no workload
  files were transferred.
- Free-space snapshots conflict (latest 1,024 KiB); scratch is not writable.
  The 4.35 GB full payload remains prohibited from transfer. Full-scale
  performance, speedup plots, and two-node MPI/Hybrid runs are not claimed.
- The archived previous HPC project was audited locally: its raw-CSV CPU/MPI/
  Hybrid programs output 19 columns, versus 41 columns (11 metadata plus 30
  numeric features) for this processed-binary pipeline. Its prior job logs
  and performance results are not reusable as current-pipeline validation or
  measurements. The latest inventory reports 8 remote representative CSVs,
  while the older benchmark archive documents 9; reconcile before reuse.
- GCC 12.3/Open MPI 4.1.5 built the current binaries. The Python 3.6.8
  fixture/comparison compatibility and `srun --mpi=pmix_v4` fixes are verified.
- Eight actual-script 10-minute dry-runs passed (quotes 192897-192904); six
  post-fix retry dry-runs passed (quotes 192914-192919). These quote values
  are not job IDs.
- Rudra reports 48 physical cores/node, 2 x 24, 1 thread/core, Slurm 23.11.5,
  and `MaxTRESPerJob=cpu=10` with a 12-hour QoS limit. The current job cap
  permits 1/2/4/6/8/10 CPU benchmark points.
- Full end-to-end model training and predictive evaluation are outside scope.

## Dataset summary

| Split | Flow rows | Unique windows | Valid windows | Invalid windows | Valid benign | Valid DDoS |
|---|---:|---:|---:|---:|---:|---:|
| CIC train | 50,063,112 | 5,482 | 3,176 | 2,306 | 896 | 2,280 |
| CIC test | 19,881,726 | 4,873 | 1,780 | 3,093 | 904 | 876 |
| External validation | 19,486,767 | 72,170 | 57,344 | 14,826 | 56,070 | 1,274 |

The CIC window Parquet tables contain same-capture, same-window rows in
multiple files. The audit merges those window entries for processing without
changing source files. External windows with more than 5% other-attack flows
are excluded by the current policy.

## Next milestone

Use the focused read-only current-file hash/schema inventory in
`PARAM_CLUSTER_READINESS.md` to check reuse and reconcile the 8-vs-9 CSV
inventory discrepancy. If files are missing, request separate transfer
approval and stage only the smoke bundle into its isolated directory. Compile
and dry-run there; obtain separate submission approval before synthetic and
real-smoke execution. Keep full-data jobs blocked until approved storage exists.
Keep ML modeling a separate phase.
