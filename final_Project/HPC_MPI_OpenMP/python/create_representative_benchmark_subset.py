#!/usr/bin/env python3
"""Slice a deterministic, label-balanced workload from prepared train binaries."""

import argparse
import csv
import hashlib
import json
import struct
from pathlib import Path
from typing import Dict, List, Tuple


HEADER_FORMAT = "<8sIIQ8s"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
RECORD_SIZE = 48
ATTACK_FLOW_MIN = 30000
ATTACK_FLOW_MAX = 50000
WINDOWS_PER_LABEL = 10


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def evenly_spaced(rows: List[Dict[str, str]], count: int) -> List[Dict[str, str]]:
    if len(rows) < count:
        raise ValueError(f"Need {count} windows, found {len(rows)}")
    if count == 1:
        return [rows[len(rows) // 2]]
    return [rows[round(i * (len(rows) - 1) / (count - 1))] for i in range(count)]


def load_manifest(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Empty manifest: {path}")
        return reader.fieldnames, list(reader)


def create_subset(input_dir: Path, reference_path: Path, output_dir: Path) -> None:
    if output_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing output directory: {output_dir}")

    binary_path = input_dir / "train.flows.bin"
    manifest_path = input_dir / "train.windows.csv"
    fields, source_rows = load_manifest(manifest_path)
    valid_rows = [row for row in source_rows if row["valid"] == "1"]
    benign_rows = sorted(
        (row for row in valid_rows if row["label"] == "0"),
        key=lambda row: int(row["window_index"]),
    )
    attack_rows = sorted(
        (
            row for row in valid_rows
            if row["label"] == "1"
            and ATTACK_FLOW_MIN <= int(row["flow_count"]) <= ATTACK_FLOW_MAX
        ),
        key=lambda row: int(row["window_index"]),
    )
    selected = evenly_spaced(benign_rows, WINDOWS_PER_LABEL)
    selected.extend(evenly_spaced(attack_rows, WINDOWS_PER_LABEL))
    selected.sort(key=lambda row: int(row["window_index"]))

    with binary_path.open("rb") as source:
        header = source.read(HEADER_SIZE)
        if len(header) != HEADER_SIZE:
            raise ValueError("Truncated HPCFLOW1 header")
        magic, version, record_size, record_count, reserved = struct.unpack(
            HEADER_FORMAT, header
        )
        if magic != b"HPCFLOW1" or version != 1 or record_size != RECORD_SIZE:
            raise ValueError("Unsupported flow binary header")
        for row in selected:
            offset = int(row["flow_offset"])
            count = int(row["flow_count"])
            if count <= 0 or offset + count > record_count:
                raise ValueError(f"Invalid record range for {row['window_uid']}")

        output_dir.mkdir(parents=True)
        output_binary = output_dir / "train.flows.bin"
        total_flows = sum(int(row["flow_count"]) for row in selected)
        with output_binary.open("wb") as target:
            target.write(
                struct.pack(
                    HEADER_FORMAT,
                    magic,
                    version,
                    record_size,
                    total_flows,
                    reserved,
                )
            )
            output_manifest_rows = []
            new_offset = 0
            for row in selected:
                source.seek(HEADER_SIZE + int(row["flow_offset"]) * RECORD_SIZE)
                byte_count = int(row["flow_count"]) * RECORD_SIZE
                block = source.read(byte_count)
                if len(block) != byte_count:
                    raise ValueError(f"Truncated flow records for {row['window_uid']}")
                target.write(block)
                updated = dict(row)
                updated["flow_offset"] = str(new_offset)
                output_manifest_rows.append(updated)
                new_offset += int(row["flow_count"])

    output_manifest = output_dir / "train.windows.csv"
    with output_manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(output_manifest_rows)

    reference_fields, reference_rows = load_manifest(reference_path)
    reference_by_uid = {row["window_uid"]: row for row in reference_rows}
    try:
        output_reference_rows = [reference_by_uid[row["window_uid"]] for row in selected]
    except KeyError as error:
        raise ValueError(f"Sequential reference is missing {error.args[0]}") from error
    output_reference = output_dir / "train.features.csv"
    with output_reference.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=reference_fields, lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(output_reference_rows)

    labels = {label: sum(row["label"] == label for row in selected) for label in ("0", "1")}
    selection = {
        "selection_policy": (
            "10 valid benign windows evenly spaced across train; 10 valid attack "
            "windows evenly spaced among windows with 30000-50000 flows"
        ),
        "source_split": "train",
        "window_count": len(selected),
        "eligible_flows": total_flows,
        "label_window_counts": labels,
        "binary_bytes": output_binary.stat().st_size,
        "source_binary_bytes": binary_path.stat().st_size,
        "source_manifest_sha256": sha256(manifest_path),
        "source_reference_sha256": sha256(reference_path),
        "selected_windows": [
            {
                "window_index": int(row["window_index"]),
                "window_uid": row["window_uid"],
                "label": int(row["label"]),
                "flow_count": int(row["flow_count"]),
            }
            for row in selected
        ],
        "outputs": {
            path.name: {
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
            for path in (output_binary, output_manifest, output_reference)
        },
    }
    (output_dir / "selection.json").write_text(
        json.dumps(selection, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Created {output_dir}: windows={len(selected)} flows={total_flows} "
        f"labels={labels} binary_bytes={output_binary.stat().st_size}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    create_subset(args.input_dir, args.reference, args.output_dir)


if __name__ == "__main__":
    main()
