#!/usr/bin/env python3
"""Create a tiny deterministic end-to-end fixture for sequential/MPI parity tests."""

import argparse
import csv
import struct
from datetime import datetime, timezone
from pathlib import Path


HEADER_FORMAT = "<8sIIQ8s"
RECORD_FORMAT = "<IIQQQQd"
RECORD_SIZE = struct.calcsize(RECORD_FORMAT)

WINDOWS = [
    {
        "label": 0,
        "valid": 1,
        "flows": [
            (0x0A000001, 0x0A000002, 2, 1, 100, 20, 1.0),
            (0x0A000001, 0x0A000002, 4, 0, 200, 0, 2.0),
            (0x0A000002, 0x0A000001, 1, 3, 50, 75, 3.0),
        ],
    },
    {
        "label": 1,
        "valid": 1,
        "flows": [
            (0x0A000003, 0x0A000001, 10, 2, 1000, 200, 0.1),
            (0x0A000003, 0x0A000001, 12, 0, 1200, 0, 0.2),
            (0x0A000004, 0x0A000001, 8, 1, 800, 100, 0.3),
            (0x0A000003, 0x0A000004, 6, 3, 600, 300, 0.4),
            (0x0A000003, 0x0A000003, 5, 0, 500, 0, 0.5),
        ],
    },
    {
        "label": 0,
        "valid": 1,
        "flows": [
            (0x0A000005, 0x0A000006, 0, 0, 0, 0, 0.0),
            (0x0A000005, 0x0A000005, 7, 2, 700, 200, 1.5),
        ],
    },
    {
        "label": 1,
        "valid": 1,
        "flows": [
            (0x0A000007, 0x0A000008, 1, 8, 100, 800, 0.7),
            (0x0A000008, 0x0A000007, 2, 6, 200, 600, 0.8),
            (0x0A000007, 0x0A000009, 3, 0, 300, 0, 0.9),
            (0x0A000009, 0x0A000007, 4, 1, 400, 100, 1.0),
        ],
    },
    {"label": 0, "valid": 0, "flows": []},
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    binary_path = args.output_dir / "train.flows.bin"
    manifest_path = args.output_dir / "train.windows.csv"
    total_records = sum(len(window["flows"]) for window in WINDOWS)

    with binary_path.open("wb") as handle:
        handle.write(struct.pack(HEADER_FORMAT, b"HPCFLOW1", 1, RECORD_SIZE, total_records, bytes(8)))
        for window in WINDOWS:
            for record in window["flows"]:
                handle.write(struct.pack(RECORD_FORMAT, *record))

    fields = [
        "window_index", "window_uid", "dataset", "capture_id", "split", "window_id",
        "window_start_epoch_s", "window_end_epoch_s", "window_start_utc", "window_end_utc",
        "flow_offset", "flow_count", "valid", "label",
    ]
    base_epoch = 1_600_000_000
    offset = 0
    with manifest_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for index, window in enumerate(WINDOWS):
            start = base_epoch + index * 5
            start_utc = datetime.fromtimestamp(start, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            end_utc = datetime.fromtimestamp(start + 5, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            writer.writerow(
                {
                    "window_index": index,
                    "window_uid": f"synthetic:mpi-smoke:{start}",
                    "dataset": "synthetic",
                    "capture_id": "mpi-smoke",
                    "split": "train",
                    "window_id": start // 5,
                    "window_start_epoch_s": start,
                    "window_end_epoch_s": start + 5,
                    "window_start_utc": start_utc,
                    "window_end_utc": end_utc,
                    "flow_offset": offset,
                    "flow_count": len(window["flows"]),
                    "valid": window["valid"],
                    "label": window["label"],
                }
            )
            offset += len(window["flows"])

    print(
        f"Created {binary_path} and {manifest_path}: "
        f"{total_records} flows, {sum(w['valid'] for w in WINDOWS)} valid windows"
    )


if __name__ == "__main__":
    main()
