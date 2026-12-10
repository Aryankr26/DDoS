import argparse
import csv
import math
from pathlib import Path


FLOAT_COLUMNS = {
    "max_edge_flow_share",
    "max_edge_packet_share",
    "max_edge_byte_share",
    "max_destination_flow_share",
    "total_packets",
    "total_bytes",
    "mean_flow_duration",
}
EXPECTED_COLUMNS = [
    "capture",
    "window_start",
    "label",
    "flow_count",
    "source_ip_count",
    "destination_ip_count",
    "node_count",
    "directed_edge_count",
    "max_out_degree",
    "max_in_degree",
    "max_edge_flow_count",
    "max_edge_flow_share",
    "max_edge_packet_share",
    "max_edge_byte_share",
    "max_destination_flow_count",
    "max_destination_flow_share",
    "total_packets",
    "total_bytes",
    "mean_flow_duration",
]


def read_table(path):
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError("CSV is empty: " + str(path)) from error
        rows = list(reader)
    return header, rows


def validate(reference_path, candidate_path):
    reference_header, reference_rows = read_table(reference_path)
    candidate_header, candidate_rows = read_table(candidate_path)
    if reference_header != EXPECTED_COLUMNS:
        raise ValueError("Reference CSV does not have the expected 19-column schema")
    if candidate_header != reference_header:
        raise ValueError("Candidate column names/order differ from reference")
    if len(candidate_rows) != len(reference_rows):
        raise ValueError(
            "Window count differs: candidate=%d reference=%d"
            % (len(candidate_rows), len(reference_rows))
        )
    if not candidate_rows:
        raise ValueError("Candidate output is empty")

    max_abs_error = 0.0
    column_indexes = {
        column: index for index, column in enumerate(reference_header)
    }
    for row_index, (expected_row, actual_row) in enumerate(
        zip(reference_rows, candidate_rows), start=2
    ):
        if len(expected_row) != len(reference_header):
            raise ValueError("Reference row %d has an unexpected number of fields" % row_index)
        if len(actual_row) != len(candidate_header):
            raise ValueError("Candidate row %d has an unexpected number of fields" % row_index)
        for column, index in column_indexes.items():
            expected = expected_row[index]
            actual = actual_row[index]
            if column in FLOAT_COLUMNS:
                try:
                    expected_value = float(expected)
                    actual_value = float(actual)
                except ValueError as error:
                    raise ValueError(
                        "Non-numeric value in %s at row %d" % (column, row_index)
                    ) from error
                if not math.isfinite(actual_value):
                    raise ValueError("Candidate has non-finite values in " + column)
                if not math.isclose(
                    actual_value, expected_value, rel_tol=1e-12, abs_tol=1e-9
                ):
                    raise ValueError("Candidate numeric values differ in " + column)
                max_abs_error = max(
                    max_abs_error, abs(actual_value - expected_value)
                )
            elif actual != expected:
                if column in ("capture", "window_start"):
                    raise ValueError("Capture/window rows or output order differ")
                raise ValueError(
                    "Candidate values differ in %s at row %d"
                    % (column, row_index)
                )

    return {
        "reference": str(reference_path),
        "candidate": str(candidate_path),
        "windows": len(candidate_rows),
        "columns": len(candidate_header),
        "max_abs_float_error": max_abs_error,
        "status": "PASS",
    }


def main():
    parser = argparse.ArgumentParser(
        description="Compare graph-window output with the reference CSV."
    )
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    result = validate(args.reference, args.candidate)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("w", encoding="utf-8", newline="") as report:
            writer = csv.DictWriter(report, fieldnames=list(result))
            writer.writeheader()
            writer.writerow(result)
    print(
        "PASS: %d windows, %d columns; max_abs_float_error=%.3g"
        % (result["windows"], result["columns"], result["max_abs_float_error"])
    )


if __name__ == "__main__":
    main()
