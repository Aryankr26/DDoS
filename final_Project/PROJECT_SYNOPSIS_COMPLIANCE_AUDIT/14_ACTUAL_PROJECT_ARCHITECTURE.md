# 14 — Actual Project Architecture

**Purpose:** Describe the project **as built**, not as specified. Two independent pipelines coexist; this document draws them separately and states what flows between them.

---

## 1. Pipeline topology

```mermaid
graph TB
    subgraph SRC["Raw Data (untracked, local only)"]
        A1["01-12/*.csv<br/>11 files<br/>50.06M flows"]
        A2["03-11/*.csv<br/>7 files<br/>19.88M flows"]
        A3["NF-CICIDS2018-v3<br/>20.12M flows"]
    end

    subgraph NB["Windowing Notebook"]
        B1["DDoS_Detection_Windows_Generation.ipynb<br/>WINDOW_SEC=5<br/>MIN_FLOWS=10<br/>ATTACK_RATIO_THR=0.5<br/>MAX_OTHER_RATIO=0.05"]
        B2["processed_full/*.parquet<br/>DELETED"]
    end

    subgraph PREP["Input Preparation"]
        C1["prepare_inputs.py<br/>HPCFLOW1 v1<br/>32B header + 48B record"]
        C2["*.flows.bin + *.windows.csv<br/>4,292,717,136 B<br/>DELETED from disk"]
    end

    subgraph CPP["C++ HPC Engine (current pipeline)"]
        D1["graph_processor.cpp<br/>CLI + 4 modes"]
        D2["sequential"]
        D3["openmp<br/>#pragma omp parallel"]
        D4["mpi<br/>LPT by flow_count"]
        D5["hybrid<br/>MPI + OpenMP"]
        D6["graph_features.cpp<br/>Welford + EdgeKey<br/>30 features"]
    end

    subgraph OUT["Feature Output"]
        E1["*.features.csv<br/>41 cols<br/>62,300 rows<br/>DELETED"]
    end

    subgraph VAL["Validation (survives)"]
        F1["C++ unit tests<br/>4/4"]
        F2["NetworkX reference<br/>max err 5.68e-14"]
        F3["full-data parity<br/>0.0 across 62,300"]
        F4["cluster smoke parity<br/>0.0, 4 modes"]
    end

    A1 --> B1
    A2 --> B1
    A3 --> B1
    B1 --> B2
    B2 --> C1
    C1 --> C2
    C2 --> D1
    D1 --> D2
    D1 --> D3
    D1 --> D4
    D1 --> D5
    D2 --> D6
    D3 --> D6
    D4 --> D6
    D5 --> D6
    D6 --> E1
    E1 --> F1
    E1 --> F2
    E1 --> F3
    E1 --> F4

    style B2 fill:#ffe6e6,stroke:#cc0000,stroke-dasharray: 5 5
    style C2 fill:#ffe6e6,stroke:#cc0000,stroke-dasharray: 5 5
    style E1 fill:#ffe6e6,stroke:#cc0000,stroke-dasharray: 5 5
```

**Red dashed boxes are deleted artifacts.** They were produced and validated; they are no longer on disk. Everything downstream of them is preserved as reports and JSON results.

---

## 2. The two pipelines side by side

```mermaid
graph LR
    subgraph LEG["LEGACY PIPELINE — root of repo"]
        L1["build_graph_windows.py<br/>SQLite aggregation"]
        L2["derived/graph_windows.csv<br/>10,355 windows × 19 cols"]
        L3["evaluate_models.py<br/>LR / RF / MLP"]
        L4["evaluate_ablation.py<br/>flow / graph / combined"]
        L5["tune_thresholds.py<br/>threshold_stability.py"]
        L6["hpc_cluster/src/*.cu<br/>CUDA graph aggregation"]
        L7["derived/*_results.csv<br/>ALL ML METRICS"]
    end

    subgraph CUR["CURRENT PIPELINE — final_Project/"]
        R1["prepare_inputs.py"]
        R2["HPCFLOW1 binaries"]
        R3["graph_processor.cpp<br/>seq/OMP/MPI/hybrid"]
        R4["30 features, 41 cols"]
        R5["0.0 parity validation"]
        R6["benchmark_summary.csv<br/>45 runs"]
    end

    L1 --> L2 --> L3
    L2 --> L4
    L2 --> L5
    L2 --> L6
    L3 --> L7
    L4 --> L7
    L5 --> L7

    R1 --> R2 --> R3 --> R4 --> R5
    R3 --> R6

    style L7 fill:#fff3cd,stroke:#856404
    style R5 fill:#d4edda,stroke:#155724
```

**The two pipelines share no code, no feature definitions, and no intermediate files.** The only thing they share is a subject: CIC-DDoS2019 traffic.

| Dimension | Legacy | Current |
|---|---|---|
| Input | Raw CSV parsed directly | `HPCFLOW1` binary |
| Column count | 19 (3 metadata + 16 graph) | 41 (11 metadata/label + 30 predictors) |
| Feature types | Graph only | 12 flow + 18 graph |
| Windows | 10,355 | 4,956 valid of 10,355 |
| Parallelism | C++/OpenMP benchmark + CUDA | seq/OMP/MPI/hybrid, fully validated |
| **All ML results** | ✅ | ❌ |
| **The GPU result** | ✅ | ❌ |
| **All cluster timings** | ✅ (jobs 191626–191674) | ❌ (smoke only) |
| **All HPC validation** | ❌ | ✅ |
| **All OpenMP scaling** | ❌ | ✅ |

### 2.1 Why this is the project's principal risk

```mermaid
graph TD
    A["Reader sees: GPU speedup 1.077×<br/>ML F1 = 0.83<br/>HPC validated to 1e-14"]
    B["Reader concludes:<br/>GPU-accelerated ML<br/>on validated HPC features"]
    C["Reality:<br/>GPU + ML on legacy 19-col<br/>HPC validation on current 41-col<br/>Never joined"]
    A --> B
    B -.->|"FALSE"| C
```

No document in the repository states this in one place. `LIMITATIONS.md` §8 and `PARAM_CLUSTER_READINESS.md` each address their own slice of it. See issue I08 and remediation Phase 3.

---

## 3. Execution modes

```mermaid
graph TB
    CLI["graph_processor --mode X<br/>(bare-token parsing;<br/>--mode=X silently ignored)"]
    CLI --> SEQ["sequential<br/>single process<br/>single thread"]
    CLI --> OMP["openmp<br/>thread-local ifstream<br/>preallocated slots<br/>static/dynamic/guided"]
    CLI --> MPI["mpi<br/>MPI_Init_thread FUNNELED<br/>LPT by flow_count<br/>.rankX.part files<br/>MPI_Barrier + MPI_Reduce<br/>rank-0 deterministic merge"]
    CLI --> HYB["hybrid<br/>inter-rank LPT<br/>+ intra-rank OpenMP<br/>min 2 ranks × 2 threads"]

    SEQ --> OUT["merged features.csv<br/>deterministic order"]
    OMP --> OUT
    MPI --> OUT
    HYB --> OUT

    style CLI fill:#f8d7da,stroke:#721c24
```

### 3.1 Per-window work (the actual kernel)

```mermaid
graph LR
    W["Window w<br/>m_w flow records"] --> G["Build G_w = (V_w, E_w)<br/>sparse unordered_map<br/>EdgeKey = 64-bit pack"]
    G --> F1["12 flow features<br/>count/bytes/packets/duration<br/>mean, std, max"]
    G --> F2["18 graph features<br/>nodes, edges, degrees<br/>density, entropy<br/>concentration, weighted degree"]
    F1 --> R["Row: 41 columns"]
    F2 --> R
    R --> S["result.lines[index]<br/>index-addressed, no locks"]
```

Every window is **completely independent**. No cross-window reduction, no atomics, no shared accumulator. This is why bit-identical output across thread counts is the correct expectation, and why `0.0` float error is a meaningful pass rather than a tautology.

---

## 4. Measured cost structure (train, 3,176 windows)

```mermaid
pie showData
    title Where the 3.93 s goes — sequential, train
    "Graph construction" : 2.576
    "Binary read" : 1.052
    "Output write" : 0.006
    "Feature extraction" : 0.005
```

| Phase | Sequential | 8T per-thread | Speedup |
|---|---:|---:|---:|
| read | 1.052 s | 1.028 s | **1.02×** |
| graph build | 2.576 s | 0.566 s | **4.55×** |
| feature extraction | 0.0046 s | 0.0016 s | 2.9× |
| output write | 0.0064 s | 0.0037 s | 1.7× |

**The project is titled "parallel feature extraction," but feature extraction is 0.1% of runtime.** Graph construction is 66% and parallelises well. Binary read is 27% and does not parallelise at all, which is the single binding constraint and caps train at 2.69× by Amdahl.

See `09_PERFORMANCE_AND_SCALING_AUDIT.md` §3 for the derivation.

---

## 5. Where validation attaches

```mermaid
graph TB
    K["Feature kernel<br/>graph_features.cpp"]
    K --> L1["L1: C++ unit tests<br/>4 cases<br/>empty, repeated/bidirectional,<br/>self-loop/single-node,<br/>zero-traffic/overflow"]
    K --> L2["L2: NetworkX reference<br/>60 windows, 1,800 checks<br/>max err 7.28e-12 / 5.68e-14 / 5.82e-11"]
    K --> L3["L3: full-data parity<br/>62,300 rows × 5 thread counts<br/>0.0 error"]
    K --> L4["L4: cluster parity<br/>4 modes × 2 fixtures<br/>0.0 error"]

    style K fill:#d4edda,stroke:#155724
    style L2 fill:#d4edda,stroke:#155724
```

L2 is the decisive layer: NetworkX is a third-party implementation, so agreement at `1e-14` cannot be produced by a shared misunderstanding.

---

## 6. Where the architecture diverges from the synopsis

| Synopsis element | As built | Gap type |
|---|---|---|
| Graph construction, 30 features | ✅ Complete, validated | none |
| OpenMP | ✅ Complete, measured | none |
| MPI | ✅ Correct, unmeasured | performance missing |
| Hybrid MPI+OpenMP | ✅ Correct, unmeasured | performance missing |
| GPU for MLP train/infer | ❌ GPU exists for graph aggregation only | **wrong target** |
| LR / RF / MLP | ✅ On legacy 19-col features | **wrong feature set** |
| flow/graph/combined ablation | ✅ On legacy 19-col features | **wrong feature set** |
| Streamlit dashboard (5 panels) | ❌ Absent | **not started** |
| FPR, PR-AUC | ⚠️ PR-AUC present under another name; FPR derivable not stored | partial |
| CPU/GPU utilisation, H2D/D2H | ❌ Not measured | **absent** |
| Cluster scaling | ❌ Blocked externally | blocked |

Five of eleven elements are complete. Two are correct-but-misplaced. One is blocked by infrastructure. Three are not started.

---

## 7. Repository layout

```
D:\HPC\
├── README.md                          ← describes LEGACY pipeline as reproducible
├── requirements.txt                   ← pandas, numpy, scikit-learn
├── PROJECT_SYNOPSIS_DDOS_FINAL (1).docx
│
├── [LEGACY PIPELINE]
├── build_graph_windows.py             ← SQLite windowing
├── evaluate_models.py                 ← LR/RF/MLP, sklearn
├── evaluate_ablation.py
├── tune_thresholds.py, threshold_stability.py
├── benchmark_graph_openmp.cpp
├── derived/
│   ├── graph_windows.csv              ← 10,355 × 19
│   ├── cross_capture_results.csv      ← ALL ML METRICS
│   ├── ablation_results.csv
│   ├── threshold_stability_summary.csv
│   ├── hpc_benchmark_summary.csv      ← LEGACY benchmark
│   └── representative_benchmarks/     ← jobs 191626-191674
├── hpc_cluster/
│   ├── src/benchmark_graph_gpu.cu     ← THE ONLY GPU CODE
│   ├── reports/{GPU_IMPLEMENTATION,PERFORMANCE_REPORT,EXPERIMENT_LOG}.md
│   └── data/reference_graph_windows.csv
│
├── [CURRENT PIPELINE]
├── final_Project/
│   ├── DDoS_Detection_Windows_Generation.ipynb   ← defaults to smoke mode
│   ├── HPC_MPI_OpenMP/
│   │   ├── src/{graph_processor,graph_features}.cpp
│   │   ├── python/{prepare_inputs,build_v2_ml_and_qa,validate_features}.py
│   │   ├── slurm/run_scaling.slurm
│   │   ├── reports/
│   │   └── results_local_scaling/
│   └── HPC_FINAL_HANDOVER_V2/
│       ├── 01_ML_READY_DATA/          ← DELETED
│       ├── 02_GRAPH_OUTPUTS/          ← present
│       ├── 03_HPC_BENCHMARKS/         ← present
│       ├── 04_SOURCE_CODE/
│       ├── 05_VALIDATION_REPORTS/     ← present
│       └── 06_DOCUMENTATION/          ← present
│
└── final_Project/PROJECT_SYNOPSIS_COMPLIANCE_AUDIT/   ← this audit
```

---

## 8. Deployment reality

Nothing is deployed as a service. This is an offline research pipeline:

- No `Dockerfile`, no `docker-compose`, no `requirements-lock`
- No CI configuration (`.github/workflows` absent)
- No test runner configuration (`pytest.ini`, `tox.ini` absent)
- No package metadata (`setup.py`, `pyproject.toml` absent)
- No service, no endpoint, no scheduler outside Slurm

C++ tests are hand-compiled executables. Python validation is script-per-invocation. This is appropriate for a research artifact and should not be presented as production software.
