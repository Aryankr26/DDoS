#!/usr/bin/env python3
"""Final QA verification, SHA-256 manifest generation, and ZIP packaging for HPC_FINAL_HANDOVER_V2."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
import zipfile
from pathlib import Path

import numpy as np
import pyarrow.csv as pacsv
import pyarrow.parquet as pq


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_qa(handover: Path) -> None:
    required_paths = [
        "README.md",
        "01_ML_READY_DATA/train_features.csv",
        "01_ML_READY_DATA/train_features.parquet",
        "01_ML_READY_DATA/test_features.csv",
        "01_ML_READY_DATA/test_features.parquet",
        "01_ML_READY_DATA/external_features.csv",
        "01_ML_READY_DATA/external_features.parquet",
        "01_ML_READY_DATA/feature_dictionary.csv",
        "01_ML_READY_DATA/feature_groups.json",
        "01_ML_READY_DATA/dataset_summary.csv",
        "01_ML_READY_DATA/feature_ranges.csv",
        "01_ML_READY_DATA/label_mapping.json",
        "01_ML_READY_DATA/ml_input_schema.json",
        "01_ML_READY_DATA/ML_TEAM_README.md",
        "02_GRAPH_OUTPUTS/GRAPH_README.md",
        "02_GRAPH_OUTPUTS/representative_graphs_manifest.json",
        "02_GRAPH_OUTPUTS/graph_statistics/graph_feature_statistics_by_split_label.csv",
        "03_HPC_BENCHMARKS/benchmark_results.csv",
        "03_HPC_BENCHMARKS/benchmark_summary.csv",
        "03_HPC_BENCHMARKS/execution_configurations.json",
        "03_HPC_BENCHMARKS/benchmark_methodology.md",
        "03_HPC_BENCHMARKS/slurm_logs/sacct_smoke_jobs.psv",
        "04_SOURCE_CODE/Makefile",
        "04_SOURCE_CODE/requirements.txt",
        "04_SOURCE_CODE/build_instructions.md",
        "05_VALIDATION_REPORTS/dataset_validation.json",
        "05_VALIDATION_REPORTS/feature_validation.json",
        "05_VALIDATION_REPORTS/final_task_status.json",
        "06_DOCUMENTATION/PROJECT_OVERVIEW.md",
        "06_DOCUMENTATION/HPC_IMPLEMENTATION.md",
        "06_DOCUMENTATION/FEATURE_EXTRACTION_METHOD.md",
        "06_DOCUMENTATION/EXPERIMENT_LOG.md",
        "06_DOCUMENTATION/PERFORMANCE_ANALYSIS.md",
        "06_DOCUMENTATION/LIMITATIONS.md",
        "06_DOCUMENTATION/REPRODUCIBILITY_GUIDE.md",
        "06_DOCUMENTATION/FINAL_HPC_REPORT.md",
    ]
    for rel in required_paths:
        p = handover / rel
        if not p.is_file():
            raise FileNotFoundError(f"Missing required handover file: {p}")

    # Verify ML schema and datasets
    schema = json.loads((handover / "01_ML_READY_DATA" / "ml_input_schema.json").read_text(encoding="utf-8"))
    predictors = schema["predictor_whitelist"]
    meta = schema["metadata_columns_excluded_from_X"]
    assert len(predictors) == 30
    assert len(meta) == 8
    forbidden = {"attack_ratio", "n_ddos", "n_other", "other_ratio", "label_10", "label_50", "src_ip", "dst_ip"}

    expected_rows = {"train_features": 3176, "test_features": 1780, "external_features": 57344}
    for stem, nrows in expected_rows.items():
        t_csv = pacsv.read_csv(handover / "01_ML_READY_DATA" / f"{stem}.csv")
        t_pq = pq.read_table(handover / "01_ML_READY_DATA" / f"{stem}.parquet")
        assert t_csv.num_rows == nrows and t_pq.num_rows == nrows, f"Row count mismatch on {stem}"
        assert t_csv.column_names == meta + predictors
        assert t_pq.column_names == meta + predictors
        assert not (forbidden & set(t_csv.column_names)), f"Leakage column in {stem}"
        assert all(t_pq["valid"].to_pylist()), f"Invalid row in {stem}"
        for col in predictors:
            arr = t_pq[col].to_numpy(zero_copy_only=False).astype(float)
            assert not np.isnan(arr).any() and not np.isinf(arr).any(), f"Non-finite in {stem}.{col}"

    # Verify benchmark summary formulas
    with (handover / "03_HPC_BENCHMARKS" / "benchmark_results.csv").open(newline="", encoding="utf-8") as f:
        raw = list(csv.DictReader(f))
    with (handover / "03_HPC_BENCHMARKS" / "benchmark_summary.csv").open(newline="", encoding="utf-8") as f:
        summ = list(csv.DictReader(f))
    seq_med = {}
    for split in ("train", "test", "external_validation"):
        seq_walls = [float(r["total_wall_seconds"]) for r in raw if r["split"] == split and r["mode"] == "sequential"]
        seq_med[split] = statistics.median(seq_walls)
    for row in summ:
        s = row["split"]
        med = float(row["median_total_wall_s"])
        cpus = int(row["allocated_cpus"])
        exp_sp = seq_med[s] / med
        exp_eff = (exp_sp / cpus) * 100.0
        assert math.isclose(float(row["speedup_end_to_end"]), exp_sp, rel_tol=1e-9)
        assert math.isclose(float(row["parallel_efficiency_pct"]), exp_eff, rel_tol=1e-9)

    # Verify zero private keys or credential markers
    for p in handover.rglob("*"):
        if p.is_file() and p.suffix in {".md", ".json", ".csv", ".ps1", ".sh", ".slurm", ".py", ".cpp", ".hpp", ".txt", ".out", ".err", ".psv"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if "PRIVATE KEY" in txt:
                raise AssertionError(f"Credential marker found in {p}")

    # Generate checksum_manifest.sha256 for all files in handover (excluding itself)
    manifest_path = handover / "05_VALIDATION_REPORTS" / "checksum_manifest.sha256"
    lines = []
    file_count = 0
    for p in sorted(handover.rglob("*")):
        if p.is_file() and p != manifest_path:
            rel = str(p.relative_to(handover)).replace("\\", "/")
            lines.append(f"{sha256_file(p)}  {rel}\n")
            file_count += 1
    manifest_path.write_text("".join(lines), encoding="utf-8")
    print(f"QA PASS: verified all datasets, schemas, benchmark math, security, and checksummed {file_count} files.")


def build_and_verify_zip(handover: Path, archive: Path) -> None:
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(handover.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(handover.parent))
    with zipfile.ZipFile(archive, "r") as zf:
        corrupt = zf.testzip()
        if corrupt is not None:
            raise RuntimeError(f"ZIP CRC error on {corrupt}")
        count = len(zf.namelist())
    print(f"ZIP PASS: {archive} ({archive.stat().st_size} bytes, {count} files, testzip()=None)")


def main() -> None:
    handover = Path(r"D:\HPC\final_Project\HPC_FINAL_HANDOVER_V2")
    archive = Path(r"D:\HPC\final_Project\HPC_FINAL_HANDOVER_V2.zip")
    run_qa(handover)
    build_and_verify_zip(handover, archive)


if __name__ == "__main__":
    main()
