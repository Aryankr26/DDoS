# Project Overview

**Project Title:** Design and Performance Evaluation of a Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection and Network Traffic Analysis (C-DAC HPC-AI Research Project)

## 1. End-to-End Pipeline & Scope of This Handover

```text
Raw network traffic (CIC-DDoS2019, NF-CICIDS2018-v3)
  -> Preprocessing & 5-second temporal windowing (completed upstream)
  -> HPCFLOW1 binary conversion & manifest reconciliation (completed & verified)
  -> Parallel C++ sparse directed graph construction & 30-feature extraction (this stage)
  -> Validated ML-ready dataset handover (01_ML_READY_DATA/)
  -> ML/DL classification & GPU acceleration (next team stage; out of current scope)
```

## 2. Dataset Summary (Verified)

- **Primary Dataset (`CIC-DDoS2019`):** 70,427,637 original flows → 69,944,838 cleaned flows (482,799 exact duplicates removed; 69,835,414 DDoS flows + 109,424 benign flows).
  - **Train (`01-12`):** 50,063,112 cleaned flows, 5,482 unique 5s windows → **3,176 valid windows** (896 benign, 2,280 DDoS; 50,053,230 eligible flows).
  - **Test (`03-11`):** 19,881,726 cleaned flows, 4,873 unique 5s windows → **1,780 valid windows** (904 benign, 876 DDoS; 19,871,248 eligible flows).
- **External Validation (`NF-CICIDS2018-v3`):** 20,115,529 original flows → 19,486,767 cleaned flows (628,762 exact duplicates removed), 72,170 unique 5s windows → **57,344 valid windows** (56,070 non-DDoS, 1,274 DDoS; 16,688,023 eligible flows; 14,826 windows excluded for `<10` flows or `>5%` non-DDoS attack traffic).
- **Total Verified Across All Splits:** 89,431,605 cleaned flows → **62,300 valid windows** (57,870 label `0`, 4,430 label `1`).

## 3. Execution & Validation Summary

- **Full-Data Sequential & OpenMP Processing:** Completed and verified across all 62,300 valid windows with 0.0 difference between Sequential and OpenMP outputs and `<6e-11` max absolute float error vs independent NetworkX reference.
- **Local OpenMP Scaling (3 reps x 5 thread counts x 3 splits):** Peak local speedups of `2.22x` (Train, 8T), `2.72x` (Test, 8T), and `3.40x` (External Validation, 6T) on Intel Core i5-11400 (6C/12T).
- **PARAM Rudra MPI & Hybrid Validation:** Compiled with GCC 12.3 / Open MPI 4.1.5 (`srun --mpi=pmix_v4`) and verified (`COMPLETED 0:0`, `0.0` float error) on synthetic (`192920–192923`) and real-smoke (`192909`, `192910`, `192924`, `192925`) workloads. Full/representative Rudra scaling remains **BLOCKED** by `/home` storage exhaustion (`1–5 MiB` free) and non-writable `/scratch`.
- **ML Readiness:** The ML/DL team can begin immediately using `01_ML_READY_DATA/`.
