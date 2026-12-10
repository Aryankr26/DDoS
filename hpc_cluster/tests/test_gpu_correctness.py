#!/usr/bin/env python3
"""Run CUDA output checks against the independent graph-window reference."""

import argparse
import csv
import math
import subprocess
import sys
import tempfile
from pathlib import Path


SOURCE_DIR = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SOURCE_DIR))

from graph_reference_validation import EXPECTED_COLUMNS, validate


def run_gpu(executable, input_dir, output, benchmark, chunk_size):
    command = [
        str(executable),
        "--input",
        str(input_dir),
        "--chunk-size",
        str(chunk_size),
        "--output",
        str(output),
        "--benchmark",
        str(benchmark),
    ]
    completed = subprocess.run(
        command,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    if completed.stdout:
        print(completed.stdout, end="")
    if completed.stderr:
        print(completed.stderr, end="", file=sys.stderr)
    if completed.returncode != 0:
        raise RuntimeError(
            "GPU executable failed with exit code %d" % completed.returncode
        )


def check_benchmark(path, chunk_size):
    with path.open("r", encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) != 1:
        raise AssertionError("Expected one benchmark row in " + str(path))
    row = rows[0]
    expected = {
        "mode": "gpu",
        "chunk_size": str(chunk_size),
        "flows": "20000",
        "windows": "84",
        "unique_edges": "528",
    }
    for column, value in expected.items():
        if row.get(column) != value:
            raise AssertionError(
                "%s mismatch: expected %s, got %s"
                % (column, value, row.get(column))
            )
    timed_columns = (
        "csv_read_parse_seconds",
        "cpu_preprocessing_seconds",
        "cuda_buffer_setup_seconds",
        "host_to_device_seconds",
        "cuda_kernel_seconds",
        "device_to_host_seconds",
        "graph_finalization_seconds",
        "total_seconds",
        "flows_per_second",
    )
    for column in timed_columns:
        try:
            value = float(row[column])
        except (KeyError, ValueError) as error:
            raise AssertionError("Invalid benchmark metric: " + column) from error
        if not math.isfinite(value) or value < 0:
            raise AssertionError("Benchmark metric must be finite and non-negative: " + column)
    if int(row.get("peak_gpu_memory_bytes", "0")) <= 0:
        raise AssertionError("Non-empty workload must report GPU buffer usage")


def check_empty_input(executable, work_dir):
    input_dir = work_dir / "empty_input"
    (input_dir / "01-12").mkdir(parents=True)
    (input_dir / "03-11").mkdir(parents=True)
    output = work_dir / "empty-output.csv"
    benchmark = work_dir / "empty-benchmark.csv"
    run_gpu(executable, input_dir, output, benchmark, 1024)

    with output.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.reader(source))
    if rows != [EXPECTED_COLUMNS]:
        raise AssertionError("Empty input did not produce only the 19-column header")
    check_empty_benchmark(benchmark)


def check_empty_benchmark(path):
    with path.open("r", encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source))
    if len(rows) != 1:
        raise AssertionError("Expected one empty-input benchmark row")
    row = rows[0]
    for column in ("flows", "windows", "unique_edges"):
        if row.get(column) != "0":
            raise AssertionError(
                "Empty input %s must be zero, got %s"
                % (column, row.get(column))
            )
    if int(row.get("peak_gpu_memory_bytes", "-1")) != 0:
        raise AssertionError("Empty input must not allocate GPU work buffers")


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Validate the CUDA executable against the independent "
            "20,000-flow smoke reference."
        )
    )
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument(
        "--work-dir",
        type=Path,
        help="Keep generated candidates here; the directory must be empty.",
    )
    args = parser.parse_args()

    if not args.executable.is_file():
        parser.error("GPU executable does not exist: " + str(args.executable))
    if not args.input.is_dir():
        parser.error("Input fixture does not exist: " + str(args.input))
    if not args.reference.is_file():
        parser.error("Reference CSV does not exist: " + str(args.reference))

    if args.work_dir:
        if args.work_dir.exists() and any(args.work_dir.iterdir()):
            parser.error("--work-dir must be empty: " + str(args.work_dir))
        args.work_dir.mkdir(parents=True, exist_ok=True)
        run_tests(args.executable, args.input, args.reference, args.work_dir)
    else:
        with tempfile.TemporaryDirectory(prefix="gpu-graph-correctness-") as temp:
            run_tests(
                args.executable,
                args.input,
                args.reference,
                Path(temp),
            )
    print("PASS: CUDA graph correctness checks completed")


def run_tests(executable, input_dir, reference, work_dir):
    for chunk_size in (997, 65536):
        output = work_dir / ("gpu-output-%d.csv" % chunk_size)
        benchmark = work_dir / ("gpu-benchmark-%d.csv" % chunk_size)
        run_gpu(executable, input_dir, output, benchmark, chunk_size)
        result = validate(reference, output)
        if result["windows"] != 84 or result["columns"] != 19:
            raise AssertionError(
                "Unexpected validated shape: %s windows, %s columns"
                % (result["windows"], result["columns"])
            )
        check_benchmark(benchmark, chunk_size)
        print(
            "PASS chunk_size=%d: %d windows, %d columns, "
            "max_abs_float_error=%.3g"
            % (
                chunk_size,
                result["windows"],
                result["columns"],
                result["max_abs_float_error"],
            )
        )
    check_empty_input(executable, work_dir)
    print("PASS empty input: header-only output and zero benchmark counts")


if __name__ == "__main__":
    main()
