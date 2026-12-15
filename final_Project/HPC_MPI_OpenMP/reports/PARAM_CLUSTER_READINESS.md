# PARAM Rudra readiness and execution procedure

**State (2026-12-14):** all four modes now pass both synthetic and 605-flow
real-smoke parity on PARAM Rudra. The initial jobs exposed a CRLF manifest
issue and Open MPI/Slurm PMIx launcher mismatch; focused fixes were approved,
transferred, and verified. The original smoke batch had six failures and two
passes; the six corrected retries completed successfully. Full-scale
benchmarking is blocked because the separately authorized 24 MiB storage
probe failed with `ENOSPC`; the conditional representative transfer did not
proceed. The full 4.35 GB payload remains prohibited from transfer.

## Current verified blockers

The latest user-provided Rudra inspection reports:

- Login node `login02`; association account/QOS `cdacd` / `chuk_delhi`.
  The requested `cpu` partition is up; `standard` and `gpu` are also available.
- Space snapshots conflict: user-provided `df -h` reported 73 MB free, prior
  live checks reported 765,952 and 68,608 KiB, and the latest check reported
  1,024 KiB; the filesystem rounds to 100% used. `quota -s/-v` returned no
  per-user quota. The 10 MiB smoke probe passed, but the separately authorized
  24 MiB representative probe failed at fsync with `No space left on device`.
  Its temporary file was removed; the representative transfer did not occur.
- Scratch has about 120 TB globally free, but its root is not writable by this
  account and the user's `/scratch` directories do not exist. The approved
  smoke destination is under `/home`, not scratch.
- The existing `/home/amitkumar/hpc_cluster` occupies about 15 GB. Its
  `data/representative_subset` has eight CSV files totaling about 15.45 GB;
  existing benchmark results occupy about 6.9 MB. Do not delete or overwrite
  these files.
- The prepared local full-data flow binaries, manifests, references, smoke
  fixture, and source selected for a no-reuse transfer total about 4.35 GB.
  The user's instruction is to **not transfer this full payload**. The initial
  remote audit found none of the current smoke files; the explicitly approved
  minimum smoke transfer is complete.
- The project parent is owned by `amitkumar`, mode 775, and writable. The
  isolated destination
  `/home/amitkumar/hpc_cluster/current_30_feature_smoke` was created after
  the probe. The approved 10-file bundle was transferred, all sizes and
  hashes matched the local manifest. The generator, comparator, and PMIx
  launcher fixes were separately approved and hash-verified.
  Workspace usage was 518,756 bytes after smoke outputs and validation reports.
  No unrelated remote files were overwritten or removed.
- GCC `compiler/gcc/12.3` and Open MPI `compiler/openmpi/4.1.5` loaded
  successfully. The transferred compile script built both current executables
  with `g++` 12.3.0 and `mpicxx` Open MPI 4.1.5. Python 3.6.8 compatibility
  was fixed, the LF-only synthetic manifest is generated, and Open MPI uses
  Slurm's available `pmix_v4` plugin. Smoke computations ran only on `rdcn20`.
- `MaxTRESPerJob=cpu=10`, and the QoS maximum wall time is 12 hours. The
  requested 1/2/4/6/8/10 CPU points fit the verified limit. The site reports
  48 physical cores/node, but the account limit still caps each job at 10.
- Node topology is now verified as 48 physical cores/node, 2 sockets,
  24 cores/socket, 1 thread/core, and 192032 MB configured memory. There were
  22 idle nodes at inspection time, which is not a reservation or guarantee.
- Slurm is 23.11.5. Local Windows has no `mpicxx`, `mpiexec`, `sbatch`,
  `sacct`, or `scontrol`.
- The local 20-window representative workload contains 392,515 complete
  prepared flows (10 benign and 10 DDoS windows), with an 18,840,752-byte
  binary and preserved sequential-reference rows. It is not yet transferred:
  the five-file candidate totals 18,866,132 bytes. The user authorized a
  24 MiB probe and conditional transfer; the probe failed and the current
  home filesystem reports only 1,024 KiB free.

The older
[`ENVIRONMENT_VERIFICATION.md`](/D:/HPC/hpc_cluster/ENVIRONMENT_VERIFICATION.md)
records other DDoS programs and must not be used as evidence that this
processed-Parquet MPI/hybrid implementation ran successfully.

## Live resource and scheduler verification

Read-only checks on `login02` on 2026-12-14 confirmed the `cpu` partition is
UP with 36 nodes; `standard` is also UP with 36 nodes and `gpu` with 2. The
`cdacd` association exposes QoS `chuk_delhi`; the QoS reports `cpu=10` and
12:00:00 maximum wall time. GCC 12.3/Open MPI 4.1.5 loaded and reported the
expected compiler versions. Compilation ran on the login node; no benchmark
or compute workload ran there.

The parent's write bit and owner were verified (`amitkumar`, mode 775).
`quota -s` and `quota -v` returned no per-user quota. The authorized bounded
10 MiB write/fsync probe passed and removed only its temporary file. The
approved 10-file smoke bundle was then transferred and its remote sizes and
SHA-256 hashes matched. Full-data staging remains prohibited.

`sbatch --test-only --wrap=/bin/true` accepted single-node OpenMP and MPI
resource shapes at 1/2/4/6/8/10 CPUs, Hybrid at 4/6/8/10 CPUs (2 ranks x 2/3/4/5
threads), and sequential at 1 CPU. It also accepted two-node MPI (10 ranks,
5/node) and two-node Hybrid (2 ranks, 1/node x 5 threads). The two-node dry-run
quote numbers were 192870 and 192871; **these are not submitted job IDs**.
These checks validate scheduler resource shapes only, not the current Slurm
scripts or program. They ran no workload. Current script syntax was separately
checked locally with `bash -n`.

## Audit of existing code and previous CPU/MPI/Hybrid results

The local copy of the pre-existing `D:\HPC\hpc_cluster` project contains
`src/graph_common.hpp`, `benchmark_graph_openmp.cpp`,
`benchmark_graph_mpi.cpp`, and `benchmark_graph_hybrid.cpp`. That program
parses raw CIC CSV files under `01-12` and `03-11`, groups by capture and
five-second timestamp, and writes a 19-column output (3 metadata/target fields
and 16 graph features). The current
[`HPC_MPI_OpenMP` pipeline](/D:/HPC/final_Project/HPC_MPI_OpenMP) instead reads
`HPCFLOW1` version-1 binary records (48 bytes/flow) with a window manifest and
writes 41 columns (11 metadata fields and all 30 current numeric features).
The feature definitions and schemas differ. The old executables and their
results are therefore not compatible correctness references or benchmark
results for the current implementation.

| Prior cluster evidence | What it verifies | Reuse decision |
|---|---|---|
| Jobs 191389/191390: old synthetic MPI/Hybrid smoke | Legacy MPI/hybrid ran and matched legacy OpenMP output | Site/toolchain capability evidence only |
| Jobs 191404/191405: old 20,000-flow MPI/Hybrid smoke | Legacy 19-column results matched that project's Python reference | Not current 30-feature validation |
| Jobs 191626-191628: old CPU/OpenMP/MPI/Hybrid representative-subset runs | Legacy 36,062,303-flow run, 5,530 windows, 19 columns | Do not reuse as current-pipeline benchmark |
| Jobs 191670, 191672, 191673: old serial repeat CPU/OpenMP/MPI/Hybrid | Legacy 19-column outputs matched one another | Historical site evidence only; not current results |

The archived legacy performance report records these actual timings. They are
listed to complete the job audit, not as results for the current pipeline:

| Legacy run group | Sequential | OpenMP-8 | MPI-8 | Hybrid-4x2 |
|---|---:|---:|---:|---:|
| Co-scheduled, jobs 191626-191628 (s) | 32.0878 | 19.0373 | 7.8329 | 9.9630 |
| Serial repeat, jobs 191670/191672/191673 (s) | 32.6080 | 19.8902 | 7.7262 | 10.6384 |

Both groups reported successful exit codes and output parity across 5,530
windows/19 columns for that legacy subset. The second group is one repeat, not
a statistically robust benchmark. Its timings and speedups are deliberately
excluded from current-project plots and tables.

These old sources and reports remain valuable for the verified Rudra module
names, scheduler options, working-directory conventions, and prior site
capability. Their performance numbers must not be mixed into plots or speedup
tables for this 30-feature project. The old binary executables cannot process
the current `HPCFLOW1` input; current executables cannot consume the old CSV
tree without repeating a different preprocessing path.

There is a file-count discrepancy to resolve before reusing data: the latest
resource inventory reports eight remote representative CSVs totaling about
15.45 GB, while the archived old benchmark report documents nine CSVs and
36,062,303 flows. Do not assume the old benchmark subset is still intact or
that any of those raw CSVs are current prepared inputs. The inventory reports
conflicting home free-space snapshots (73 MB from the user's latest output;
about 748 MiB from a later `df -Pk` check). The 10-CPU/12-hour limit is
confirmed.

## Minimum current-pipeline smoke bundle

The full local input/reference payload is not needed to validate compilation
and smoke correctness. The final **10 files total 115,000 bytes** and support
the current compile script, repeated-run Slurm driver, deterministic
synthetic fixture, exact 605-flow real train smoke fixture, saved sequential
reference, and standard-library-only output comparison. The smoke fixture has
25 manifest windows, 14 eligible windows, and 420 independently checked
numeric features; the local independent reference's maximum absolute float
error was `9.094947017729282e-13`.

| Relative path | Bytes | Local SHA-256 |
|---|---:|---|
| `src/graph_features.cpp` | 12025 | `0DBE3E0B0F988C0491704FB7DFAC041A9C8DC9EDB0F39F048E90DD0F43ECE535` |
| `src/graph_features.hpp` | 2185 | `9CC1861C4D8DE774A4FC167EDA9081028DA4E9113920FF83E06B6FB5CE5874F4` |
| `src/graph_processor.cpp` | 40434 | `6CB9930D0A9726971076A583DDDA9BCEB46950C531A127685E46491151168F48` |
| `scripts/compile_cluster.sh` | 502 | `EEDE8C9703EFA21BC9A3C38DAC42E061EBB8B893E7F6EEE2D2F1226F020B2AED` |
| `slurm/run_scaling.slurm` | 5453 | `E6B71C39B09A0291FD985BCBEE8CD62BFFA43034374B5C351E47B133F789866E` |
| `python/create_mpi_smoke_fixture.py` | 4091 | `FBF5BC1583E96247D1C6D47B7815A1027D5E50023ED21C0D29924DF8DDF619C1` |
| `python/compare_feature_outputs.py` | 4027 | `AD12F437149642155FCC504C28CF59D73B3ED4135673F483E3765D885A78C851` |
| `data_prepared_smoke/train.flows.bin` | 32816 | `F938EF22ACD6E79DE8423288A38CB5D5DD22D76645AD1D31244A9518EA0EED63` |
| `data_prepared_smoke/train.windows.csv` | 5584 | `0AEBCD7ADFBE3684229D3AF28A5FEA167F41BBFF451BF270C9D3E49DD0BCEEB9` |
| `data_prepared_smoke/train.features.csv` | 7883 | `3A4034FBC39DCAF1CE3620316A0A670243D4E46F797CFBC0AD58DC0BBF2FF2D0` |

The initial 114,954-byte bundle was approved, transferred, and verified. The
user subsequently approved three exact file replacements to add Python 3.6
support, LF-only manifests, and `pmix_v4` Slurm launching; their final hashes
are shown above. The final 10-file remote set is 115,000 bytes. The destination is isolated at
`/home/amitkumar/hpc_cluster/current_30_feature_smoke`; no unrelated files
were overwritten. The following commands document the initial selective
transfer and do not include the full dataset:

```powershell
$root = 'D:\HPC\final_Project\HPC_MPI_OpenMP'
$archive = 'D:\HPC\final_Project\HPC_MPI_OpenMP\current_30_feature_smoke.tar.gz'
tar.exe -czf $archive -C $root `
  src\graph_features.cpp src\graph_features.hpp src\graph_processor.cpp `
  scripts\compile_cluster.sh slurm\run_scaling.slurm `
  python\create_mpi_smoke_fixture.py python\compare_feature_outputs.py `
  data_prepared_smoke\train.flows.bin `
  data_prepared_smoke\train.windows.csv `
  data_prepared_smoke\train.features.csv

cmd /c "type D:\HPC\final_Project\HPC_MPI_OpenMP\current_30_feature_smoke.tar.gz | ssh paramrudra-amit ""mkdir -p /home/amitkumar/hpc_cluster/current_30_feature_smoke && tar -xzf - -C /home/amitkumar/hpc_cluster/current_30_feature_smoke"""
```

This command documents the initial transfer only; do not rerun it without a
new file-by-file mismatch review and authorization. The selective transfer
completed after the authorized bounded write verification passed. No
full-data file, ML-ready dataset, handover archive, or prior benchmark result
is in this bundle.

## Bounded smoke storage calculation

The approved smoke workflow has a conservative **10 MiB (10,485,760-byte)
project-space budget**. This excludes the full dataset and keeps output sizes
bounded:

| Component | Budget (bytes) | Basis |
|---|---:|---|
| Approved transfer bundle | 115000 | Current 10-file set after approved compatibility fixes |
| Generated synthetic input/manifest | 1583 | Measured local deterministic fixture |
| Eight real/synthetic feature outputs | 63064 | 8 x the 7,883-byte real-smoke baseline |
| Temporary MPI rank parts/workload metadata | 65536 | Bounded allowance; rank parts are removed after merge |
| Sequential and MPI compiled binaries | 8388608 | 8 MiB cap; verify actual sizes after compile |
| SLURM logs, metrics, run info and parity reports | 1048576 | 1 MiB cap for the 8 one-repetition smoke jobs |
| **Component sum** | **9682367** | |
| **Rounded required budget** | **10485760** | **10 MiB** |

The real-smoke binary, window manifest, and sequential baseline are inside the
transferred bundle. The 8 MiB executable allowance and 1 MiB log allowance
are ceilings, not measured cluster sizes. After transfer, compilation, and
synthetic fixture generation and smoke validation, the workspace occupied
518,756 bytes, within
the 10 MiB budget. Preserve this budget and stop before exceeding it. The
bounded probe's temporary 10 MiB file was fsynced, size-checked, and removed;
the destination was empty before the bundle stream. No existing data was
touched.

## Reproducible read-only audit of existing Rudra artifacts

The focused expected-name check has already returned no current-pipeline
bundle files under the remote project tree. The broader read-only inventory
below is retained for follow-up if prepared binaries/manifests or feature
outputs are discovered elsewhere.

Run this in the authenticated Rudra terminal. It only lists metadata, source
hashes, and CSV headers; it does not modify files or submit jobs.

```bash
cd /home/amitkumar/hpc_cluster
printf '%s\n' '--- existing project file inventory ---'
find bin src scripts reports results tests data -maxdepth 4 -type f \
  \( -name 'graph_processor*' -o -name '*.flows.bin' -o -name '*.windows.csv' \
     -o -name '*.features.csv' -o -name '*benchmark*.csv' -o -name '*.slurm' \
     -o -name '*.out' -o -name '*.err' \) \
  -printf '%p\t%s bytes\n' 2>/dev/null | sort
printf '%s\n' '--- source hashes for similarly named code ---'
for f in src/graph_features.cpp src/graph_features.hpp src/graph_processor.cpp \
         scripts/compile_cluster.sh scripts/compile_mpi.sh scripts/compile_hybrid.sh; do
  if [ -f "$f" ]; then sha256sum "$f"; else printf 'MISSING\t%s\n' "$f"; fi
done
printf '%s\n' '--- current smoke bundle candidates (hash if already present) ---'
for f in slurm/run_scaling.slurm python/create_mpi_smoke_fixture.py \
         python/compare_feature_outputs.py data_prepared_smoke/train.flows.bin \
         data_prepared_smoke/train.windows.csv data_prepared_smoke/train.features.csv; do
  if [ -f "$f" ]; then sha256sum "$f"; else printf 'MISSING\t%s\n' "$f"; fi
done
printf '%s\n' '--- prepared input formats, if any ---'
find data -type f \( -name '*.flows.bin' -o -name '*.windows.csv' \) \
  -printf '%p\t%s bytes\n' 2>/dev/null | sort
printf '%s\n' '--- candidate feature schemas ---'
find results -type f -name '*.csv' -maxdepth 5 -print 2>/dev/null | sort | head -n 40 |
while IFS= read -r f; do
  printf '\n%s\t' "$f"
  head -n 1 "$f"
done
printf '\n%s\n' '--- representative CSV names, sizes, headers only ---'
find data/representative_subset -maxdepth 3 -type f -name '*.csv' \
  -printf '%p\t%s bytes\n' 2>/dev/null | sort
find data/representative_subset -maxdepth 3 -type f -name '*.csv' -print 2>/dev/null |
while IFS= read -r f; do printf '\n%s\t' "$f"; head -n 1 "$f"; done
printf '\n%s\n' '--- existing binaries, if present ---'
for f in bin/graph_processor bin/graph_processor_mpi; do
  [ ! -f "$f" ] || { sha256sum "$f"; "$f" --help 2>&1 | head -n 3; }
done
printf '\n%s\n' '--- current git/worktree state ---'
git status --short
```

Compare any candidates against local source/input SHA-256 values in the table
above and schemas before deciding they are reusable:

- A prepared input is reusable only if it is the `HPCFLOW1` version-1,
  48-byte-record format and its hash/count matches the local prepared-input
  report.
- A feature CSV is reusable only if it has all 30 current numeric features,
  current metadata/labels, and matches the expected split/windows. Earlier
  19-column outputs are not interchangeable.
- Source files are reusable only if their hashes match this current pipeline.
- Earlier representative raw CSVs and benchmark logs are not presumed
  compatible. Their existing presence alone is not a reason to rewrite,
  remove, or repurpose them.

The exact local SHA-256 list can be produced in PowerShell:

```powershell
Get-FileHash `
  D:\HPC\final_Project\HPC_MPI_OpenMP\src\graph_features.cpp, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\src\graph_features.hpp, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\src\graph_processor.cpp, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\scripts\compile_cluster.sh, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\slurm\run_scaling.slurm, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\python\compare_feature_outputs.py, `
  D:\HPC\final_Project\HPC_MPI_OpenMP\python\validate_cluster_matrix.py `
  -Algorithm SHA256
```

## Transfer decision

The user explicitly approved the initial 114,954-byte selective bundle and
three subsequent exact file replacements. Before transfer, all ten expected
paths were missing under `hpc_cluster`. The 10 MiB bounded write/fsync probe
succeeded and its exact temporary file was removed. All final smoke source
and data file sizes/hashes were verified. The compatible generator and
comparison script ran under Python 3.6.8; the Slurm runner uses the available
`pmix_v4` integration. Workspace usage after smoke outputs and validation
reports was 518,756 bytes.

Do not transfer the full 4.35 GB payload, use another user's path, delete
existing data, or bypass storage limits. The user authorized a separate
24 MiB write/fsync probe and conditional representative transfer. The probe
failed with `No space left on device` at fsync; the exact temporary file was
removed and no representative file was transferred. The last `df -Pk`
reported only 1,024 KiB free. The local runner hash is
`E6B71C39B09A0291FD985BCBEE8CD62BFFA43034374B5C351E47B133F789866E`, while
the current remote runner hash is `95CBC9FF71575B65CE5263EC2B5184B08D2F2C6C5F3364AE901D949C0DAC2C78`.
The other four workload files are missing. Obtain admin-approved quota or
restored storage before retrying; retain the full-data prohibition.

## Compile, fixture generation, and actual-script dry-runs

Completed on Rudra after transfer:

```bash
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
bash scripts/compile_cluster.sh
bin/graph_processor --help
python3 python/create_mpi_smoke_fixture.py --output-dir data_prepared_synthetic
```

GCC 12.3/Open MPI 4.1.5 compiled both executables. Python 3.6.8 generated the
synthetic 14-flow fixture after the approved compatibility edit. The fixture
covers duplicate directed edges, reverse counters, self-loops, zero-counter
flows, both labels, and one invalid empty window. The real train smoke input
has 25 manifest windows, 14 eligible windows, and 605 flows (11 benign, 3
DDoS). `bash -n` passed for the Slurm and compile scripts. Actual-script
`sbatch --test-only` checks passed for:

| Fixture | Mode | Nodes | Tasks x CPUs/task | Total CPUs | Test-only quote |
|---|---|---:|---:|---:|---:|
| Synthetic | Sequential | 1 | 1 x 1 | 1 | 192897 |
| Synthetic | OpenMP | 1 | 1 x 2 | 2 | 192898 |
| Synthetic | MPI | 1 | 2 x 1 | 2 | 192899 |
| Synthetic | Hybrid | 1 | 2 x 2 | 4 | 192900 |
| Real smoke | Sequential | 1 | 1 x 1 | 1 | 192901 |
| Real smoke | OpenMP | 1 | 1 x 2 | 2 | 192902 |
| Real smoke | MPI | 1 | 2 x 1 | 2 | 192903 |
| Real smoke | Hybrid | 1 | 2 x 2 | 4 | 192904 |

All eight requests used `--time=00:10:00`. These are scheduler quote numbers
only, **not submitted job IDs**, and they did not execute workloads. The
earlier generic `--wrap=/bin/true` checks also remain resource-shape evidence
only.

The user separately approved the original smoke jobs and six retries after
the first batch exposed two failures. Initial job IDs and outcomes:

| Job IDs | Fixture/mode | Result | Failure reason, where applicable |
|---|---|---|---|
| 192905-192906 | Synthetic sequential/OpenMP | FAILED 1:0 | CRLF header caused `Manifest missing field label` |
| 192907-192908 | Synthetic MPI/Hybrid | FAILED 1:0 | Open MPI launched through `srun` without PMIx |
| 192909-192910 | Real sequential/OpenMP | COMPLETED 0:0 | — |
| 192911-192912 | Real MPI/Hybrid | FAILED 1:0 | Open MPI launched through `srun` without PMIx |

After making the fixture LF-only, updating the Python 3.6 comparator, and
selecting `srun --mpi=pmix_v4`, retry jobs 192920-192925 all completed
`COMPLETED 0:0` on `rdcn20`:

| Job ID | Fixture/mode | Allocation | State/exit |
|---:|---|---|---|
| 192920 | Synthetic sequential | 1 CPU | COMPLETED 0:0 |
| 192921 | Synthetic OpenMP | 2 CPUs | COMPLETED 0:0 |
| 192922 | Synthetic MPI | 2 ranks x 1 CPU | COMPLETED 0:0 |
| 192923 | Synthetic Hybrid | 2 ranks x 2 CPUs | COMPLETED 0:0 |
| 192924 | Real smoke MPI | 2 ranks x 1 CPU | COMPLETED 0:0 |
| 192925 | Real smoke Hybrid | 2 ranks x 2 CPUs | COMPLETED 0:0 |

The retained logs are `graph-scale-<jobid>.out/.err` in the isolated remote
directory. The first-batch failure logs are retained too.

All real outputs (jobs 192909, 192910, 192924, 192925) match the saved
sequential reference: 14 eligible windows, 41-column schema, 420 numeric
feature values checked per run, and maximum absolute float error 0.0. All
synthetic parallel outputs (192921-192923) match the synthetic sequential
output (192920): four eligible windows, 41 columns, 120 numeric feature
values checked per run, maximum absolute float error 0.0. All output rows
have unique window indices; no eligible window was omitted or duplicated.
The comparer requires exact metadata and integer values and tolerances
`rel_tol=1e-12`, `abs_tol=1e-12`. The reports are under
`results_cluster/validation/`. These small smoke timings are not performance
evidence.

Further outputs should be compared to their sequential reference with
`python3 python/compare_feature_outputs.py`; exact identifiers, labels, and
integer features are required, with float tolerances
`rel_tol=1e-12`, `abs_tol=1e-12`. The exact dry-run examples below were used:

```bash
# Synthetic sequential / 1 CPU
sbatch --test-only --nodes=1 --ntasks=1 --cpus-per-task=1 --time=00:10:00 \
  --export=ALL,BENCH_MODE=sequential,SPLIT=train,CORE_COUNT=1,REPETITIONS=1,DATA_TAG=synthetic \
  slurm/run_scaling.slurm

# Synthetic OpenMP / 2 CPUs
sbatch --test-only --nodes=1 --ntasks=1 --cpus-per-task=2 --time=00:10:00 \
  --export=ALL,BENCH_MODE=openmp,SPLIT=train,CORE_COUNT=2,REPETITIONS=1,DATA_TAG=synthetic \
  slurm/run_scaling.slurm

# Synthetic MPI / 2 ranks x 1 CPU
sbatch --test-only --nodes=1 --ntasks=2 --cpus-per-task=1 --time=00:10:00 \
  --export=ALL,BENCH_MODE=mpi,SPLIT=train,CORE_COUNT=2,REPETITIONS=1,DATA_TAG=synthetic \
  slurm/run_scaling.slurm

# Synthetic hybrid / 2 ranks x 2 OpenMP threads
sbatch --test-only --nodes=1 --ntasks=2 --cpus-per-task=2 --time=00:10:00 \
  --export=ALL,BENCH_MODE=hybrid,SPLIT=train,CORE_COUNT=4,REPETITIONS=1,DATA_TAG=synthetic \
  slurm/run_scaling.slurm
```

Once approved storage and full-data inputs exist, an example full-data dry-run
for one 8-core MPI configuration is:

```bash
sbatch --test-only --nodes=1 --ntasks=8 --cpus-per-task=1 --time=12:00:00 \
  --export=ALL,BENCH_MODE=mpi,SPLIT=train,CORE_COUNT=8,REPETITIONS=3,DATA_TAG=full,PHYSICAL_CORE_BINDING_CONFIRMED=YES \
  slurm/run_scaling.slurm
```

Set `PHYSICAL_CORE_BINDING_CONFIRMED=YES` only after confirming site binding.
`--test-only` does not run the benchmark; it only asks Slurm to validate the
requested allocation. The smoke jobs above were submitted only after explicit
approval; future scaling batches still require separate explicit approval.

For future benchmark jobs, obtain explicit submission approval and review
each `sbatch --test-only` result. Compare each output to its sequential
reference with `python3 python/compare_feature_outputs.py`; exact identifiers,
labels, and integer features are required, with float tolerances
`rel_tol=1e-12`, `abs_tol=1e-12`.

The following are exact real-smoke dry-runs using the included 605-flow train
fixture and local sequential baseline:

```bash
# Real smoke: sequential, 1 CPU
sbatch --test-only --nodes=1 --ntasks=1 --cpus-per-task=1 --time=00:10:00 \
  --export=ALL,BENCH_MODE=sequential,SPLIT=train,CORE_COUNT=1,REPETITIONS=1,DATA_TAG=real_smoke \
  slurm/run_scaling.slurm

# Real smoke: OpenMP, 2 CPUs
sbatch --test-only --nodes=1 --ntasks=1 --cpus-per-task=2 --time=00:10:00 \
  --export=ALL,BENCH_MODE=openmp,SPLIT=train,CORE_COUNT=2,REPETITIONS=1,DATA_TAG=real_smoke \
  slurm/run_scaling.slurm

# Real smoke: MPI, 2 ranks x 1 CPU
sbatch --test-only --nodes=1 --ntasks=2 --cpus-per-task=1 --time=00:10:00 \
  --export=ALL,BENCH_MODE=mpi,SPLIT=train,CORE_COUNT=2,REPETITIONS=1,DATA_TAG=real_smoke \
  slurm/run_scaling.slurm

# Real smoke: Hybrid, 2 ranks x 2 OpenMP threads (4 CPUs)
sbatch --test-only --nodes=1 --ntasks=2 --cpus-per-task=2 --time=00:10:00 \
  --export=ALL,BENCH_MODE=hybrid,SPLIT=train,CORE_COUNT=4,REPETITIONS=1,DATA_TAG=real_smoke \
  slurm/run_scaling.slurm
```

Those real-smoke commands were submitted after approval as jobs 192909,
192910, 192924, and 192925, with MPI/Hybrid rerun after the PMIx fix. Compare
future benchmark outputs against the saved baseline. Example for MPI:

```bash
python3 python/compare_feature_outputs.py \
  --expected data_prepared_smoke/train.features.csv \
  --actual results_cluster/real_smoke/train/mpi/cores_2/job_<MPI_JOB_ID>/repetition_1.features.csv \
  --report results_cluster/real_smoke/train/mpi/cores_2/job_<MPI_JOB_ID>/parity.json
```

Repeat with the actual `openmp`, `hybrid`, and `sequential` paths/job IDs.
The checker requires an identical 41-column schema, exact metadata/order and
integer features, and floating-point agreement at `1e-12` for all 14 eligible
windows and all 30 numeric features.

## Full-data benchmark matrix after storage/allocation approval

`slurm/run_scaling.slurm` runs three repetitions per submitted configuration
and writes per-repetition feature outputs, C++ metrics, run metadata, and MPI
rank workload files. It uses the same `-O3 -std=c++17 -fopenmp` compiler flags
for sequential/OpenMP and MPI/hybrid. Its `--threads-per-core=1` request and
runtime physical-core confirmation gate reflect the newly supplied
one-thread-per-core topology.

The current scaling matrix is 1, 2, 4, 6, 8, and 10 CPUs, with three
repetitions per feasible mode/size:

- Sequential: one core only.
- OpenMP: 1/2/4/6/8/10 threads.
- MPI: 1/2/4/6/8/10 ranks.
- True hybrid: 4/6/8/10 cores as 2 ranks x 2/3/4/5 threads. Hybrid 1- and
  2-core points fail the current mode guard and are not feasible.

The 10-core two-node MPI and Hybrid resource shapes passed allocation-only
dry-runs. Actual multi-node execution remains untested and requires successful
current-script dry-runs, matching smoke validation, and separate job-submission
approval. Requests above 10 CPUs remain prohibited by the current QOS.

After the representative files and updated runner are approved, transferred,
and hash-verified, these two-node representative dry-runs will verify the
actual `run_scaling.slurm` options without running workloads:

```bash
# 10-rank MPI, 5 ranks per node
sbatch --test-only --partition=cpu --nodes=2 --ntasks=10 --ntasks-per-node=5 \
  --cpus-per-task=1 --time=00:30:00 \
  --export=ALL,BENCH_MODE=mpi,SPLIT=train,CORE_COUNT=10,REPETITIONS=1,DATA_TAG=representative \
  slurm/run_scaling.slurm

# 2-rank Hybrid, one rank per node, 5 threads per rank
sbatch --test-only --partition=cpu --nodes=2 --ntasks=2 --ntasks-per-node=1 \
  --cpus-per-task=5 --time=00:30:00 \
  --export=ALL,BENCH_MODE=hybrid,SPLIT=train,CORE_COUNT=10,REPETITIONS=1,DATA_TAG=representative \
  slurm/run_scaling.slurm
```

After the representative bundle is staged, run `sbatch --test-only` for every
planned configuration. The 19-job plan contains sequential/1 core, OpenMP
and MPI at 1/2/4/6/8/10 cores, Hybrid at 4/6/8/10 cores, plus two-node
10-core MPI and Hybrid. Set `REPETITIONS=3`; hybrid uses two ranks with 2/3/4/5
threads each. Do not submit until separately approved. The current matrix
validator checks the full-data matrix; adapt its expected dataset tag and
reference path before using it for this representative subset. Retain `sacct`
and logs for every job.

After copying actual logs/results back, run
`python\summarize_cluster_benchmarks.py` locally. It emits only measured PNG/PDF
plots for execution time, ideal/actual speedup, efficiency, throughput, MPI
communication time/fraction, RSS, phase measurements, and rank-load imbalance.
Worker-summed phase measurements must not be labeled elapsed phase wall time.
CPU execution has no accelerator kernel time; that metric is not applicable.

## Representative workload prepared locally; cluster storage blocked

`python/create_representative_benchmark_subset.py` slices existing prepared
train records; it does not rerun preprocessing or feature extraction. It
selects 10 valid benign windows spaced across the split and 10 valid DDoS
windows spaced among 30,000-50,000-flow windows, then copies complete records
and selects their rows from the preserved sequential reference.

| File | Bytes |
|---|---:|
| `train.flows.bin` | 18,840,752 |
| `train.windows.csv` | 4,677 |
| `train.features.csv` | 11,021 |
| `selection.json` | 4,229 |
| Updated `slurm/run_scaling.slurm` | 5,453 |
| **Selective transfer total** | **18,866,132** |

Validation passed: 20 unique complete windows, 392,515 exact source flows,
10 windows per label, a valid 41-column / 20-row sequential reference, and
byte-for-byte equality of every selected flow-record slice with the existing
prepared binary. The local selection manifest contains hashes and original
window identifiers. The workload is not on Rudra. The user authorized a
24 MiB bounded write verification and conditional five-file transfer; the
probe failed at fsync with `No space left on device`, its exact temporary file
was removed, and the latest `df -Pk` reports 1,024 KiB free. No representative
files were transferred. Obtain administrator-approved quota or restored
storage before retrying. The full 4.35 GB inputs remain prohibited from
transfer.

## Locally completed work (no restart)

- Full audit, preparation, sequential/OpenMP extraction, NetworkX checks,
  ML-ready CSV/Parquet variants, and existing handover are preserved.
- Local synthetic CLI correctness and real-data smoke tests passed for
  sequential/OpenMP.
- Anonymized real benign/DDoS weighted edge lists and PNG/PDF visualizations
  are in `results_full/graph_examples/train`; totals reconcile with existing
  validated feature rows.
- Existing `HPC_FINAL_HANDOVER.zip` has not been rebuilt or modified.

The matrix/approval state is recorded in
[`CLUSTER_BENCHMARK_PLAN.json`](CLUSTER_BENCHMARK_PLAN.json). Final handover
updates remain pending actual cluster results and QA.
