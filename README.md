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

## Usage
```powershell
python build_graph_windows.py --input . --output derived/graph_windows.csv
python evaluate_models.py --input derived/graph_windows.csv --results derived/cross_capture_results.csv --predictions derived/cross_capture_predictions.csv
python evaluate_ablation.py --input derived/graph_windows.csv
python tune_thresholds.py --input derived/graph_windows.csv
python threshold_stability.py --input derived/graph_windows.csv
```

## Current snapshot (derived)
- `graph_windows.csv`: 10,355 windows (`01-12` 5,482, `03-11` 4,873).
- Cross-capture baselines: `cross_capture_results.csv`.
- HPC/OpenMP benchmark summary: `hpc_benchmark_summary.csv` / `hpc_thread_scaling.csv`.
