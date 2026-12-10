#!/usr/bin/env python3
"""Create a small, reference-backed input fixture for PARAM Rudra smoke tests."""

import argparse
import csv
import subprocess
import sys
from pathlib import Path


CAPTURES = ("01-12", "03-11")


def prepare_capture(input_dir, output_dir, capture, rows_per_capture, parts):
    source_files = sorted(
        path
        for path in (input_dir / capture).glob("*.csv")
        if not path.name.startswith(".~lock")
    )
    if not source_files:
        raise FileNotFoundError("No CSV input found under " + str(input_dir / capture))

    source_path = source_files[0]
    with source_path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError("CSV has no header: " + str(source_path)) from error

        base_rows, extra_rows = divmod(rows_per_capture, parts)
        limits = [base_rows + (index < extra_rows) for index in range(parts)]
        output_paths = [
            output_dir / capture / ("smoke_%02d.csv" % index)
            for index in range(parts)
        ]
        output_dir.joinpath(capture).mkdir(parents=True, exist_ok=True)
        outputs = [
            path.open("w", encoding="utf-8", newline="") for path in output_paths
        ]
        try:
            writers = [csv.writer(output) for output in outputs]
            for writer in writers:
                writer.writerow(header)

            written = [0] * parts
            current_part = 0
            for row in reader:
                while current_part < parts and written[current_part] >= limits[current_part]:
                    current_part += 1
                if current_part == parts:
                    break
                writers[current_part].writerow(row)
                written[current_part] += 1
            if written != limits:
                raise ValueError(
                    "%s has %d data rows; %d were requested"
                    % (source_path, sum(written), rows_per_capture)
                )
        finally:
            for output in outputs:
                output.close()


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Sample both capture folders, split each sample into CSVs, "
            "and generate an independent Python-reference output."
        )
    )
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--reference-builder", type=Path, required=True)
    parser.add_argument("--rows-per-capture", type=int, default=10000)
    parser.add_argument("--parts-per-capture", type=int, default=2)
    args = parser.parse_args()

    if args.rows_per_capture < args.parts_per_capture or args.parts_per_capture < 1:
        parser.error("--rows-per-capture must be >= --parts-per-capture >= 1")
    if not args.reference_builder.is_file():
        parser.error("Reference builder does not exist: " + str(args.reference_builder))
    if args.output_root.exists() and any(args.output_root.iterdir()):
        parser.error("Output directory must be empty: " + str(args.output_root))

    args.output_root.mkdir(parents=True, exist_ok=True)
    for capture in CAPTURES:
        prepare_capture(
            args.input_root,
            args.output_root,
            capture,
            args.rows_per_capture,
            args.parts_per_capture,
        )

    reference_path = args.output_root / "reference_graph_windows.csv"
    subprocess.run(
        [
            sys.executable,
            str(args.reference_builder),
            "--input",
            str(args.output_root),
            "--output",
            str(reference_path),
        ],
        check=True,
    )
    print("Smoke fixture created at " + str(args.output_root))
    print("Reference output: " + str(reference_path))


if __name__ == "__main__":
    main()
