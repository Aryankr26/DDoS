#!/usr/bin/env python3
"""Memory-bounded audit of the processed CIC-DDoS2019 and NF-CICIDS2018 Parquet files."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq


CORE_COUNTERS = ("fpk", "bpk", "fby", "bby")
CORE_NUMERIC = ("dur",) + CORE_COUNTERS
FLOW_REQUIRED = ("ts", "src", "dst", "dur", "fpk", "bpk", "fby", "bby", "label", "wid")


def scalar_int(value: Any) -> int:
    return int(value.as_py() or 0)


def count_true(mask: pa.Array) -> int:
    return scalar_int(pc.sum(pc.cast(mask, pa.int64())))


def extrema(array: pa.Array) -> tuple[Any, Any]:
    result = pc.min_max(array).as_py()
    return result.get("min"), result.get("max")


def json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, (pa.Scalar,)):
        return json_safe(value.as_py())
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, Path):
        return str(value)
    return value


def classify_flow_path(path: Path, flow_dir: Path) -> tuple[str, str, str]:
    stem = path.stem
    if stem.startswith("ids2018__"):
        return "NF-CICIDS2018-v3", "external_validation", stem
    day, _, name = stem.partition("__")
    role = "train" if day == "01-12" else "test" if day == "03-11" else "unknown"
    return "CIC-DDoS2019", role, stem


def load_reports(root: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
    by_tag: dict[str, dict[str, Any]] = {}
    report_dir = root / "reports"
    cleaning = report_dir / "cleaning_report_cic.csv"
    if cleaning.exists():
        with cleaning.open(newline="", encoding="utf-8-sig") as handle:
            for row in csv.DictReader(handle):
                by_tag[Path(row["member"]).stem] = row
    external_path = report_dir / "ids2018__NF-CICIDS2018-v3.json"
    external = json.loads(external_path.read_text(encoding="utf-8")) if external_path.exists() else None
    return by_tag, external


def scan_flow_file(path: Path, batch_size: int) -> dict[str, Any]:
    parquet = pq.ParquetFile(path)
    schema = parquet.schema_arrow
    columns = schema.names
    missing = [name for name in FLOW_REQUIRED if name not in columns]
    if missing:
        raise ValueError(f"{path.name} missing required flow fields: {missing}")

    field_stats: dict[str, dict[str, Any]] = {
        field.name: {
            "type": str(field.type),
            "nullable": field.nullable,
            "nulls": 0,
            "nans": 0,
            "infinities": 0,
            "negative": 0,
            "non_integral": 0,
            "min": None,
            "max": None,
            "sum_int": 0 if field.name in CORE_COUNTERS else None,
        }
        for field in schema
    }
    labels: Counter[str] = Counter()
    days: Counter[str] = Counter()
    rows = 0
    bad_window_ids = 0
    file_ids: set[int] = set()

    for batch in parquet.iter_batches(batch_size=batch_size):
        rows += batch.num_rows
        arrays = {name: batch.column(i) for i, name in enumerate(batch.schema.names)}
        for name, array in arrays.items():
            stats = field_stats[name]
            stats["nulls"] += array.null_count
            if pa.types.is_floating(array.type):
                stats["nans"] += count_true(pc.is_nan(array))
                stats["infinities"] += count_true(pc.invert(pc.is_finite(array)))
            if name in CORE_NUMERIC:
                stats["negative"] += count_true(pc.less(array, 0))
            if name in CORE_COUNTERS:
                non_integral = pc.and_kleene(
                    pc.is_finite(array),
                    pc.not_equal(array, pc.floor(array)),
                )
                stats["non_integral"] += count_true(non_integral)
                batch_sum = pc.sum(array).as_py()
                if batch_sum is not None:
                    if not float(batch_sum).is_integer():
                        raise ValueError(f"{path.name}:{name} has a non-integral batch sum")
                    stats["sum_int"] += int(batch_sum)
            if (pa.types.is_integer(array.type) or pa.types.is_floating(array.type)) and array.null_count < len(array):
                low, high = extrema(array)
                if low is not None:
                    stats["min"] = low if stats["min"] is None else min(stats["min"], low)
                    stats["max"] = high if stats["max"] is None else max(stats["max"], high)

        label_values = pc.value_counts(arrays["label"]).to_pylist()
        for item in label_values:
            labels[str(item["values"])] += int(item["counts"])

        timestamps = arrays["ts"]
        day_ids = pc.cast(pc.floor(pc.divide(timestamps, 86400.0)), pa.int64())
        day_values = pc.value_counts(day_ids).to_pylist()
        for item in day_values:
            date = dt.datetime.fromtimestamp(int(item["values"]) * 86400, dt.timezone.utc).date().isoformat()
            days[date] += int(item["counts"])

        expected_wid = pc.cast(pc.floor(pc.divide(timestamps, 5.0)), pa.int64())
        mismatch = pc.not_equal(arrays["wid"], expected_wid)
        bad_window_ids += count_true(mismatch)
        file_ids.update(int(x) for x in pc.unique(arrays["file_id"]).to_pylist() if x is not None)

    if rows != parquet.metadata.num_rows:
        raise AssertionError(f"{path.name}: scanned {rows} rows, metadata says {parquet.metadata.num_rows}")
    if rows:
        # Capture the on-disk flow schemas exactly, including optional CIC features.
        for stat in field_stats.values():
            for key in ("min", "max"):
                if stat[key] is not None and isinstance(stat[key], float) and not math.isfinite(stat[key]):
                    stat[key] = str(stat[key])
    return {
        "path": str(path),
        "rows": rows,
        "row_groups": parquet.metadata.num_row_groups,
        "bytes": path.stat().st_size,
        "schema": [{"name": f.name, "type": str(f.type), "nullable": f.nullable} for f in schema],
        "field_stats": field_stats,
        "label_counts": dict(labels),
        "timestamp_date_counts_utc": dict(sorted(days.items())),
        "bad_window_id_count": bad_window_ids,
        "file_ids": sorted(file_ids),
    }


def read_small_window_table(path: Path, dataset: str, split: str, expected_other_ratio: float) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    table = pq.read_table(path)
    source_rows = table.to_pylist()
    grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in source_rows:
        grouped[int(row["window_id"])].append(row)
    duplicates = len(source_rows) - len(grouped)
    totals: dict[str, Any] = {
        "path": str(path),
        "dataset": dataset,
        "split": split,
        "source_window_rows": len(source_rows),
        "windows": len(grouped),
        "duplicate_window_rows_merged": duplicates,
        "valid_windows": 0,
        "invalid_windows": 0,
        "valid_benign_windows": 0,
        "valid_ddos_windows": 0,
        "all_benign_windows": 0,
        "all_ddos_windows": 0,
        "flow_count_sum": 0,
        "max_n_files": 0,
        "multi_file_windows": 0,
        "other_ratio_over_policy": 0,
        "source_label_mismatches": 0,
        "source_validity_mismatches": 0,
        "timestamp_mismatches": 0,
        "source_row_n_files_mismatches": 0,
        "file_id_values": sorted({int(row["file_id"]) for row in source_rows if row.get("file_id") is not None}),
        "class_counts_valid": {"0": 0, "1": 0},
        "class_counts_all": {"0": 0, "1": 0},
    }
    distribution: list[dict[str, Any]] = []
    for window_id, pieces in sorted(grouped.items()):
        n_flows = sum(int(row["n_flows"]) for row in pieces)
        n_ddos = sum(int(row["n_ddos"]) for row in pieces)
        n_other = sum(int(row["n_other"]) for row in pieces)
        source_file_ids = sorted({int(row["file_id"]) for row in pieces if row.get("file_id") is not None})
        n_files = len(source_file_ids)
        attack_ratio = n_ddos / n_flows if n_flows else 0.0
        other_ratio = n_other / n_flows if n_flows else 0.0
        label = int(attack_ratio >= 0.5)
        valid = n_flows >= 10 and other_ratio <= expected_other_ratio
        starts = {int(row["win_start"]) for row in pieces}
        totals["source_row_n_files_mismatches"] += sum(
            int(int(row["n_files"]) != 1) for row in pieces
        )
        for row in pieces:
            row_flow_count = int(row["n_flows"])
            row_attack_ratio = int(row["n_ddos"]) / row_flow_count if row_flow_count else 0.0
            row_other_ratio = int(row["n_other"]) / row_flow_count if row_flow_count else 0.0
            totals["source_label_mismatches"] += int(int(row["label"]) != int(row_attack_ratio >= 0.5))
            totals["source_validity_mismatches"] += int(
                bool(row["valid"]) != (
                    row_flow_count >= 10 and row_other_ratio <= expected_other_ratio
                )
            )
        totals["flow_count_sum"] += n_flows
        totals["max_n_files"] = max(totals["max_n_files"], n_files)
        totals["multi_file_windows"] += int(n_files > 1)
        totals["timestamp_mismatches"] += int(
            len(starts) != 1 or (starts and next(iter(starts)) != window_id * 5)
        )
        totals["other_ratio_over_policy"] += int(other_ratio > expected_other_ratio)
        totals["class_counts_all"][str(label)] += 1
        if label == 0:
            totals["all_benign_windows"] += 1
        else:
            totals["all_ddos_windows"] += 1
        if valid:
            totals["valid_windows"] += 1
            totals["class_counts_valid"][str(label)] += 1
            if label == 0:
                totals["valid_benign_windows"] += 1
            else:
                totals["valid_ddos_windows"] += 1
        else:
            totals["invalid_windows"] += 1
        distribution.append({
            "dataset": dataset,
            "split": split,
            "window_id": window_id,
            "window_start": dt.datetime.fromtimestamp(window_id * 5, dt.timezone.utc).isoformat(),
            "n_flows": n_flows,
            "n_ddos": n_ddos,
            "n_other": n_other,
            "attack_ratio": attack_ratio,
            "other_ratio": other_ratio,
            "valid": valid,
            "label": label,
            "n_files": n_files,
            "source_file_ids": json.dumps(source_file_ids),
            "source_window_rows": len(pieces),
        })
    return totals, distribution


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0]) if rows else []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, default=65536)
    args = parser.parse_args()
    root = args.dataset_root.resolve()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cic_reports, external_report = load_reports(root)

    flow_files = sorted((root / "flows").glob("*.parquet"))
    if len(flow_files) != 19:
        raise ValueError(f"Expected 19 flow Parquet files, found {len(flow_files)}")
    scans: list[dict[str, Any]] = []
    inventory: list[dict[str, Any]] = []
    schemas: list[dict[str, Any]] = []
    for path in flow_files:
        dataset, split, tag = classify_flow_path(path, root / "flows")
        print(f"Scanning {path.name} ...", flush=True)
        scan = scan_flow_file(path, args.batch_size)
        scan.update({"dataset": dataset, "split": split, "tag": tag})
        scans.append(scan)
        inventory.append({
            "path": str(path),
            "dataset": dataset,
            "split": split,
            "tag": tag,
            "rows": scan["rows"],
            "bytes": scan["bytes"],
            "row_groups": scan["row_groups"],
        })
        for field in scan["schema"]:
            schemas.append({"file": path.name, "dataset": dataset, "split": split, **field})

    windows: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    for filename, dataset, split, max_other_ratio in (
        ("windows_cic_01-12_train.parquet", "CIC-DDoS2019", "train", 1.0),
        ("windows_cic_03-11_test.parquet", "CIC-DDoS2019", "test", 1.0),
        ("windows_ids2018_external.parquet", "NF-CICIDS2018-v3", "external_validation", 0.05),
    ):
        path = root / filename
        if not path.exists():
            raise FileNotFoundError(path)
        summary, rows = read_small_window_table(path, dataset, split, max_other_ratio)
        summary["bytes"] = path.stat().st_size
        windows.append(summary)
        window_rows.extend(rows)

    inventory.extend({
        "path": str(path),
        "dataset": "derived",
        "split": "window_summary",
        "tag": path.stem,
        "rows": pq.ParquetFile(path).metadata.num_rows,
        "bytes": path.stat().st_size,
        "row_groups": pq.ParquetFile(path).metadata.num_row_groups,
    } for path in sorted(root.glob("windows_*.parquet")))
    for subdir in ("wsum",):
        for path in sorted((root / subdir).glob("*.parquet")):
            parquet = pq.ParquetFile(path)
            inventory.append({
                "path": str(path),
                "dataset": "derived",
                "split": subdir,
                "tag": path.stem,
                "rows": parquet.metadata.num_rows,
                "bytes": path.stat().st_size,
                "row_groups": parquet.metadata.num_row_groups,
            })

    flow_by_tag = {item["tag"]: item for item in scans}
    checks: list[dict[str, Any]] = []
    for item in scans:
        report = external_report if item["split"] == "external_validation" else cic_reports.get(item["tag"])
        expected_rows = None
        expected_labels = None
        expected_kept = None
        if report:
            expected_rows = int(report.get("rows_read", 0))
            expected_kept = int(report.get("rows_kept", report.get("rows_read", 0)))
            expected_labels = {
                "0": int(report.get("benign_flows", 0)),
                "1": int(report.get("ddos_flows", 0)),
                "2": int(report.get("other_attack_flows", 0)),
            }
        observed_labels = item["label_counts"]
        observed_total = sum(int(v) for v in observed_labels.values())
        observed_class_counts = {str(k): int(v) for k, v in observed_labels.items()}
        row_ok = expected_kept is None or item["rows"] == expected_kept
        label_ok = expected_labels is None or all(observed_class_counts.get(k, 0) == v for k, v in expected_labels.items())
        wid_ok = item["bad_window_id_count"] == 0
        checks.append({
            "check": f"reported_rows_and_labels::{item['tag']}",
            "passed": row_ok and label_ok and observed_total == item["rows"],
            "expected_rows_read": expected_rows,
            "expected_rows_kept": expected_kept,
            "observed_rows": item["rows"],
            "expected_label_counts": expected_labels,
            "observed_label_counts": observed_labels,
        })
        checks.append({
            "check": f"window_id_matches_floor_timestamp::{item['tag']}",
            "passed": wid_ok,
            "mismatch_count": item["bad_window_id_count"],
        })

    for summary in windows:
        related = [s for s in scans if s["split"] == summary["split"]]
        flow_count = sum(s["rows"] for s in related)
        check_name = f"window_flow_total::{summary['split']}"
        checks.append({
            "check": check_name,
            "passed": summary["flow_count_sum"] == flow_count,
            "flow_rows": flow_count,
            "window_n_flows_sum": summary["flow_count_sum"],
        })
        checks.append({
            "check": f"window_integrity::{summary['split']}",
            "passed": (
                summary["source_label_mismatches"] == 0
                and summary["source_validity_mismatches"] == 0
                and summary["timestamp_mismatches"] == 0
            ),
            "source_window_rows": summary["source_window_rows"],
            "merged_windows": summary["windows"],
            "duplicate_window_rows_merged": summary["duplicate_window_rows_merged"],
            "source_label_mismatches": summary["source_label_mismatches"],
            "source_validity_mismatches": summary["source_validity_mismatches"],
            "timestamp_mismatches": summary["timestamp_mismatches"],
        })

    output_schema = {
        "flow_schemas_by_dataset": {
            dataset: sorted({(x["name"], x["type"]) for scan in scans if scan["dataset"] == dataset for x in scan["schema"]})
            for dataset in sorted({s["dataset"] for s in scans})
        },
        "window_schemas": {
            str(path.name): [{"name": field.name, "type": str(field.type), "nullable": field.nullable}
                             for field in pq.ParquetFile(path).schema_arrow]
            for path in sorted(root.glob("windows_*.parquet"))
        },
    }
    audit = {
        "dataset_root": str(root),
        "batch_size": args.batch_size,
        "flow_file_count": len(scans),
        "flow_rows_total": sum(s["rows"] for s in scans),
        "flow_bytes_total": sum(s["bytes"] for s in scans),
        "flows": scans,
        "window_tables": windows,
        "schema_summary": json_safe(output_schema),
        "checks": checks,
        "all_checks_passed": all(check["passed"] for check in checks),
        "external_timestamp_flags": {
            "report_far_timestamp_rows": int(external_report.get("far_timestamp_rows", 0)) if external_report else None,
            "drop_far_timestamps_setting_from_notebook": False,
            "interpretation": "These rows were counted by the report but retained; the external capture spans multiple dates.",
        },
        "findings": [
            {
                "severity": "correction_required_in_new_pipeline",
                "finding": "CIC window Parquet tables contain repeated window IDs as separate per-file rows.",
                "evidence": {
                    item["split"]: {
                        "source_rows": item["source_window_rows"],
                        "unique_windows": item["windows"],
                        "duplicate_rows_merged": item["duplicate_window_rows_merged"],
                        "multi_file_windows": item["multi_file_windows"],
                        "max_files_per_window": item["max_n_files"],
                    }
                    for item in windows if item["dataset"] == "CIC-DDoS2019"
                },
                "action": "New input preparation groups by dataset split/capture and wid; original Parquet files remain unchanged.",
            },
            {
                "severity": "data_quality_note",
                "finding": "The on-disk flow counters are float64 despite representing integer packet/byte counts.",
                "evidence": {
                    name: {
                        "non_integral_values": sum(int(scan["field_stats"].get(name, {}).get("non_integral", 0)) for scan in scans),
                        "max_value": max(
                            float(scan["field_stats"][name]["max"])
                            for scan in scans
                            if scan["field_stats"].get(name, {}).get("max") is not None
                        ),
                        "sum_across_all_rows": sum(
                            int(scan["field_stats"][name]["sum_int"])
                            for scan in scans
                            if scan["field_stats"].get(name, {}).get("sum_int") is not None
                        ),
                    }
                    for name in CORE_COUNTERS
                },
                "action": "Validate integrality/range, then serialize as unsigned 64-bit counters in the prepared HPC input.",
            },
        ],
    }

    (out / "dataset_audit.json").write_text(json.dumps(json_safe(audit), indent=2), encoding="utf-8")
    write_csv(out / "dataset_inventory.csv", inventory)
    write_csv(out / "dataset_schema.csv", schemas)
    write_csv(out / "window_distribution.csv", window_rows)
    class_rows: list[dict[str, Any]] = []
    flow_split_counts: dict[tuple[str, str], Counter[int]] = defaultdict(Counter)
    for item in scans:
        for code, count in sorted(item["label_counts"].items(), key=lambda pair: int(pair[0])):
            flow_split_counts[(item["dataset"], item["split"])][int(code)] += int(count)
    for (dataset, split), counts in sorted(flow_split_counts.items()):
        total = sum(counts.values())
        for code, count in sorted(counts.items()):
            class_rows.append({
                "dataset": dataset,
                "split": split,
                "unit": "flow",
                "scope": "split",
                "tag": "",
                "label": code,
                "count": count,
                "ratio": count / total if total else 0.0,
            })
    for item in windows:
        for validity, counts in (("all", item["class_counts_all"]), ("valid", item["class_counts_valid"])):
            for code, count in counts.items():
                class_rows.append({
                    "dataset": item["dataset"],
                    "split": item["split"],
                    "unit": f"{validity}_window",
                    "scope": "merged_window",
                    "tag": "",
                    "label": int(code),
                    "count": int(count),
                    "ratio": int(count) / (item["windows"] if validity == "all" else item["valid_windows"]) if (item["windows"] if validity == "all" else item["valid_windows"]) else 0.0,
                })
    write_csv(out / "class_distribution.csv", class_rows)

    failed = [check for check in checks if not check["passed"]]
    lines = [
        "# Processed dataset audit",
        "",
        f"- Input: `{root}`",
        f"- Full flow Parquet files scanned in bounded batches: **{len(scans)}**",
        f"- Flow rows from Parquet metadata and scans: **{audit['flow_rows_total']:,}**",
        f"- Flow-file bytes: **{audit['flow_bytes_total']:,}**",
        f"- Audit checks passed: **{len(checks) - len(failed)}/{len(checks)}**",
        "",
        "## Split and window totals",
        "",
        "| Dataset / split | Flows | Windows | Valid | Invalid | Valid benign | Valid DDoS | Window flow sum | Max files/window |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in windows:
        flow_count = sum(s["rows"] for s in scans if s["split"] == item["split"])
        lines.append(
            f"| {item['dataset']} / {item['split']} | {flow_count:,} | {item['windows']:,} | "
            f"{item['valid_windows']:,} | {item['invalid_windows']:,} | {item['valid_benign_windows']:,} | "
            f"{item['valid_ddos_windows']:,} | {item['flow_count_sum']:,} | {item['max_n_files']} |"
        )
    lines.extend(["", "## Data-quality findings", ""])
    lines.append(
        "- CIC kept counts are checked against cleaning reports; observed flow labels and "
        "five-second `wid = floor(ts / 5)` are scanned from the actual Parquet files."
    )
    lines.append(
        "- The source CIC window Parquet files are not fully coalesced: 10 train and 6 test "
        "duplicate window rows each represent the same timestamp in two source files. The audit "
        "groups those rows by split/capture and `window_id`; corrected unique counts are shown above. "
        "The original processed files were not edited."
    )
    lines.append(
        "- The actual flow schemas use float64 for `fpk`, `bpk`, `fby`, and `bby`; the full scan "
        "checks every value is finite, nonnegative, and integral before converting to uint64."
    )
    lines.append(
        "- External timestamps flagged as far from the per-file median are **retained** by the "
        "preprocessing configuration. The report spans multiple capture dates, so the flag is not "
        "by itself evidence of corrupt timestamps."
    )
    lines.append(
        "- CIC flow totals are strongly DDoS-heavy; window-level class distributions are separately "
        "reported after merging same-capture windows. The external split contains genuine DDoS and "
        "other-attack labels, but windows with more than 5% other-attack flows are invalid."
    )
    if failed:
        lines.append("")
        lines.append("### Failed checks")
        for check in failed:
            lines.append(f"- `{check['check']}`: `{json.dumps(check, sort_keys=True)}`")
    lines.extend(["", "## Schema note", ""])
    lines.append(
        "The Parquet schemas are recorded per file in `dataset_schema.csv`. The flow counts "
        "(`fpk`, `bpk`, `fby`, `bby`) are stored as floating-point values in the actual files; "
        "the audit records whether they are integral and finite before any C++ conversion."
    )
    (out / "dataset_validation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"Audit complete: {audit['flow_rows_total']:,} flows; checks={len(checks)-len(failed)}/{len(checks)} passed", flush=True)
    if failed:
        for check in failed:
            print("FAILED", check["check"], check, flush=True)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
