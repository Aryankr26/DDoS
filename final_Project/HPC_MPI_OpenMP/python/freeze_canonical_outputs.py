#!/usr/bin/env python3
"""Freeze canonical valid-only 30-feature ML-ready datasets and generate immutable manifest & SHA-256 checksums."""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
REPO_ROOT = PROJECT_ROOT.parent.parent
ALL_FEATURES_CSV = PROJECT_ROOT / "results_local_scaling" / "ml" / "all_features.csv"
FROZEN_DIR = PROJECT_ROOT.parent / "HPC_FINAL_HANDOVER_V2" / "01_ML_READY_DATA"
REPORTS_DIR = PROJECT_ROOT / "reports"

FLOW_FEATURES = [
    "flow_count", "total_packets", "total_bytes", "mean_packets", "std_packets", "max_packets",
    "mean_bytes", "std_bytes", "max_bytes", "mean_duration", "std_duration", "max_duration",
]
GRAPH_FEATURES = [
    "num_nodes", "num_edges", "unique_src", "unique_dst", "avg_in_degree", "max_in_degree",
    "std_in_degree", "avg_out_degree", "max_out_degree", "std_out_degree", "graph_density",
    "source_entropy", "destination_entropy", "source_concentration", "destination_concentration",
    "max_weighted_in_degree", "max_weighted_out_degree", "src_dst_ratio",
]
ALL_PREDICTORS = FLOW_FEATURES + GRAPH_FEATURES
METADATA_COLS = [
    "window_uid", "dataset", "capture_id", "split",
    "window_start_utc", "window_end_utc", "valid", "label",
]
INTEGER_FEATURES = {
    "flow_count", "total_packets", "total_bytes", "max_packets", "max_bytes",
    "num_nodes", "num_edges", "unique_src", "unique_dst", "max_in_degree", "max_out_degree",
    "max_weighted_in_degree", "max_weighted_out_degree",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head_sha() -> str:
    res = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return res.stdout.strip() if res.returncode == 0 else "UNKNOWN"


def main() -> None:
    FROZEN_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(ALL_FEATURES_CSV)
    valid_df = df[df["valid"] == 1].copy()
    assert list(valid_df.columns) == METADATA_COLS + ALL_PREDICTORS

    # Verify zero nulls/NaNs/Infs and zero UID overlap
    assert valid_df[ALL_PREDICTORS].isna().sum().sum() == 0
    assert np.isfinite(valid_df[ALL_PREDICTORS].to_numpy(dtype=float)).all()
    assert valid_df["window_uid"].nunique() == len(valid_df)

    split_files = {
        "train": "train_features",
        "test": "test_features",
        "external_validation": "external_features",
    }

    manifest_splits: dict[str, Any] = {}
    checksum_lines: list[str] = []
    summary_rows: list[dict[str, Any]] = []

    for split, stem in split_files.items():
        sub = valid_df[valid_df["split"] == split].copy().reset_index(drop=True)
        for col in INTEGER_FEATURES:
            sub[col] = sub[col].astype("int64")
        sub["label"] = sub["label"].astype("int64")
        sub["valid"] = True

        table = pa.Table.from_pandas(sub, preserve_index=False)
        csv_path = FROZEN_DIR / f"{stem}.csv"
        pq_path = FROZEN_DIR / f"{stem}.parquet"
        pacsv.write_csv(table, csv_path)
        pq.write_table(table, pq_path, compression="zstd")

        csv_sha = sha256_file(csv_path)
        pq_sha = sha256_file(pq_path)
        checksum_lines.append(f"{csv_sha}  {csv_path.name}\n")
        checksum_lines.append(f"{pq_sha}  {pq_path.name}\n")

        benign = int((sub["label"] == 0).sum())
        ddos = int((sub["label"] == 1).sum())
        manifest_splits[split] = {
            "dataset": str(sub["dataset"].iloc[0]),
            "capture_id": str(sub["capture_id"].iloc[0]),
            "row_count": int(len(sub)),
            "column_count": int(len(sub.columns)),
            "label_distribution": {"0_benign_or_non_ddos": benign, "1_ddos": ddos},
            "ddos_share": float(ddos / len(sub)),
            "csv_path": str(csv_path),
            "csv_bytes": int(csv_path.stat().st_size),
            "csv_sha256": csv_sha,
            "parquet_path": str(pq_path),
            "parquet_bytes": int(pq_path.stat().st_size),
            "parquet_sha256": pq_sha,
        }
        summary_rows.append({
            "dataset": str(sub["dataset"].iloc[0]),
            "split": split,
            "valid_windows": len(sub),
            "benign_windows_valid": benign,
            "ddos_windows_valid": ddos,
            "ddos_ratio_valid": ddos / len(sub),
            "predictor_count": len(ALL_PREDICTORS),
            "csv_sha256": csv_sha,
            "parquet_sha256": pq_sha,
        })

    # Write dataset_summary.csv, feature_groups.json, dataset_checksums.sha256 in FROZEN_DIR
    pd.DataFrame(summary_rows).to_csv(FROZEN_DIR / "dataset_summary.csv", index=False)
    (FROZEN_DIR / "feature_groups.json").write_text(
        json.dumps({
            "flow_only": {"count": 12, "columns": FLOW_FEATURES},
            "graph_only": {"count": 18, "columns": GRAPH_FEATURES},
            "combined": {"count": 30, "columns": ALL_PREDICTORS},
        }, indent=2),
        encoding="utf-8",
    )
    (FROZEN_DIR / "dataset_checksums.sha256").write_text("".join(checksum_lines), encoding="utf-8")

    # Write tracked canonical manifest & checksums in reports/
    manifest = {
        "frozen_at_utc": "2026-12-16",
        "code_commit_sha": git_head_sha(),
        "source_dataset_provenance": r"D:\HPC\DDoS_project_outputs\processed_full",
        "generation_commands": [
            "python final_Project/HPC_MPI_OpenMP/python/extract_features.py --flow-dir D:\\HPC\\DDoS_project_outputs\\processed_full\\flows --window-dir D:\\HPC\\DDoS_project_outputs\\processed_full --split <split> --output ...",
            "python final_Project/HPC_MPI_OpenMP/python/freeze_canonical_outputs.py",
        ],
        "authoritative_cpp_parity_max_rel_error": 1.0725691019653888e-13,
        "window_uid_semantics": "{dataset}:{capture_id}:{window_id} where window_id = floor(timestamp_s / 5)",
        "column_order": METADATA_COLS + ALL_PREDICTORS,
        "metadata_columns": METADATA_COLS,
        "predictor_columns": ALL_PREDICTORS,
        "flow_features": FLOW_FEATURES,
        "graph_features": GRAPH_FEATURES,
        "target_column": "label",
        "total_valid_windows": int(len(valid_df)),
        "splits": manifest_splits,
    }
    (REPORTS_DIR / "FROZEN_FEATURE_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    (REPORTS_DIR / "FROZEN_FEATURE_CHECKSUMS.sha256").write_text("".join(checksum_lines), encoding="utf-8")
    print(f"FROZEN {len(valid_df)} valid windows across 3 splits into {FROZEN_DIR}")
    for s, info in manifest_splits.items():
        print(f"  {s}: rows={info['row_count']}, cols={info['column_count']}, csv_sha256={info['csv_sha256'][:16]}..., pq_sha256={info['parquet_sha256'][:16]}...")


if __name__ == "__main__":
    main()
