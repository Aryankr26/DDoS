#!/usr/bin/env python3
"""Prepare audited Parquet flows as bounded-memory, window-sorted C++ binary inputs."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import struct
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import psutil


HEADER_FORMAT = "<8sIIQ8s"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
MAGIC = b"HPCFLOW1"
VERSION = 1
RECORD_DTYPE = np.dtype(
    [
        ("src", "<u4"),
        ("dst", "<u4"),
        ("fpk", "<u8"),
        ("bpk", "<u8"),
        ("fby", "<u8"),
        ("bby", "<u8"),
        ("duration_s", "<f8"),
    ],
    align=False,
)
assert RECORD_DTYPE.itemsize == 48


def quote_sql(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def capture_for(split: str) -> str:
    return {
        "train": "CIC-DDoS2019-2018-12-01",
        "test": "CIC-DDoS2019-2018-11-03",
        "external_validation": "NF-CICIDS2018-v3",
    }[split]


def load_windows(
    path: Path,
    limit: int | None,
) -> tuple[
    dict[str, list[dict[str, str]]],
    dict[str, int],
    dict[str, list[dict[str, Any]]],
    dict[str, int],
]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            grouped[row["split"]].append(row)
    selected: dict[str, list[dict[str, str]]] = {}
    for split, rows in grouped.items():
        rows.sort(key=lambda row: int(row["window_id"]))
        selected[split] = rows[:limit] if limit is not None else rows
    expected: dict[str, int] = {}
    manifests: dict[str, list[dict[str, Any]]] = {}
    for split, rows in selected.items():
        flow_offset = 0
        manifest_rows = []
        seen: set[int] = set()
        for index, row in enumerate(rows):
            wid = int(row["window_id"])
            if wid in seen:
                raise ValueError(f"{split} manifest contains duplicate window_id {wid}")
            seen.add(wid)
            flow_count = int(row["n_flows"])
            capture_id = capture_for(split)
            dataset = row["dataset"]
            start_s = wid * 5
            manifest_rows.append(
                {
                    "window_index": index,
                    "window_uid": f"{dataset}:{capture_id}:{wid}",
                    "dataset": dataset,
                    "capture_id": capture_id,
                    "split": split,
                    "window_id": wid,
                    "window_start_epoch_s": start_s,
                    "window_end_epoch_s": start_s + 5,
                    "window_start_utc": row["window_start"],
                    "window_end_utc": dt.datetime.fromtimestamp(
                        start_s + 5, dt.timezone.utc
                    ).isoformat(),
                    "flow_offset": flow_offset,
                    "flow_count": flow_count,
                    "valid": int(row["valid"] == "True"),
                    "label": int(row["label"]),
                    "n_other": int(row["n_other"]),
                    "attack_ratio": float(row["attack_ratio"]),
                    "other_ratio": float(row["other_ratio"]),
                    "source_file_count": int(row["n_files"]),
                    "source_file_ids": row["source_file_ids"],
                }
            )
            flow_offset += flow_count
        expected[split] = flow_offset
        manifests[split] = manifest_rows
    return selected, {split: len(rows) for split, rows in selected.items()}, manifests, expected


def write_manifest(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "window_index",
        "window_uid",
        "dataset",
        "capture_id",
        "split",
        "window_id",
        "window_start_epoch_s",
        "window_end_epoch_s",
        "window_start_utc",
        "window_end_utc",
        "flow_offset",
        "flow_count",
        "valid",
        "label",
        "n_other",
        "attack_ratio",
        "other_ratio",
        "source_file_count",
        "source_file_ids",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def find_flow_files(dataset_root: Path, split: str) -> list[Path]:
    if split == "train":
        pattern = "01-12__*.parquet"
    elif split == "test":
        pattern = "03-11__*.parquet"
    elif split == "external_validation":
        pattern = "ids2018__*.parquet"
    else:
        raise ValueError(f"Unknown split {split}")
    paths = sorted((dataset_root / "flows").glob(pattern))
    if not paths:
        raise FileNotFoundError(f"No flow Parquet files for {split} under {dataset_root}")
    return paths


def counter_column(batch: Any, index: int, name: str) -> np.ndarray:
    values = batch.column(index).to_numpy(zero_copy_only=False)
    if not np.all(np.isfinite(values)) or np.any(values < 0) or np.any(values != np.floor(values)):
        raise ValueError(f"Invalid packet/byte counter in batch column {name}")
    if values.size and float(values.max()) >= 2**64:
        raise OverflowError(f"{name} value exceeds uint64")
    return values.astype("<u8", copy=False)


def prepare_split(
    connection: Any,
    dataset_root: Path,
    out_dir: Path,
    split: str,
    windows: list[dict[str, Any]],
    expected_rows: int,
    batch_size: int,
    process: psutil.Process,
) -> dict[str, Any]:
    paths = find_flow_files(dataset_root, split)
    input_paths = ", ".join(quote_sql(str(path).replace("\\", "/")) for path in paths)
    selected_ids = sorted(int(row["window_id"]) for row in windows)
    where_clause = ""
    if len(selected_ids) != len(windows):
        raise AssertionError("Unexpected window selection mismatch")
    if windows and len(windows) < 1500:
        where_clause = "WHERE wid IN (" + ",".join(str(wid) for wid in selected_ids) + ")"
    elif not windows:
        raise ValueError(f"No windows selected for {split}")

    query = f"""
        SELECT
            CAST(wid AS BIGINT) AS wid,
            CAST(ts AS DOUBLE) AS ts,
            CAST(file_id AS SMALLINT) AS file_id,
            CAST(src AS UINTEGER) AS src,
            CAST(dst AS UINTEGER) AS dst,
            CAST(fpk AS DOUBLE) AS fpk,
            CAST(bpk AS DOUBLE) AS bpk,
            CAST(fby AS DOUBLE) AS fby,
            CAST(bby AS DOUBLE) AS bby,
            CAST(dur AS DOUBLE) AS duration_s
        FROM read_parquet([{input_paths}])
        {where_clause}
        ORDER BY wid, ts, file_id
    """
    output_path = out_dir / f"{split}.flows.bin"
    manifest_path = out_dir / f"{split}.windows.csv"
    write_manifest(manifest_path, windows)

    digest = hashlib.sha256()
    expected_header = struct.pack(HEADER_FORMAT, MAGIC, VERSION, RECORD_DTYPE.itemsize, expected_rows, b"\0" * 8)
    rows_written = 0
    peak_rss = process.memory_info().rss
    window_position = 0
    current_window_id: int | None = None
    current_window_count = 0
    checked_windows = 0
    start = time.perf_counter()
    with output_path.open("wb+") as output:
        output.write(expected_header)
        digest.update(expected_header)
        reader = connection.sql(query).to_arrow_reader(batch_size=batch_size)
        for batch in reader:
            wids = batch.column(0).to_numpy(zero_copy_only=False)
            timestamps = batch.column(1).to_numpy(zero_copy_only=False)
            file_ids = batch.column(2).to_numpy(zero_copy_only=False)
            if np.any(np.floor(timestamps / 5.0).astype(np.int64) != wids.astype(np.int64)):
                raise ValueError(f"{split}: window ID disagrees with timestamp")
            record_count = batch.num_rows
            records = np.empty(record_count, dtype=RECORD_DTYPE)
            records["src"] = batch.column(3).to_numpy(zero_copy_only=False).astype("<u4", copy=False)
            records["dst"] = batch.column(4).to_numpy(zero_copy_only=False).astype("<u4", copy=False)
            records["fpk"] = counter_column(batch, 5, "fpk")
            records["bpk"] = counter_column(batch, 6, "bpk")
            records["fby"] = counter_column(batch, 7, "fby")
            records["bby"] = counter_column(batch, 8, "bby")
            durations = batch.column(9).to_numpy(zero_copy_only=False)
            if not np.all(np.isfinite(durations)) or np.any(durations < 0):
                raise ValueError(f"{split}: invalid duration")
            records["duration_s"] = durations.astype("<f8", copy=False)

            for wid in wids:
                wid = int(wid)
                if current_window_id is None:
                    current_window_id = wid
                if wid != current_window_id:
                    expected = windows[window_position]
                    if int(expected["window_id"]) != current_window_id or int(expected["flow_count"]) != current_window_count:
                        raise ValueError(
                            f"{split}: window {current_window_id} has {current_window_count} "
                            f"records; manifest says {expected['flow_count']}"
                        )
                    checked_windows += 1
                    window_position += 1
                    current_window_id = wid
                    current_window_count = 0
                current_window_count += 1
            payload = records.tobytes(order="C")
            output.write(payload)
            digest.update(payload)
            rows_written += record_count
            peak_rss = max(peak_rss, process.memory_info().rss)

        if current_window_id is not None:
            expected = windows[window_position]
            if int(expected["window_id"]) != current_window_id or int(expected["flow_count"]) != current_window_count:
                raise ValueError(
                    f"{split}: final window {current_window_id} has {current_window_count} "
                    f"records; manifest says {expected['flow_count']}"
                )
            checked_windows += 1
            window_position += 1

        if rows_written != expected_rows:
            raise ValueError(f"{split}: wrote {rows_written} flow records; expected {expected_rows}")
        if window_position != len(windows):
            raise ValueError(f"{split}: checked {window_position} windows; expected {len(windows)}")
        output.flush()
        os.fsync(output.fileno())

    elapsed = time.perf_counter() - start
    sha256 = digest.hexdigest()
    return {
        "split": split,
        "source_files": [str(path) for path in paths],
        "input_rows": expected_rows,
        "records_written": rows_written,
        "windows": len(windows),
        "valid_windows": sum(int(row["valid"]) for row in windows),
        "invalid_windows": sum(1 - int(row["valid"]) for row in windows),
        "records_checked_against_manifest": checked_windows,
        "record_size_bytes": RECORD_DTYPE.itemsize,
        "binary_bytes": output_path.stat().st_size,
        "manifest_bytes": manifest_path.stat().st_size,
        "peak_rss_bytes": peak_rss,
        "elapsed_seconds": elapsed,
        "flows_per_second": rows_written / elapsed if elapsed else 0.0,
        "sha256": sha256,
        "binary_path": str(output_path),
        "manifest_path": str(manifest_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--memory-limit", default="2GB")
    parser.add_argument("--batch-size", type=int, default=65536)
    parser.add_argument("--limit-windows", type=int)
    args = parser.parse_args()
    if args.threads < 1:
        raise ValueError("--threads must be >= 1")
    if args.limit_windows is not None and args.limit_windows < 1:
        raise ValueError("--limit-windows must be >= 1")
    dataset_root = args.dataset_root.resolve()
    audit_dir = args.audit_dir.resolve()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    duckdb_temp = out_dir / "duckdb_temp"
    duckdb_temp.mkdir(exist_ok=True)

    table_path = audit_dir / "window_distribution.csv"
    if not table_path.exists():
        raise FileNotFoundError(f"Run audit_dataset.py first; missing {table_path}")
    selected, _, manifests, expected_rows = load_windows(table_path, args.limit_windows)

    connection = duckdb.connect()
    connection.execute(f"SET memory_limit = {quote_sql(args.memory_limit)}")
    connection.execute(f"SET temp_directory = {quote_sql(str(duckdb_temp).replace(chr(92), '/'))}")
    connection.execute(f"SET threads = {int(args.threads)}")
    connection.execute("SET preserve_insertion_order = false")
    process = psutil.Process()
    start = time.perf_counter()
    results = []
    try:
        for split, windows in manifests.items():
            print(
                f"Preparing {split}: {expected_rows[split]:,} flows, {len(windows):,} windows",
                flush=True,
            )
            result = prepare_split(
                connection,
                dataset_root,
                out_dir,
                split,
                windows,
                expected_rows[split],
                args.batch_size,
                process,
            )
            results.append(result)
            print(
                f"Completed {split}: {result['binary_bytes']:,} bytes, "
                f"{result['elapsed_seconds']:.2f}s, SHA-256={result['sha256']}",
                flush=True,
            )
    finally:
        connection.close()

    report = {
        "dataset_root": str(dataset_root),
        "audit_dir": str(audit_dir),
        "output_dir": str(out_dir),
        "format": {
            "header": {
                "format": HEADER_FORMAT,
                "size_bytes": HEADER_SIZE,
                "magic": MAGIC.decode("ascii"),
                "version": VERSION,
                "record_size_bytes": RECORD_DTYPE.itemsize,
                "endianness": "little",
            },
            "record_fields": [
                {"name": name, "dtype": dtype.str, "offset_bytes": RECORD_DTYPE.fields[name][1]}
                for name, (dtype, _) in RECORD_DTYPE.fields.items()
            ],
            "counter_policy": "All packet/byte counts were audited as finite, nonnegative integers; encoded uint64.",
            "label_policy": "Labels are only in the window manifest; the binary flow record contains no labels or attack type.",
            "sort_order": ["capture/split file", "window_id", "timestamp", "file_id"],
        },
        "limit_windows": args.limit_windows,
        "memory_limit": args.memory_limit,
        "threads": args.threads,
        "batch_size": args.batch_size,
        "peak_rss_bytes": max((row["peak_rss_bytes"] for row in results), default=process.memory_info().rss),
        "total_elapsed_seconds": time.perf_counter() - start,
        "integrity": {
            "all_manifest_flow_counts_match": all(
                row["input_rows"] == row["records_written"] and
                row["windows"] == row["records_checked_against_manifest"]
                for row in results
            ),
            "prepared_splits": len(results),
        },
        "splits": results,
    }
    report_path = out_dir / "input_preparation_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Preparation report: {report_path}", flush=True)


if __name__ == "__main__":
    main()
