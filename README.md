# Scalable Hybrid MPI-OpenMP-GPU Framework for Graph-Based DDoS Detection

This repository implements the project described in `PROJECT_SYNOPSIS_DDOS_FINAL (1).docx`: graph-based DDoS detection on CIC-DDoS2019 using 5-second traffic windows, flow/graph traffic fingerprints, ML baselines, and HPC implementations (sequential/OpenMP/MPI/hybrid/GPU prototype).

## Project summary
- **Problem:** flow-only DDoS detection misses host-communication structure; large PCAP/flow corpora are expensive to process sequentially.
- **Approach:** build directed weighted IP communication graphs per fixed time window (`source_ip -> destination_ip`, weights from packets/bytes/flows), extract graph + flow features, train/evaluate binary classifiers (Benign vs DDoS).
- **Primary dataset:** CIC-DDoS2019 (`01-12` training capture, `03-11` cross-capture test; separate-day evaluation).
- **Optional external validation:** CSE-CIC-IDS2018 / NF-CICIDS2018-v3 subset (see `final_Project/` handover artifacts).
- **HPC modes:** sequential CPU, OpenMP, MPI, MPI+OpenMP hybrid, CUDA/GPU prototype (cluster scripts/results).

## Repository layout
- `build_graph_windows.py` — stream raw CIC-DDoS2019 CSVs into 5-second graph-window features (SQLite aggregation).
- `evaluate_models.py` — 2-way cross-capture evaluation (Logistic Regression, Random Forest, MLP).
- `evaluate_ablation.py` — flow-only / graph-only / combined feature ablation.
- `tune_thresholds.py`, `threshold_stability.py` — threshold tuning and chronological stability checks.
- `benchmark_graph_openmp.cpp` — local C++/OpenMP benchmark.
- `hpc_cluster/` — cluster-ready MPI/hybrid/GPU C++/CUDA sources, SLURM scripts, validation tests, reports.
- `final_Project/HPC_MPI_OpenMP/` — final MPI/OpenMP pipeline (C++ processor + Python prep/validation/handover scripts + SLURM/scaling scripts).
- `final_Project/HPC_FINAL_HANDOVER_V2/` — compact handover package (docs, graph statistics/samples, benchmark plots/log summaries; large feature CSV/parquet excluded from git).
- `derived/` — tracked summary outputs (graph windows + key metrics/benchmark summaries).
- Docs: `PROJECT_SYNOPSIS_DDOS_FINAL (1).docx`, `DDoS_Project_Dataset_Description_Simple (1).docx`, presentation PPTX.

## Data (not tracked)
Raw/large data is intentionally ignored (`01-12/`, `03-11/`, zips, tarballs, prepared bins, large parquet/csv handover data, venv/build outputs).
Place CIC-DDoS2019 CSVs under:
```text
01-12/*.csv
03-11/*.csv
```

## Python setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Reproduce graph windows + ML evaluation
```powershell
$run = "derived\run_$(Get-Date -Format yyyyMMdd_HHmmss)"
python build_graph_windows.py --input . --output "$run\graph_windows.csv"
python evaluate_models.py --input "$run\graph_windows.csv" --results "$run\cross_capture_results.csv" --predictions "$run\cross_capture_predictions.csv"
python evaluate_ablation.py --input "$run\graph_windows.csv" --results "$run\ablation_results.csv" --predictions "$run\ablation_predictions.csv"
python tune_thresholds.py --input "$run\graph_windows.csv" --results "$run\threshold_results.csv" --predictions "$run\threshold_predictions.csv"
python threshold_stability.py --input "$run\graph_windows.csv" --results "$run\threshold_stability_results.csv" --summary "$run\threshold_stability_summary.csv" --predictions "$run\threshold_stability_predictions.csv"
```

## HPC / final pipeline
```powershell
# local C++/OpenMP benchmark
g++ -O3 -std=c++17 -fopenmp benchmark_graph_openmp.cpp -o benchmark_graph_openmp.exe

# final MPI/OpenMP project (local smoke/scaling scripts)
pwsh final_Project/HPC_MPI_OpenMP/scripts/build_local.ps1
pwsh final_Project/HPC_MPI_OpenMP/scripts/test_local.ps1
pwsh final_Project/HPC_MPI_OpenMP/scripts/run_local_scaling.ps1
```
Cluster runs use `hpc_cluster/scripts/*.slurm` and `final_Project/HPC_MPI_OpenMP/slurm/*.slurm`.

## Current tracked snapshot
- `derived/graph_windows.csv`: 10,355 windows (`01-12` 5,482; `03-11` 4,873), 19 columns.
- Cross-capture baselines: `derived/cross_capture_results.csv` (RF strongest F1/acc on 03-11->01-12; MLP highest AUC).
- Local/OpenMP and PARAM representative-subset benchmark summaries are tracked under `derived/` and `hpc_cluster/reports/`.
- Metrics are research/offline comparisons on prepared datasets; not production IDS claims.
