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


def compare(expected_path: Path, actual_path: Path, rel_tol: float, abs_tol: float) -> Dict[str, Any]:
    expected_names, expected_rows = load(expected_path)
    actual_names, actual_rows = load(actual_path)
    if expected_names != actual_names:
        raise AssertionError("Feature column order/schema differs")
    if len(expected_rows) != len(actual_rows):
        raise AssertionError(f"Row count differs: {len(expected_rows)} vs {len(actual_rows)}")
    if not expected_rows:
        raise AssertionError("Feature output unexpectedly has no eligible windows")
    float_columns = [name for name in expected_names if name not in METADATA and name not in INTEGER_FEATURES]
    compared = 0
    max_error = 0.0
    for row_index, (left, right) in enumerate(zip(expected_rows, actual_rows)):
        for column in METADATA:
            if left[column] != right[column]:
                raise AssertionError(f"Row {row_index}: metadata mismatch in {column}")
        for column in INTEGER_FEATURES:
            if int(left[column]) != int(right[column]):
                raise AssertionError(f"Row {row_index}: integer mismatch in {column}")
            compared += 1
        for column in float_columns:
            left_value, right_value = float(left[column]), float(right[column])
            if not math.isfinite(left_value) or not math.isfinite(right_value):
                raise AssertionError(f"Row {row_index}: nonfinite value in {column}")
            error = abs(left_value - right_value)
            max_error = max(max_error, error)
            if not math.isclose(left_value, right_value, rel_tol=rel_tol, abs_tol=abs_tol):
                raise AssertionError(f"Row {row_index}: float mismatch in {column}: {left_value} vs {right_value}")
            compared += 1
    return {
        "expected": str(expected_path),
        "actual": str(actual_path),
        "rows": len(expected_rows),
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
    parser.add_argument("--report", type=Path)
    parser.add_argument("--rel-tol", type=float, default=1e-12)
    parser.add_argument("--abs-tol", type=float, default=1e-12)
    args = parser.parse_args()
    result = compare(args.expected, args.actual, args.rel_tol, args.abs_tol)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"PASS rows={result['rows']} features_per_row={result['features_compared_per_row']} "
        f"max_abs_float_error={result['max_abs_float_error']}"
    )


if __name__ == "__main__":
    main()
