#!/usr/bin/env python3
"""Compare every successful full-data cluster repetition to local sequential references."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

from compare_feature_outputs import compare


def read_one(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 1:
        raise ValueError(f"Expected one row in run metadata {path}, got {len(rows)}")
    return rows[0]


def validate_matrix(
    results_dir: Path,
    reference_dir: Path,
    core_counts: list[int],
    minimum_repetitions: int,
) -> dict[str, Any]:
    run_paths = sorted(results_dir.rglob("repetition_*.run.csv"))
    if not run_paths:
        raise FileNotFoundError(f"No per-run records found under {results_dir}")
    reports = []
    failures = []
    successful_configs: dict[tuple[str, str, int], int] = {}
    for run_path in run_paths:
        run = read_one(run_path)
        if run["dataset_tag"] != "full":
            continue
        if int(run["exit_code"]) != 0:
            failures.append(
                {
                    "run_metadata": str(run_path),
                    "job_id": run["job_id"],
                    "error": f"Slurm step exit code {run['exit_code']}",
                }
            )
            continue
        config = (run["split"], run["mode"], int(run["allocated_cores"]))
        successful_configs[config] = successful_configs.get(config, 0) + 1
        output_name = run["output"].replace("\\", "/").rsplit("/", 1)[-1]
        actual_path = run_path.parent / output_name
        expected_path = reference_dir / f"{run['split']}.features.csv"
        try:
            result = compare(expected_path, actual_path, rel_tol=1e-12, abs_tol=1e-12)
            result.update(
                {
                    "job_id": run["job_id"],
                    "dataset_tag": run["dataset_tag"],
                    "split": run["split"],
                    "mode": run["mode"],
                    "allocated_cores": int(run["allocated_cores"]),
                    "ranks": int(run["ranks"]),
                    "threads_per_rank": int(run["threads_per_rank"]),
                    "repetition": int(run["repetition"]),
                    "status": "PASS",
                }
            )
            reports.append(result)
        except (AssertionError, OSError, ValueError) as error:
            failures.append(
                {
                    "run_metadata": str(run_path),
                    "job_id": run["job_id"],
                    "split": run["split"],
                    "mode": run["mode"],
                    "repetition": run["repetition"],
                    "error": str(error),
                }
            )
    if not reports and not failures:
        raise ValueError("No full-data cluster runs were found to validate")
    expected_configs = {
        (split, mode, cores)
        for split in ("train", "test", "external_validation")
        for mode, counts in (
            ("sequential", (1,)),
            ("openmp", tuple(core_counts)),
            ("mpi", tuple(core_counts)),
            ("hybrid", tuple(cores for cores in core_counts if cores >= 4)),
        )
        for cores in counts
    }
    matrix_gaps = [
        {
            "split": split,
            "mode": mode,
            "allocated_cores": cores,
            "successful_repetitions": successful_configs.get((split, mode, cores), 0),
        }
        for split, mode, cores in sorted(expected_configs)
        if successful_configs.get((split, mode, cores), 0) < minimum_repetitions
    ]
    return {
        "status": "PASS" if not failures and not matrix_gaps else "FAIL",
        "reference_source": str(reference_dir),
        "successful_output_count": len(reports),
        "failed_output_count": len(failures),
        "matrix_gap_count": len(matrix_gaps),
        "outputs": reports,
        "failures": failures,
        "matrix_gaps": matrix_gaps,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--reference-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--core-counts", default="1,2,4,8")
    parser.add_argument("--minimum-repetitions", type=int, default=3)
    args = parser.parse_args()
    try:
        core_counts = sorted({int(value) for value in args.core_counts.split(",")})
    except ValueError as error:
        parser.error(f"--core-counts must be comma-separated positive integers: {error}")
    if not core_counts or min(core_counts) < 1:
        parser.error("--core-counts must contain positive integers")
    if args.minimum_repetitions < 1:
        parser.error("--minimum-repetitions must be positive")
    result = validate_matrix(
        args.results_dir, args.reference_dir, core_counts, args.minimum_repetitions
    )
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"{result['status']}: validated {result['successful_output_count']} full-data outputs; "
        f"failed_outputs={result['failed_output_count']}; "
        f"matrix_gaps={result['matrix_gap_count']}; report={args.report}"
    )
    if result["failures"] or result["matrix_gaps"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
