# Build and Execution Instructions (`04_SOURCE_CODE`)

## 1. Local Windows Build (MSYS2 / MinGW g++ with OpenMP)

Requirements:
- `g++` supporting C++17 and `-fopenmp` (tested with MinGW/MSYS2 `g++`)
- Windows `psapi` library (`-lpsapi`) for `GetProcessMemoryInfo` Peak RSS reporting
- Python 3.10+ with packages from `requirements.txt` (`numpy`, `pyarrow`, `networkx`, `matplotlib`)

Build and run unit + synthetic smoke tests:
```powershell
.\scripts\build_local.ps1
.\scripts\test_local.ps1
```

Manual compile command:
```powershell
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -fopenmp src/graph_features.cpp src/graph_processor.cpp -lpsapi -o build/graph_processor.exe
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic -fopenmp src/graph_features.cpp tests/test_graph_features.cpp -lpsapi -o build/test_graph_features.exe
```

## 2. PARAM Rudra Cluster Build (GCC 12.3 + Open MPI 4.1.5)

Requirements on cluster:
- `module load compiler/gcc/12.3 compiler/openmpi/4.1.5`
- Slurm with PMIx v4 (`srun --mpi=pmix_v4`)
- Python 3.6.8+ (standard-library-only `create_mpi_smoke_fixture.py` and `compare_feature_outputs.py` are verified compatible with Python 3.6.8)

Compile on cluster (`scripts/compile_cluster.sh`):
```bash
module load compiler/gcc/12.3 compiler/openmpi/4.1.5
bash scripts/compile_cluster.sh
```
This builds:
- `bin/graph_processor` (`g++ -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp`)
- `bin/graph_processor_mpi` (`mpicxx -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp -DHPC_USE_MPI`)

## 3. CLI Usage (`graph_processor` / `graph_processor_mpi`)

```text
graph_processor --mode sequential|openmp|mpi|hybrid \
  --input <split>.flows.bin \
  --manifest <split>.windows.csv \
  --output <output>.features.csv \
  [--threads N] [--schedule static|dynamic|guided] [--schedule-chunk K] \
  [--benchmark <metrics>.csv] [--edge-export-dir <dir>]
```

Notes:
- `--mode sequential` and `--mode mpi` force `--threads 1`.
- `--mode openmp` uses `--threads N` within 1 process.
- `--mode hybrid` requires `HPC_USE_MPI` and uses `MPI_THREAD_FUNNELED` with `--threads N` OpenMP threads per MPI rank.
- Do not run computational workloads on cluster login nodes; submit via `sbatch slurm/run_scaling.slurm` (validating with `sbatch --test-only` first).
