# CIC-DDoS2019 Graph-Window DDoS Detection

Builds 5-second graph-summary windows from CIC-DDoS2019 flow CSVs and evaluates cross-capture (day-to-day) baselines.

## Contents
- `build_graph_windows.py` — stream CSVs -> 5s graph/window features (SQLite aggregation).
- `evaluate_models.py` — 2-way cross-capture eval (Logistic Regression, Random Forest, MLP).
- `evaluate_ablation.py` — flow-only / graph-only / combined feature ablation.
- `tune_thresholds.py` — threshold tuning experiments.
- `threshold_stability.py` — threshold stability across folds.
- `benchmark_graph_openmp.cpp` — C++/OpenMP graph-window benchmark (sequential vs OpenMP).
- `hpc_cluster/` — cluster/HPC packaging (MPI/hybrid/GPU sources, SLURM scripts, verification, reports).
- `derived/` — tracked summary outputs (windows + key metrics/benchmarks); large prediction/intermediate CSVs ignored.
- Docs: project synopsis/description (`.docx`).

## Data (not tracked)
Extract CIC-DDoS2019 CSVs under `01-12/` and `03-11/` (raw CSVs/zips/archives ignored).

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Reproducible workflow

The scripts refuse to overwrite existing outputs. From PowerShell, create a
fresh output directory and pass explicit paths through each stage:

```powershell
$run = "derived\run_$(Get-Date -Format yyyyMMdd_HHmmss)"
if (Test-Path $run) { throw "Choose a new output directory: $run" }

python build_graph_windows.py --input . --output "$run\graph_windows.csv"
python evaluate_models.py `
  --input "$run\graph_windows.csv" `
  --results "$run\cross_capture_results.csv" `
  --predictions "$run\cross_capture_predictions.csv"
python evaluate_ablation.py `
  --input "$run\graph_windows.csv" `
  --results "$run\ablation_results.csv" `
  --predictions "$run\ablation_predictions.csv"
python tune_thresholds.py `
  --input "$run\graph_windows.csv" `
  --results "$run\threshold_results.csv" `
  --predictions "$run\threshold_predictions.csv"
python threshold_stability.py `
  --input "$run\graph_windows.csv" `
  --results "$run\threshold_stability_results.csv" `
  --summary "$run\threshold_stability_summary.csv" `
  --predictions "$run\threshold_stability_predictions.csv"
```

For a small reference-backed smoke test, create a fixture and validate a
separate build:

```powershell
$smoke = "$run\cluster-smoke"
python hpc_cluster\tests\prepare_smoke_fixture.py `
  --input-root . --output-root $smoke `
  --reference-builder .\build_graph_windows.py
python build_graph_windows.py --input $smoke --output "$run\smoke-output.csv" --chunk-size 997
python hpc_cluster\src\graph_reference_validation.py `
  --reference "$smoke\reference_graph_windows.csv" `
  --candidate "$run\smoke-output.csv"
```

Run the HPC reference-validator unit tests from the HPC project directory:

```powershell
Push-Location hpc_cluster
python -m unittest discover -s tests -t . -p "test_*.py" -v
Pop-Location
```

## Method

`build_graph_windows.py` creates capture-scoped, five-second windows. A window
is labelled DDoS if any flow label is not `BENIGN`; the output has 19 columns
(three identifiers/target columns and 16 graph/traffic features). The
classifier evaluates both capture-day holdout directions with logistic
regression, random forest, and MLP. Flow-volume and graph-only ablations are
reported separately. Threshold tuning uses a chronological validation tail
from the training capture; threshold-stability results use expanding
chronological folds. Threshold tuning can reduce held-out balanced accuracy;
compare tuned metrics with the fixed-0.5 baseline in the result files. These
saved metrics are research comparisons, not evidence of production detection
performance.

## Current snapshot (derived)
- `graph_windows.csv`: 10,355 windows (`01-12` 5,482, `03-11` 4,873).
- The full local build processed all 18 CIC-DDoS2019 CSVs (70,427,637 flows).
  It reproduced `derived\graph_windows.csv` byte-for-byte and passed the
  10,355-window, 19-column validator. This validates local feature generation,
  not full-scale cluster performance.
- Cross-capture baselines: `cross_capture_results.csv`.
- HPC/OpenMP benchmark summary: `hpc_benchmark_summary.csv` / `hpc_thread_scaling.csv`.
- PARAM Rudra representative-subset benchmarks (36,062,303 flows; 9 of 18 CSV files):
  sequential 32.6080 s / 1.10593M flows/s;
  OpenMP-8 19.8902 s / 1.81307M flows/s;
  MPI-8 7.72618 s / 4.66755M flows/s;
  Hybrid 4x2 10.6384 s / 3.38982M flows/s;
  A100 GPU 30.2806 s / 1.19094M flows/s (isolated repeat jobs 191670, 191672–191674).
- Observed isolated-repeat end-to-end speedups vs sequential on this subset:
  OpenMP 1.639x, MPI 4.220x, Hybrid 3.065x, and GPU 1.077x. The GPU took
  30.281 s versus 32.608 s sequentially. One serial repeat only; these are
  indicative and not statistically robust.
- MPI, Hybrid, OpenMP, and GPU outputs each matched the sequential output across
  5,530 windows and 19 columns with maximum absolute float error 0.
- The full 18-file, 70,427,637-flow input was not staged on PARAM: home
  filesystem space/inodes were exhausted and `/scratch/amitkumar` is not
  writable. Cluster timings remain representative-subset results.

See [HPC cluster documentation](hpc_cluster/README_CLUSTER.md) for the MPI,
hybrid, CUDA, cluster validation, and storage status.
