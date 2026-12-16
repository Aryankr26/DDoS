#!/usr/bin/env python3
"""Prepare storage-minimal, canonical HPCFLOW1 tiered binaries and weak-scaling manifests directly from processed_full Parquet."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import struct
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import psutil

from prepare_inputs import (
    HEADER_FORMAT,
    HEADER_SIZE,
    MAGIC,
    RECORD_DTYPE,
    VERSION,
    capture_for,
    counter_column,
    find_flow_files,
    quote_sql,
)

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
PROCESSED_FULL = Path(r"D:\HPC\DDoS_project_outputs\processed_full")
AUDIT_DIR = PROJECT_ROOT / "reports" / "dataset_audit"
STAGE_DIR = PROJECT_ROOT / "cluster_stage_minimal"
EXE = PROJECT_ROOT / "build" / "graph_processor.exe"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_valid_train_windows(table_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with table_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["split"] == "train" and row["valid"] == "True":
                rows.append(row)
    rows.sort(key=lambda r: int(r["window_id"]))
    return rows


def select_tier1_rep_windows(valid_rows: list[dict[str, Any]], target_flows: int = 500_000) -> list[dict[str, Any]]:
    """Select balanced benign + DDoS complete windows totaling ~500k-650k flows."""
    benign = [r for r in valid_rows if int(r["label"]) == 0]
    ddos = [r for r in valid_rows if int(r["label"]) == 1 and 15_000 <= int(r["n_flows"]) <= 45_000]
    # Take up to 40 evenly spaced benign + 16 evenly spaced DDoS windows
    b_idx = sorted({round(i * (len(benign) - 1) / 39) for i in range(40)})
    selected = [benign[i] for i in b_idx]
    running = sum(int(r["n_flows"]) for r in selected)
    d_step = max(1, len(ddos) // 20)
    for r in ddos[::d_step]:
        if running >= target_flows:
            break
        selected.append(r)
        running += int(r["n_flows"])
    selected.sort(key=lambda r: int(r["window_id"]))
    return selected


def select_tier2_10m_windows(valid_rows: list[dict[str, Any]], target_flows: int = 10_000_000) -> list[dict[str, Any]]:
    """Select complete valid windows covering ~10M flows across benign & DDoS, ordered by window_id."""
    # Include all benign valid windows first (to preserve class diversity), then evenly spaced DDoS windows across the train day up to target_flows
    benign = [r for r in valid_rows if int(r["label"]) == 0]
    ddos = [r for r in valid_rows if int(r["label"]) == 1]
    selected_ddos: list[dict[str, Any]] = []
    running = sum(int(r["n_flows"]) for r in benign)
    # Greedily sample evenly spaced indices across ddos
    step = max(1, len(ddos) // 450)
    for pass_offset in range(step):
        for r in ddos[pass_offset::step]:
            if running >= target_flows:
                break
            selected_ddos.append(r)
            running += int(r["n_flows"])
        if running >= target_flows:
            break

    selected = benign + selected_ddos
    selected.sort(key=lambda r: int(r["window_id"]))
    return selected


def write_tier_from_parquet(
    conn: duckdb.DuckDBPyConnection,
    tier_name: str,
    selected_rows: list[dict[str, Any]],
    out_dir: Path,
    batch_size: int = 65536,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = find_flow_files(PROCESSED_FULL, "train")
    input_paths = ", ".join(quote_sql(str(p).replace("\\", "/")) for p in paths)

    manifest_rows: list[dict[str, Any]] = []
    flow_offset = 0
    for idx, row in enumerate(selected_rows):
        wid = int(row["window_id"])
        fc = int(row["n_flows"])
        start_s = wid * 5
        manifest_rows.append({
            "window_index": idx,
            "window_uid": f"{row['dataset']}:{capture_for('train')}:{wid}",
            "dataset": row["dataset"],
            "capture_id": capture_for("train"),
            "split": "train",
            "window_id": wid,
            "window_start_epoch_s": start_s,
            "window_end_epoch_s": start_s + 5,
            "window_start_utc": row["window_start"],
            "window_end_utc": dt.datetime.fromtimestamp(start_s + 5, dt.timezone.utc).isoformat(),
            "flow_offset": flow_offset,
            "flow_count": fc,
            "valid": 1,
            "label": int(row["label"]),
        })
        flow_offset += fc

    expected_flows = flow_offset
    wids_sql = ",".join(str(r["window_id"]) for r in manifest_rows)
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
        WHERE wid IN ({wids_sql})
        ORDER BY wid, ts, file_id
    """

    bin_path = out_dir / f"{tier_name}.flows.bin"
    man_path = out_dir / f"{tier_name}.windows.csv"
    fields = list(manifest_rows[0].keys())
    with man_path.open("w", newline="\n", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        w.writerows(manifest_rows)

    header = struct.pack(HEADER_FORMAT, MAGIC, VERSION, RECORD_DTYPE.itemsize, expected_flows, b"\0" * 8)
    rows_written = 0
    win_pos = 0
    cur_wid: int | None = None
    cur_count = 0

    t0 = time.perf_counter()
    with bin_path.open("wb") as out:
        out.write(header)
        reader = conn.sql(query).to_arrow_reader(batch_size=batch_size)
        for batch in reader:
            wids = batch.column(0).to_numpy(zero_copy_only=False)
            timestamps = batch.column(1).to_numpy(zero_copy_only=False)
            if np.any(np.floor(timestamps / 5.0).astype(np.int64) != wids.astype(np.int64)):
                raise ValueError("Window ID disagrees with timestamp")
            n = batch.num_rows
            recs = np.empty(n, dtype=RECORD_DTYPE)
            recs["src"] = batch.column(3).to_numpy(zero_copy_only=False).astype("<u4", copy=False)
            recs["dst"] = batch.column(4).to_numpy(zero_copy_only=False).astype("<u4", copy=False)
            recs["fpk"] = counter_column(batch, 5, "fpk")
            recs["bpk"] = counter_column(batch, 6, "bpk")
            recs["fby"] = counter_column(batch, 7, "fby")
            recs["bby"] = counter_column(batch, 8, "bby")
            durs = batch.column(9).to_numpy(zero_copy_only=False)
            if not np.all(np.isfinite(durs)) or np.any(durs < 0):
                raise ValueError("Invalid duration")
            recs["duration_s"] = durs.astype("<f8", copy=False)

            for wid in wids:
                wid = int(wid)
                if cur_wid is None:
                    cur_wid = wid
                if wid != cur_wid:
                    assert manifest_rows[win_pos]["window_id"] == cur_wid
                    assert manifest_rows[win_pos]["flow_count"] == cur_count
                    win_pos += 1
                    cur_wid = wid
                    cur_count = 0
                cur_count += 1
            out.write(recs.tobytes(order="C"))
            rows_written += n

    if cur_wid is not None:
        assert manifest_rows[win_pos]["window_id"] == cur_wid
        assert manifest_rows[win_pos]["flow_count"] == cur_count
        win_pos += 1

    assert rows_written == expected_flows
    assert win_pos == len(manifest_rows)
    elapsed = time.perf_counter() - t0

    # Generate sequential reference CSV via authoritative C++ graph_processor.exe
    ref_csv = out_dir / f"{tier_name}.reference.features.csv"
    subprocess.run([
        str(EXE), "--mode", "sequential",
        "--input", str(bin_path),
        "--manifest", str(man_path),
        "--output", str(ref_csv),
    ], check=True, capture_output=True, text=True)

    return {
        "tier": tier_name,
        "windows": len(manifest_rows),
        "flows": expected_flows,
        "benign_windows": sum(1 for r in manifest_rows if r["label"] == 0),
        "ddos_windows": sum(1 for r in manifest_rows if r["label"] == 1),
        "binary_file": bin_path.name,
        "binary_bytes": bin_path.stat().st_size,
        "binary_sha256": sha256_file(bin_path),
        "manifest_file": man_path.name,
        "manifest_bytes": man_path.stat().st_size,
        "manifest_sha256": sha256_file(man_path),
        "reference_file": ref_csv.name,
        "reference_bytes": ref_csv.stat().st_size,
        "reference_sha256": sha256_file(ref_csv),
        "prep_seconds": elapsed,
        "manifest_rows": manifest_rows,
    }


def write_weak_manifests(tier2_info: dict[str, Any], out_dir: Path) -> list[dict[str, Any]]:
    """Create tiny weak-scaling manifests (P=1,2,4,6,8,10) reusing strong_10m.flows.bin."""
    rows = tier2_info["manifest_rows"]
    total_flows = tier2_info["flows"]
    fields = list(rows[0].keys())
    weak_meta: list[dict[str, Any]] = []

    for p in (1, 2, 4, 6, 8, 10):
        target = round(total_flows * (p / 10.0))
        acc_flows = 0
        valid_win = 0
        updated = []
        for r in rows:
            nr = dict(r)
            if p == 10 or (acc_flows < target):
                nr["valid"] = 1
                acc_flows += int(r["flow_count"])
                valid_win += 1
            else:
                nr["valid"] = 0
            updated.append(nr)
        wpath = out_dir / f"weak_p{p}.windows.csv"
        with wpath.open("w", newline="\n", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader()
            w.writerows(updated)
        weak_meta.append({
            "cpus": p,
            "manifest_file": wpath.name,
            "manifest_bytes": wpath.stat().st_size,
            "manifest_sha256": sha256_file(wpath),
            "valid_windows": valid_win,
            "eligible_flows": acc_flows,
            "flows_per_cpu": acc_flows / p,
            "reuses_binary": tier2_info["binary_file"],
        })
    return weak_meta


def main() -> None:
    STAGE_DIR.mkdir(parents=True, exist_ok=True)
    temp_dir = STAGE_DIR / "_duckdb_tmp"
    temp_dir.mkdir(exist_ok=True)

    valid_train = load_valid_train_windows(AUDIT_DIR / "window_distribution.csv")
    t1_rows = select_tier1_rep_windows(valid_train, target_flows=500_000)
    t2_rows = select_tier2_10m_windows(valid_train, target_flows=10_000_000)

    conn = duckdb.connect()
    conn.execute("SET memory_limit = '2GB'")
    conn.execute(f"SET temp_directory = {quote_sql(str(temp_dir).replace(chr(92), '/'))}")
    conn.execute("SET threads = 4")
    conn.execute("SET preserve_insertion_order = false")

    try:
        t1 = write_tier_from_parquet(conn, "rep_500k", t1_rows, STAGE_DIR)
        t2 = write_tier_from_parquet(conn, "strong_10m", t2_rows, STAGE_DIR)
    finally:
        conn.close()
        for f in temp_dir.glob("*"):
            f.unlink(missing_ok=True)
        temp_dir.rmdir()

    weak_meta = write_weak_manifests(t2, STAGE_DIR)

    # Strip verbose manifest_rows before saving JSON summary
    t1_clean = {k: v for k, v in t1.items() if k != "manifest_rows"}
    t2_clean = {k: v for k, v in t2.items() if k != "manifest_rows"}

    total_stage_bytes = sum(p.stat().st_size for p in STAGE_DIR.glob("*") if p.is_file())
    summary = {
        "stage_directory": str(STAGE_DIR),
        "total_stage_bytes": total_stage_bytes,
        "total_stage_mib": total_stage_bytes / (1024 * 1024),
        "format": "HPCFLOW1 v1 (32-byte header + 48-byte FlowRecord, little-endian)",
        "tiers": [t1_clean, t2_clean],
        "weak_scaling_manifests_reusing_strong_10m": weak_meta,
    }
    out_json = PROJECT_ROOT / "reports" / "CLUSTER_STAGED_WORKLOADS.json"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Write checksum file inside STAGE_DIR
    chk_lines = []
    for p in sorted(STAGE_DIR.glob("*")):
        if p.is_file() and p.name != "staged_checksums.sha256":
            chk_lines.append(f"{sha256_file(p)}  {p.name}\n")
    (STAGE_DIR / "staged_checksums.sha256").write_text("".join(chk_lines), encoding="utf-8")

    print(f"Staged minimal HPCFLOW1 workloads in {STAGE_DIR} ({total_stage_bytes:,} bytes / {total_stage_bytes/(1024*1024):.2f} MiB)")
    print(f"  Tier 1 (rep_500k):   {t1_clean['windows']} windows, {t1_clean['flows']:,} flows, {t1_clean['binary_bytes']:,} bytes")
    print(f"  Tier 2 (strong_10m): {t2_clean['windows']} windows, {t2_clean['flows']:,} flows, {t2_clean['binary_bytes']:,} bytes")
    print("  Weak scaling manifests:")
    for w in weak_meta:
        print(f"    P={w['cpus']:2d}: {w['valid_windows']:4d} windows, {w['eligible_flows']:10,d} flows ({w['flows_per_cpu']:,.0f}/CPU)")


if __name__ == "__main__":
    main()
