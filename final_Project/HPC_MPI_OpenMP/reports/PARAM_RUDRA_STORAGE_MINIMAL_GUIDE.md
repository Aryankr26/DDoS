# PARAM Rudra Storage-Minimal HPC Execution Guide

**Target System:** PARAM Rudra, C-DAC Delhi (`paramrudra.cdacdelhi.in`, port `4422`, user `amitkumar`)  
**Scheduler Constraints:** `--account=cdacd`, `--qos=chuk_delhi`, `--partition=cpu`, max `10` CPUs/job, max `12h` walltime  
**Pipeline Version:** Pipeline B (`HPCFLOW1` v1 binary, 32-byte header + 48-byte `FlowRecord`, 41 output columns / 30 ML predictors)

> **CRITICAL SAFETY RULE:** Execute every cluster command manually in your authenticated SSH/Windows terminal. Never run remote deletion commands until the 9-file SHA-256 check outputs `: OK` on all 9 files.

---

## 1. Local vs. Remote SHA-256 Verification (Read-Only)

All 9 CSV files in `D:\HPC\DDoS Dataset` (`15,533,594,390` bytes / `14.47 GiB`) were SHA-256 hashed locally (`reports/local_representative_csv_hashes.json`). Run this read-only check on PARAM Rudra to confirm exact byte parity with `/home/amitkumar/hpc_cluster/data/representative_subset`:

```bash
cd /home/amitkumar/hpc_cluster
cat << 'EOF' | sha256sum -c -
eee1a2cf10be29129f00930e250236c237b97d2941e8cea766006db82047df83  data/representative_subset/01-12/DrDoS_DNS.csv
534ebd8bb98a571b6e0a65a65091cb22b09156fa4db82e5752a92df02ea5402b  data/representative_subset/01-12/DrDoS_MSSQL.csv
b0dbf6d712a021380cade45f753531a5860d0bfd4d338b4013ea5566d968329e  data/representative_subset/01-12/DrDoS_NetBIOS.csv
a74a411a37fbb1a4d4acd20bb8a7e93714992e34d9fb08b3b2c5e1795c867eb7  data/representative_subset/01-12/DrDoS_SNMP.csv
85c54bf54f987586e1d8da14b76d1167baa4636755cae24e648067e5242d679a  data/representative_subset/01-12/DrDoS_UDP.csv
d13cf30eb987f7e916c54643f2e03dd4c31fc4b2051be175d5ee83d392d8f88  data/representative_subset/03-11/MSSQL.csv
d0148da21f3c645b32b21b59386721eddd497a16e3de4e2950391e575fca2e28  data/representative_subset/03-11/Portmap.csv
603648e7c56e9232b6d647470dc01b6451502c594a4ebf235b45103edb5e545a  data/representative_subset/03-11/Syn.csv
27e262e851f12a5fc29cd433fec53a63e9e8fc3cfdc1a1d78f77995bd175a59b  data/representative_subset/03-11/UDP.csv
EOF

df -h /home /home/amitkumar
du -sh /home/amitkumar/hpc_cluster/*
```

---

## 2. Safe Project-Scoped Cleanup (ONLY After 9/9 `: OK` Match)

As recorded in `reports/remote_cleanup_manifest.csv`:
- **Preserve permanently:** `current_30_feature_smoke/`, `results/`, `reports/`, `src/`, `scripts/`, `tests/`, `bin/`, `sys_inc/`, `graph-*.out`, `hpc-gpu-probe-*.out`.
- **Eligible for cleanup ONLY after all 9 hashes print `: OK`:** the 9 raw CSV copies under `/home/amitkumar/hpc_cluster/data/representative_subset/{01-12,03-11}/*.csv` (reclaims **14.47 GiB**; exact copies exist on Windows at `D:\HPC\DDoS Dataset`).

Once you verify `9/9 OK` and wish to reclaim those `14.47 GiB`:

```bash
rm -v /home/amitkumar/hpc_cluster/data/representative_subset/01-12/DrDoS_DNS.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/01-12/DrDoS_MSSQL.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/01-12/DrDoS_NetBIOS.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/01-12/DrDoS_SNMP.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/01-12/DrDoS_UDP.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/03-11/MSSQL.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/03-11/Portmap.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/03-11/Syn.csv \
      /home/amitkumar/hpc_cluster/data/representative_subset/03-11/UDP.csv
rmdir --ignore-fail-on-non-empty /home/amitkumar/hpc_cluster/data/representative_subset/01-12 \
      /home/amitkumar/hpc_cluster/data/representative_subset/03-11 \
      /home/amitkumar/hpc_cluster/data/representative_subset 2>/dev/null || true
df -h /home /home/amitkumar
```

> Note: Even BEFORE cleanup, if `/home` has ~3.8 GB free, the compressed staged transfer bundle is only **34.05 MiB** (`483.27 MiB` extracted, peak ~`517 MiB`). Cleaning the verified duplicate CSVs first avoids straining shared `/home`.

---

## 3. Staged Canonical Workloads & Storage Budget

Generated directly from `D:\HPC\DDoS_project_outputs\processed_full` via `python/prepare_tiered_benchmarks.py` with zero intermediate CSV copies (`48`-byte `FlowRecord` + `32`-byte `HPCFLOW1` header):

| Artifact | Scope | Windows | Eligible Flows | Bytes | SHA-256 |
|---|---|---:|---:|---:|---|
| `rep_500k.flows.bin` | Tier 1 Representative (40 benign + 16 DDoS) | 56 | 500,911 | 24,043,760 | `c6198b97f5db14e9b2a20eb4651bd53f4ce68744b58d566dbf67686784455a31` |
| `strong_10m.flows.bin` | Tier 2 Strong Scaling (896 benign + 409 DDoS) | 1,305 | 10,003,107 | 480,149,168 | `ff56a7ceadb912452d031ef694faec5327cc9dad205814d6a2cf571260071221` |
| `weak_p1.windows.csv` | Weak P=1 (reuses `strong_10m.flows.bin`) | 398 | 1,023,558 | 252,231 | `50645c905ec4ef74318122c7c9ffc7a5c30ec7d415de366049246ad05e011e81` |
| `weak_p2.windows.csv` | Weak P=2 (reuses `strong_10m.flows.bin`) | 471 | 2,022,704 | 252,231 | `746253cb04d77f0c90be8cf9dc0f71ab4904d854bf43748d2f4654bbb10c4aa3` |
| `weak_p4.windows.csv` | Weak P=4 (reuses `strong_10m.flows.bin`) | 559 | 4,027,572 | 252,231 | `dd9dc587a62b51b93f874db6c2cca6f8ea53180290a0a0b30ff583f94e91c835` |
| `weak_p6.windows.csv` | Weak P=6 (reuses `strong_10m.flows.bin`) | 772 | 6,007,367 | 252,231 | `80ccbb49fda99bc27b31951d3dcbc9f46e19a86aa48b8be71e5eed66c221edd5` |
| `weak_p8.windows.csv` | Weak P=8 (reuses `strong_10m.flows.bin`) | 811 | 8,075,045 | 252,231 | `249bb82ebb44ffc9b7e7cb5cad01b4584ce7d4d6fc88ff909010ae7cf65a59f1` |
| `weak_p10.windows.csv` | Weak P=10 (reuses `strong_10m.flows.bin`) | 1,305 | 10,003,107 | 252,231 | `66a67159b7e6b7efdd65bcf4eb20982d3477c126a01f33744019210f1fc13d81` |

- **Compressed transfer bundle:** `D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_staged_bundle.tar.gz`
  - Size: **35,708,651 bytes (34.05 MiB)** (`483.27 MiB` uncompressed payload)
  - SHA-256: `85bd2e913033164e3dfa8a2b7877f023dcb388b6906b42f62e09c8a72e581968`

---

## 4. Manual Transfer, Extraction & Checksum Verification

Run from Windows PowerShell to transfer only the `34.05 MiB` compressed archive to a clean isolated subdirectory `/home/amitkumar/hpc_cluster/pipeline_b_staged`:

```powershell
scp -P 4422 D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_staged_bundle.tar.gz amitkumar@paramrudra.cdacdelhi.in:/home/amitkumar/hpc_cluster/
```

Then in your PARAM Rudra SSH terminal:

```bash
mkdir -p /home/amitkumar/hpc_cluster/pipeline_b_staged
cd /home/amitkumar/hpc_cluster/pipeline_b_staged
sha256sum ../param_rudra_staged_bundle.tar.gz
# Expect: 85bd2e913033164e3dfa8a2b7877f023dcb388b6906b42f62e09c8a72e581968

tar -xzf ../param_rudra_staged_bundle.tar.gz
rm -f ../param_rudra_staged_bundle.tar.gz
# Normalize optional Windows CRLF line endings in memory without altering staged_checksums.sha256:
(set -o pipefail; cd cluster_stage_minimal && sed 's/\r$//' staged_checksums.sha256 | sha256sum -c -)
```

---

## 5. Build Current C++17 Binaries & Run Unit Check on Compute/Interactive Allocation

> Do **NOT** execute computational workloads on the login node; use `compile_cluster.sh` and SLURM jobs cleanly. If building is permitted only on compute nodes or interactively:

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
bash scripts/compile_cluster.sh

# Optional quick compile + run of unit tests inside a 1-CPU interactive srun (or verify binary exists):
srun --account=cdacd --qos=chuk_delhi --partition=cpu --nodes=1 --ntasks=1 --cpus-per-task=1 --time=00:05:00 bash -c '
  module load compiler/gcc/12.3
  g++ -O2 -std=c++17 -Wall -Wextra -Wpedantic src/graph_features.cpp tests/test_graph_features.cpp -o /tmp/test_gf_$$
  /tmp/test_gf_$$ && rm -f /tmp/test_gf_$$
'
```

---

## 6. `sbatch --test-only` Dry Runs & Staged SLURM Benchmark Matrix

All jobs below stay strictly within `<= 10` CPUs on `--account=cdacd --qos=chuk_delhi --partition=cpu`, run `REPETITIONS=3`, automatically validate output parity (`<= 1e-12`) against `cluster_stage_minimal/*.reference.features.csv`, and prune redundant `.features.csv` after parity verification (`KEEP_OUTPUTS=0`) so output disk usage stays under **5 MiB**.

### Step 6A: Dry-run validation (`sbatch --test-only`)

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged

# Strong scaling dry-run checks (strong_10m):
sbatch --test-only --ntasks=1 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=sequential,CORE_COUNT=1 slurm/run_staged_benchmark.slurm
sbatch --test-only --ntasks=1 --cpus-per-task=8 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=openmp,CORE_COUNT=8 slurm/run_staged_benchmark.slurm
sbatch --test-only --ntasks=8 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=mpi,CORE_COUNT=8 slurm/run_staged_benchmark.slurm
sbatch --test-only --ntasks=2 --cpus-per-task=4 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=8 slurm/run_staged_benchmark.slurm
sbatch --test-only --ntasks=4 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=8 slurm/run_staged_benchmark.slurm
```

### Step 6B: Submit Tier 1 Validation (`rep_500k` — fast cross-mode sanity & parity)

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged
sbatch --ntasks=1 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=rep_500k,BENCH_MODE=sequential,CORE_COUNT=1,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=1 --cpus-per-task=4 --export=ALL,WORKLOAD_TIER=rep_500k,BENCH_MODE=openmp,CORE_COUNT=4,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=4 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=rep_500k,BENCH_MODE=mpi,CORE_COUNT=4,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=2 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=rep_500k,BENCH_MODE=hybrid,CORE_COUNT=4,REPETITIONS=3 slurm/run_staged_benchmark.slurm
```

### Step 6C: Submit Tier 2 Strong Scaling Matrix (`strong_10m`, 10,003,107 flows, `<= 10` CPUs)

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged

# 1. Sequential baseline (1x1)
sbatch --ntasks=1 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=sequential,CORE_COUNT=1,REPETITIONS=3 slurm/run_staged_benchmark.slurm

# 2. OpenMP strong scaling (1x2, 1x4, 1x6, 1x8, 1x10)
for t in 2 4 6 8 10; do
  sbatch --ntasks=1 --cpus-per-task=$t --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=openmp,CORE_COUNT=$t,REPETITIONS=3 slurm/run_staged_benchmark.slurm
done

# 3. Pure MPI single-node strong scaling (2x1, 4x1, 8x1, 10x1)
for r in 2 4 8 10; do
  sbatch --ntasks=$r --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=mpi,CORE_COUNT=$r,REPETITIONS=3 slurm/run_staged_benchmark.slurm
done

# 4. Hybrid MPI+OpenMP strong scaling (2x2=4, 2x4=8, 4x2=8, 2x5=10)
sbatch --ntasks=2 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=4,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=2 --cpus-per-task=4 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=4 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=2 --cpus-per-task=5 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=10,REPETITIONS=3 slurm/run_staged_benchmark.slurm

# 5. Optional 2-node distributed MPI / Hybrid test within 10-CPU limit (8 CPUs across 2 nodes):
sbatch --nodes=2 --ntasks=8 --ntasks-per-node=4 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=mpi,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --nodes=2 --ntasks=2 --ntasks-per-node=1 --cpus-per-task=4 --export=ALL,WORKLOAD_TIER=strong_10m,BENCH_MODE=hybrid,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
```

### Step 6D: Submit Weak Scaling Matrix (`weak_p1..weak_p10`, ~1.0M flows/CPU)

Reuses the exact same `strong_10m.flows.bin` file (`0` extra disk bytes):

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged

# OpenMP weak scaling (P=1,2,4,6,8,10):
sbatch --ntasks=1 --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=weak_p1,BENCH_MODE=sequential,CORE_COUNT=1,REPETITIONS=3 slurm/run_staged_benchmark.slurm
for p in 2 4 6 8 10; do
  sbatch --ntasks=1 --cpus-per-task=$p --export=ALL,WORKLOAD_TIER=weak_p${p},BENCH_MODE=openmp,CORE_COUNT=$p,REPETITIONS=3 slurm/run_staged_benchmark.slurm
done

# Pure MPI weak scaling (P=2,4,8,10):
for p in 2 4 8 10; do
  sbatch --ntasks=$p --cpus-per-task=1 --export=ALL,WORKLOAD_TIER=weak_p${p},BENCH_MODE=mpi,CORE_COUNT=$p,REPETITIONS=3 slurm/run_staged_benchmark.slurm
done

# Hybrid weak scaling (2x2=P4, 2x4=P8, 4x2=P8, 2x5=P10):
sbatch --ntasks=2 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=weak_p4,BENCH_MODE=hybrid,CORE_COUNT=4,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=2 --cpus-per-task=4 --export=ALL,WORKLOAD_TIER=weak_p8,BENCH_MODE=hybrid,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=4 --cpus-per-task=2 --export=ALL,WORKLOAD_TIER=weak_p8,BENCH_MODE=hybrid,CORE_COUNT=8,REPETITIONS=3 slurm/run_staged_benchmark.slurm
sbatch --ntasks=2 --cpus-per-task=5 --export=ALL,WORKLOAD_TIER=weak_p10,BENCH_MODE=hybrid,CORE_COUNT=10,REPETITIONS=3 slurm/run_staged_benchmark.slurm
```

---

## 7. Monitor Completion & Retrieve Results to Windows

Once `squeue -u amitkumar` shows all jobs completed, record Slurm accounting and copy back the compact metrics/parity logs (~1–3 MiB):

```bash
cd /home/amitkumar/hpc_cluster/pipeline_b_staged
sacct -u amitkumar -S today --format=JobID,JobName%16,Partition,AllocCPUS,NNodes,Elapsed,MaxRSS,State,ExitCode > results_cluster_staged/sacct_summary.txt
tar -czf results_cluster_staged.tar.gz results_cluster_staged graph-staged-*.out graph-staged-*.err
```

Copy `results_cluster_staged.tar.gz` back to Windows:

```powershell
scp -P 4422 amitkumar@paramrudra.cdacdelhi.in:/home/amitkumar/hpc_cluster/cluster_stage_minimal/results_cluster_staged.tar.gz D:\HPC\final_Project\HPC_MPI_OpenMP\reports\
```

Then extract under Windows and generate final CSVs, Markdown report, and PNG/PDF plots:

```powershell
tar -xzf D:\HPC\final_Project\HPC_MPI_OpenMP\reports\results_cluster_staged.tar.gz -C D:\HPC\final_Project\HPC_MPI_OpenMP
python D:\HPC\final_Project\HPC_MPI_OpenMP\python\analyze_staged_cluster_results.py --results-dir D:\HPC\final_Project\HPC_MPI_OpenMP\results_cluster_staged --stage-dir D:\HPC\final_Project\HPC_MPI_OpenMP\cluster_stage_minimal --out-dir D:\HPC\final_Project\HPC_MPI_OpenMP\reports\cluster_analysis
```

---

## 8. Automated Benchmark Controller & CRLF Checksum Patch

If your staged datasets and binaries are already unpacked in `/home/amitkumar/hpc_cluster/cluster_stage_minimal`:

- **Lightweight patch bundle** (contains ONLY `scripts/run_cluster_benchmarks.sh` and this updated runbook, fixing CRLF line endings in `staged_checksums.sha256` via in-memory `sed 's/\r$//' staged_checksums.sha256 | sha256sum -c -` under `set -o pipefail` with all 12 checks mandatory):
  `D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_controller_patch.tar.gz`
- **Full controller + SLURM + analyzer bundle** (`scripts/`, `slurm/`, `python/`):
  `D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_controller_bundle.tar.gz`

Transfer the lightweight patch from Windows PowerShell:

```powershell
scp -P 4422 D:\HPC\final_Project\HPC_MPI_OpenMP\param_rudra_controller_patch.tar.gz amitkumar@paramrudra.cdacdelhi.in:/home/amitkumar/hpc_cluster/cluster_stage_minimal/
```

On PARAM Rudra (`login02`), unpack the patch (keeping any `.bak` intact), verify LF + CRLF checksum checking directly, run dry-runs (`--dry-run-only`), and execute the resumable controller:

```bash
cd /home/amitkumar/hpc_cluster/cluster_stage_minimal
tar -xzf param_rudra_controller_patch.tar.gz
rm -f param_rudra_controller_patch.tar.gz

# Optional direct checksum sanity check (does not touch staged_checksums.sha256):
bash scripts/run_cluster_benchmarks.sh --verify-checksums-dir "$PWD/cluster_stage_minimal"

# Step A: Preflight validation + 194062 diagnosis + sbatch --test-only (NO real jobs submitted)
bash scripts/run_cluster_benchmarks.sh --dry-run-only

# Step B: Review results_cluster_staged/diagnosis_194062.txt, then execute all pending benchmarks sequentially:
# (Automatically skips completed 3/3-PASS jobs such as 194041..194061 and resumes cleanly on interruption)
bash scripts/run_cluster_benchmarks.sh

# Optional: also test optional 2-node 8-CPU MPI & Hybrid configs if scheduler policy accepts --test-only:
# bash scripts/run_cluster_benchmarks.sh --include-multinode --suite strong_10m

# Step C: Package returned evidence (< 3 MiB) after controller completes
tar -czf results_cluster_staged.tar.gz results_cluster_staged graph-staged-*.out graph-staged-*.err
```
