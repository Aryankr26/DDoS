#!/usr/bin/env python3
"""Compare C++ feature CSVs with an independent NetworkX reference implementation."""

from __future__ import annotations

import argparse
import csv
import math
import struct
from collections import Counter
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np


HEADER_FORMAT = "<8sIIQ8s"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
RECORD_DTYPE = np.dtype(
    [
        ("src", "<u4"),
        ("dst", "<u4"),
        ("fpk", "<u8"),
        ("bpk", "<u8"),
        ("fby", "<u8"),
        ("bby", "<u8"),
        ("duration_s", "<f8"),
    ],
    align=False,
)

FLOW_FEATURES = [
    "flow_count", "total_packets", "total_bytes", "mean_packets", "std_packets", "max_packets",
    "mean_bytes", "std_bytes", "max_bytes", "mean_duration", "std_duration", "max_duration",
]
GRAPH_FEATURES = [
    "num_nodes", "num_edges", "unique_src", "unique_dst", "avg_in_degree", "max_in_degree",
    "std_in_degree", "avg_out_degree", "max_out_degree", "std_out_degree", "graph_density",
    "source_entropy", "destination_entropy", "source_concentration", "destination_concentration",
    "max_weighted_in_degree", "max_weighted_out_degree", "src_dst_ratio",
]
INTEGER_FEATURES = {
    "flow_count", "total_packets", "total_bytes", "max_packets", "max_bytes",
    "num_nodes", "num_edges", "unique_src", "unique_dst", "max_in_degree", "max_out_degree",
    "max_weighted_in_degree", "max_weighted_out_degree",
}
METADATA = [
    "window_index", "window_uid", "dataset", "capture_id", "split", "window_start_epoch_s",
    "window_end_epoch_s", "window_start_utc", "window_end_utc", "valid", "label",
]


def entropy(counts: Counter[int]) -> float:
    total = sum(counts.values())
    if not total:
        return 0.0
    return -sum((count / total) * math.log2(count / total) for count in counts.values())


def reference_features(records: np.ndarray) -> dict[str, int | float]:
    graph = nx.DiGraph()
    sources: Counter[int] = Counter()
    destinations: Counter[int] = Counter()
    packet_values: list[int] = []
    byte_values: list[int] = []
    durations: list[float] = []
    packet_total = 0
    byte_total = 0

    for row in records:
        src, dst = int(row["src"]), int(row["dst"])
        fpk, bpk = int(row["fpk"]), int(row["bpk"])
        fby, bby = int(row["fby"]), int(row["bby"])
        sources[src] += 1
        destinations[dst] += 1
        packets, bytes_ = fpk + bpk, fby + bby
        packet_values.append(packets)
        byte_values.append(bytes_)
        durations.append(float(row["duration_s"]))
        packet_total += packets
        byte_total += bytes_

        edge = graph.get_edge_data(src, dst)
        if edge is None:
            graph.add_edge(src, dst, flow_count=1, packets=fpk, bytes=fby)
        else:
            edge["flow_count"] += 1
            edge["packets"] += fpk
            edge["bytes"] += fby
        if bpk or bby:
            edge = graph.get_edge_data(dst, src)
            if edge is None:
                graph.add_edge(dst, src, flow_count=0, packets=bpk, bytes=bby)
            else:
                edge["packets"] += bpk
                edge["bytes"] += bby

    count = len(records)
    if count == 0:
        return {name: 0 for name in FLOW_FEATURES + GRAPH_FEATURES}

    in_degrees = [graph.in_degree(node) for node in graph.nodes]
    out_degrees = [graph.out_degree(node) for node in graph.nodes]
    in_weighted = [
        sum(int(data["bytes"]) for _, _, data in graph.in_edges(node, data=True))
        for node in graph.nodes
    ]
    out_weighted = [
        sum(int(data["bytes"]) for _, _, data in graph.out_edges(node, data=True))
        for node in graph.nodes
    ]
    n_nodes = graph.number_of_nodes()
    non_loop_edges = sum(1 for src, dst in graph.edges if src != dst)
    density = non_loop_edges / (n_nodes * (n_nodes - 1)) if n_nodes > 1 else 0.0
    packet_mean = math.fsum(packet_values) / count
    byte_mean = math.fsum(byte_values) / count
    duration_mean = math.fsum(durations) / count
    return {
        "flow_count": count,
        "total_packets": packet_total,
        "total_bytes": byte_total,
        "mean_packets": packet_mean,
        "std_packets": math.sqrt(math.fsum((x - packet_mean) ** 2 for x in packet_values) / count),
        "max_packets": max(packet_values),
        "mean_bytes": byte_mean,
        "std_bytes": math.sqrt(math.fsum((x - byte_mean) ** 2 for x in byte_values) / count),
        "max_bytes": max(byte_values),
        "mean_duration": duration_mean,
        "std_duration": math.sqrt(math.fsum((x - duration_mean) ** 2 for x in durations) / count),
        "max_duration": max(durations),
        "num_nodes": n_nodes,
        "num_edges": graph.number_of_edges(),
        "unique_src": len(sources),
        "unique_dst": len(destinations),
        "avg_in_degree": math.fsum(in_degrees) / n_nodes,
        "max_in_degree": max(in_degrees),
        "std_in_degree": math.sqrt(
            math.fsum((x - math.fsum(in_degrees) / n_nodes) ** 2 for x in in_degrees) / n_nodes
        ),
        "avg_out_degree": math.fsum(out_degrees) / n_nodes,
        "max_out_degree": max(out_degrees),
        "std_out_degree": math.sqrt(
            math.fsum((x - math.fsum(out_degrees) / n_nodes) ** 2 for x in out_degrees) / n_nodes
        ),
        "graph_density": density,
        "source_entropy": entropy(sources),
        "destination_entropy": entropy(destinations),
        "source_concentration": max(sources.values()) / count,
        "destination_concentration": max(destinations.values()) / count,
        "max_weighted_in_degree": max(in_weighted),
        "max_weighted_out_degree": max(out_weighted),
        "src_dst_ratio": len(sources) / len(destinations) if destinations else 0.0,
    }


def read_binary(path: Path) -> tuple[np.memmap, int]:
    with path.open("rb") as handle:
        header = handle.read(HEADER_SIZE)
    magic, version, record_size, record_count, _ = struct.unpack(HEADER_FORMAT, header)
    if magic != b"HPCFLOW1" or version != 1 or record_size != RECORD_DTYPE.itemsize:
        raise ValueError(f"Unsupported flow binary: {path}")
    records = np.memmap(path, dtype=RECORD_DTYPE, mode="r", offset=HEADER_SIZE, shape=(record_count,))
    return records, record_count


def compare_file(
    input_path: Path,
    manifest_path: Path,
    feature_path: Path,
    sample_count: int | None,
) -> dict[str, Any]:
    records, record_count = read_binary(input_path)
    with manifest_path.open(newline="", encoding="utf-8") as handle:
        manifest = list(csv.DictReader(handle))
    with feature_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    valid_manifest = [row for row in manifest if row["valid"] == "1"]
    if len(rows) != len(valid_manifest):
        raise AssertionError(f"{feature_path.name}: output row count does not equal valid windows")
    if [row["window_uid"] for row in rows] != [row["window_uid"] for row in valid_manifest]:
        raise AssertionError(f"{feature_path.name}: window identifiers/order differ from manifest")
    expected_names = METADATA + FLOW_FEATURES + GRAPH_FEATURES
    if rows and list(rows[0]) != expected_names:
        raise AssertionError(f"{feature_path.name}: unexpected feature column schema")

    full_valid_count = len(rows)
    if sample_count is not None and sample_count < len(rows):
        if sample_count == 1:
            selected = [len(rows) // 2]
        else:
            selected = sorted({
                round(index * (len(rows) - 1) / (sample_count - 1))
                for index in range(sample_count)
            })
        rows = [rows[index] for index in selected]
        valid_manifest = [valid_manifest[index] for index in selected]

    comparisons = 0
    max_abs_error = 0.0
    for meta, actual in zip(valid_manifest, rows):
        offset, count = int(meta["flow_offset"]), int(meta["flow_count"])
        if offset + count > record_count:
            raise AssertionError(f"{meta['window_uid']}: manifest offset exceeds binary row count")
        expected = reference_features(records[offset : offset + count])
        for key in METADATA:
            value = str(meta[key])
            if key == "valid":
                value = "1"
            if actual[key] != value:
                raise AssertionError(f"{meta['window_uid']}: metadata mismatch in {key}")
        for name in FLOW_FEATURES + GRAPH_FEATURES:
            actual_value = float(actual[name])
            expected_value = expected[name]
            if not math.isfinite(actual_value):
                raise AssertionError(f"{meta['window_uid']}: nonfinite feature {name}")
            if name in INTEGER_FEATURES:
                if int(actual[name]) != int(expected_value):
                    raise AssertionError(f"{meta['window_uid']}: integer feature mismatch in {name}")
            else:
                error = abs(actual_value - float(expected_value))
                max_abs_error = max(max_abs_error, error)
                if not math.isclose(actual_value, float(expected_value), rel_tol=1e-11, abs_tol=1e-11):
                    raise AssertionError(
                        f"{meta['window_uid']}: {name} differs: C++={actual_value}, reference={expected_value}"
                    )
            comparisons += 1
    return {
        "input": str(input_path),
        "manifest": str(manifest_path),
        "features": str(feature_path),
        "all_windows": len(manifest),
        "valid_windows": full_valid_count,
        "reference_windows_checked": len(rows),
        "invalid_windows": len(manifest) - full_valid_count,
        "features_checked": comparisons,
        "max_abs_float_error": max_abs_error,
        "status": "PASS",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", default=["train", "test", "external_validation"])
    parser.add_argument("--sample-count", type=int)
    args = parser.parse_args()
    if args.sample_count is not None and args.sample_count < 1:
        parser.error("--sample-count must be positive")
    results = []
    for split in args.splits:
        result = compare_file(
            args.input_dir / f"{split}.flows.bin",
            args.input_dir / f"{split}.windows.csv",
            args.output_dir / f"{split}.features.csv",
            args.sample_count,
        )
        results.append(result)
        print(
            f"PASS {split}: {result['valid_windows']} eligible windows, "
            f"reference checked {result['reference_windows_checked']}, "
            f"{result['features_checked']} features, max_abs_float_error={result['max_abs_float_error']}"
        )
    report_path = args.output_dir / "independent_validation.json"
    report_path.write_text(__import__("json").dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
