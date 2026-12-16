#!/usr/bin/env python3
"""Verify exact metadata/integer parity and tolerant floating-point parity between runs."""

import argparse
import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Tuple


METADATA = [
    "window_index", "window_uid", "dataset", "capture_id", "split", "window_start_epoch_s",
    "window_end_epoch_s", "window_start_utc", "window_end_utc", "valid", "label",
]
INTEGER_FEATURES = {
    "flow_count", "total_packets", "total_bytes", "max_packets", "max_bytes",
    "num_nodes", "num_edges", "unique_src", "unique_dst", "max_in_degree", "max_out_degree",
    "max_weighted_in_degree", "max_weighted_out_degree",
}


def load(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"{path} has no header")
        return reader.fieldnames, list(reader)


def compare(
    expected_path: Path,
    actual_path: Path,
    rel_tol: float,
    abs_tol: float,
    allow_subset: bool = False,
    manifest_path: Path = None,
) -> Dict[str, Any]:
    expected_names, expected_rows = load(expected_path)
    actual_names, actual_rows = load(actual_path)
    if expected_names != actual_names:
        raise AssertionError("Feature column order/schema differs")
    if not actual_rows:
        raise AssertionError("Actual feature output unexpectedly has no eligible windows")
    if allow_subset:
        expected_by_uid = {row["window_uid"]: row for row in expected_rows}
        if manifest_path is not None:
            _, manifest_rows = load(manifest_path)
            expected_valid = [row for row in manifest_rows if str(row.get("valid", "0")).strip() == "1"]
            if len(actual_rows) != len(expected_valid):
                raise AssertionError(
                    "Row count differs from valid manifest count: {} vs {}".format(
                        len(expected_valid), len(actual_rows)
                    )
                )
        matched_expected = []
        for row in actual_rows:
            uid = row["window_uid"]
            if uid not in expected_by_uid:
                raise AssertionError("Actual window_uid {} missing from reference".format(uid))
            matched_expected.append(expected_by_uid[uid])
        paired_rows = list(zip(matched_expected, actual_rows))
    else:
        if len(expected_rows) != len(actual_rows):
            raise AssertionError("Row count differs: {} vs {}".format(len(expected_rows), len(actual_rows)))
        if not expected_rows:
            raise AssertionError("Feature output unexpectedly has no eligible windows")
        paired_rows = list(zip(expected_rows, actual_rows))
    float_columns = [name for name in expected_names if name not in METADATA and name not in INTEGER_FEATURES]
    compared = 0
    max_error = 0.0
    for row_index, (left, right) in enumerate(paired_rows):
        for column in METADATA:
            if column == "window_index" and allow_subset:
                continue
            if left[column] != right[column]:
                raise AssertionError("Row {}: metadata mismatch in {}".format(row_index, column))
        for column in INTEGER_FEATURES:
            if int(left[column]) != int(right[column]):
                raise AssertionError("Row {}: integer mismatch in {}".format(row_index, column))
            compared += 1
        for column in float_columns:
            left_value, right_value = float(left[column]), float(right[column])
            if not math.isfinite(left_value) or not math.isfinite(right_value):
                raise AssertionError("Row {}: nonfinite value in {}".format(row_index, column))
            error = abs(left_value - right_value)
            max_error = max(max_error, error)
            if not math.isclose(left_value, right_value, rel_tol=rel_tol, abs_tol=abs_tol):
                raise AssertionError(
                    "Row {}: float mismatch in {}: {} vs {}".format(row_index, column, left_value, right_value)
                )
            compared += 1
    return {
        "expected": str(expected_path),
        "actual": str(actual_path),
        "rows": len(actual_rows),
        "subset_mode": allow_subset,
        "features_compared_per_row": compared,
        "max_abs_float_error": max_error,
        "relative_tolerance": rel_tol,
        "absolute_tolerance": abs_tol,
        "status": "PASS",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--actual", type=Path, required=True)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--allow-subset", action="store_true")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--rel-tol", type=float, default=1e-12)
    parser.add_argument("--abs-tol", type=float, default=1e-12)
    args = parser.parse_args()
    result = compare(
        args.expected,
        args.actual,
        args.rel_tol,
        args.abs_tol,
        allow_subset=args.allow_subset,
        manifest_path=args.manifest,
    )
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        "PASS rows={} features_per_row={} max_abs_float_error={}".format(
            result["rows"], result["features_compared_per_row"], result["max_abs_float_error"]
        )
    )


if __name__ == "__main__":
    main()
