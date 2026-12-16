# PARAM Rudra Manual Cleanup & Cluster Execution Runbook

> **Safety Rule:** This document contains **manual commands only** for the user's existing authenticated PARAM Rudra SSH terminal (`amitkumar@paramrudra.cdacdelhi.in`, port `4422`). No automated SSH, credential handling, or remote deletion has been executed. Never delete `/home/amitkumar` wholesale or touch system/other-user files.

---

## 1. Current Verified Cluster Limits & Storage State

- **Login node:** `login02`
- **Account / QOS / Partition:** `cdacd` / `chuk_delhi` / `cpu` (and `gpu` for 1× NVIDIA A100 80 GB PCIe)
- **Resource limits:** `MaxTRESPerJob=cpu=10`, `gres/gpu=1`, maximum wall time `12:00:00`
- **Observed storage blocker:** Shared `/home` (`172.11.0.2:/home`, `25 TiB`) at `100%` capacity (`1–5 MiB` free); `/scratch` (`120 TiB` free) is `drwx--x--x root:root` (not user-writable).
- **Existing project directories under `/home/amitkumar`:**
  - `/home/amitkumar/hpc_cluster/data/representative_subset/` (~15 GiB: 9 legacy raw CIC CSVs)
  - `/home/amitkumar/hpc_cluster/current_30_feature_smoke/` (~724 KiB: current 30-feature smoke binaries, fixtures, logs `192905–192925`, parity JSONs)
  - `/home/amitkumar/hpc_cluster/results/`, `reports/`, `src/`, `scripts/`, `bin/` (legacy 19-column benchmarks & logs `191389–191674`)

---

## 2. Step 1 — Read-Only Inventory Commands (Run First)

Run these read-only commands in your authenticated Rudra session to inspect exact space, files, and permissions before deciding on any cleanup:

```bash
df -h /home/amitkumar /scratch
du -sh /home/amitkumar/* /home/amitkumar/hpc_cluster/* 2>/dev/null
ls -lh /home/amitkumar/hpc_cluster/data/representative_subset/01-12 /home/amitkumar/hpc_cluster/data/representative_subset/03-11
find /home/amitkumar/hpc_cluster/current_30_feature_smoke -maxdepth 4 -type f -printf '%p\t%s\n' | sort
sacctmgr show qos chuk_delhi format=Name,MaxTRESPerJob,MaxWall -P
```

---

## 3. Step 2 — Mandatory Backup Manifest (Before Any Deletion)

Confirm local copies exist (verified locally at `D:\HPC`) or download any missing cluster logs/reports first:

| Remote Path | Contents | Backup Status / Destination |
|---|---|---|
| `/home/amitkumar/hpc_cluster/current_30_feature_smoke/results_cluster/` & `graph-scale-*.out/.err` | Smoke parity JSONs, metrics, SLURM logs (`192905–192925`) | **Already backed up locally** in `final_Project/HPC_MPI_OpenMP/results_cluster_smoke/` & `HPC_FINAL_HANDOVER_V2/03_HPC_BENCHMARKS/slurm_logs/` |
| `/home/amitkumar/hpc_cluster/results/` & `reports/` & `graph-*.out` | Historical Pipeline A GPU/MPI/OpenMP logs (`191389–191674`) | Verify local copy in `D:\HPC\hpc_cluster\` before touching; **keep preserved** |
| `/home/amitkumar/hpc_cluster/src/`, `scripts/`, `tests/` | Legacy C++/CUDA/SLURM sources | Present locally in `D:\HPC\hpc_cluster\` |
| `/home/amitkumar/hpc_cluster/data/representative_subset/01-12/*.csv` (`8.8G`) | 5 raw CIC CSVs (`DrDoS_DNS`, `DrDoS_MSSQL`, `DrDoS_NetBIOS`, `DrDoS_SNMP`, `DrDoS_UDP`) | Exact raw CSVs exist locally in `D:\HPC\01-12\` & `D:\HPC\CSV-01-12.zip` |
| `/home/amitkumar/hpc_cluster/data/representative_subset/03-11/*.csv` (`5.8G`) | 4 raw CIC CSVs (`MSSQL`, `Portmap`, `Syn`, `UDP`) | Exact raw CSVs exist locally in `D:\HPC\03-11\` & `D:\HPC\CSV-03-11.zip` |

---

## 4. Step 3 — Itemized Manual Cleanup Plan (Explicit User Approval Required)

**Do NOT run deletion commands without explicit approval.** Only project-owned raw CSVs already backed up locally are candidates if you wish to reclaim ~14.6 GiB inside `/home/amitkumar/hpc_cluster`:

1. **Preserve (NEVER delete):**
   - `/home/amitkumar/hpc_cluster/current_30_feature_smoke/` (724 KiB)
   - `/home/amitkumar/hpc_cluster/results/`, `reports/`, `src/`, `scripts/`, `graph-*.out` (~8 MB)
2. **Cleanup candidates (only after verifying backup & user approval):**
   - `/home/amitkumar/hpc_cluster/data/representative_subset/01-12/*.csv` (~8.8 GiB)
   - `/home/amitkumar/hpc_cluster/data/representative_subset/03-11/*.csv` (~5.8 GiB)

Example manual commands **only after explicit user sign-off**:
```bash
# Inspect exact files first:
ls -lh /home/amitkumar/hpc_cluster/data/representative_subset/01-12/*.csv /home/amitkumar/hpc_cluster/data/representative_subset/03-11/*.csv
# Only if explicitly approved:
# rm -v /home/amitkumar/hpc_cluster/data/representative_subset/01-12/*.csv
# rm -v /home/amitkumar/hpc_cluster/data/representative_subset/03-11/*.csv
# df -h /home/amitkumar
```
*Alternative (zero deletion):* Request C-DAC cluster administrator to provision `/scratch/amitkumar` (or `/scratch/cdacd/amitkumar`) with >= 20 GiB writable project space.

---

## 5. Step 4 — Remaining Manual Cluster Execution Commands (Once Storage >= 15 GiB Exists)

### 5.1 Build Pipeline B C++ Binaries
```bash
cd /home/amitkumar/hpc_cluster/final_Project/HPC_MPI_OpenMP  # or target project dir
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
bash scripts/compile_cluster.sh
```

### 5.2 Validate SLURM Scripts via `--test-only` Before Submission
```bash
sbatch --test-only slurm/run_openmp_scaling.slurm
sbatch --test-only slurm/run_mpi.slurm
sbatch --test-only slurm/run_hybrid.slurm
sbatch --test-only slurm/run_cpu_ml.slurm
sbatch --test-only slurm/run_gpu_mlp.slurm
```

### 5.3 Submit Authorized Benchmark Jobs (Compute Nodes Only)
```bash
sbatch slurm/run_openmp_scaling.slurm
sbatch slurm/run_mpi.slurm
sbatch slurm/run_hybrid.slurm
sbatch slurm/run_cpu_ml.slurm
sbatch slurm/run_gpu_mlp.slurm
```

### 5.4 Check Job Accounting & Parity
```bash
squeue -u amitkumar
sacct -j <JOB_ID> --format=JobID,JobName,AllocCPUS,NNodes,NodeList,Elapsed,State,ExitCode,MaxRSS -P
python3 python/compare_feature_outputs.py --expected <seq_ref.csv> --actual <parallel_out.csv>
```
