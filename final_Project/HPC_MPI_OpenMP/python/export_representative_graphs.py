#!/usr/bin/env python3
"""Export anonymized weighted edges and plots for real benign/DDoS train windows."""

from __future__ import annotations

import argparse
import csv
import json
import math
import struct
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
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


def load_records(path: Path) -> tuple[np.memmap, int]:
    with path.open("rb") as handle:
        header = handle.read(HEADER_SIZE)
    if len(header) != HEADER_SIZE:
        raise ValueError(f"Truncated binary header: {path}")
    magic, version, record_size, record_count, _ = struct.unpack(HEADER_FORMAT, header)
    if magic != b"HPCFLOW1" or version != 1 or record_size != RECORD_DTYPE.itemsize:
        raise ValueError(f"Unsupported flow binary: {path}")
    return (
        np.memmap(path, dtype=RECORD_DTYPE, mode="r", offset=HEADER_SIZE, shape=(record_count,)),
        record_count,
    )


def pick_median_window(manifest_path: Path, label: int) -> dict[str, str]:
    with manifest_path.open(newline="", encoding="utf-8") as handle:
        candidates = [
            row for row in csv.DictReader(handle)
            if row["valid"] == "1" and int(row["label"]) == label
        ]
    if not candidates:
        raise ValueError(f"No valid windows for label {label} in {manifest_path}")
    candidates.sort(key=lambda row: (int(row["flow_count"]), int(row["window_index"])))
    return candidates[len(candidates) // 2]


def aggregate(records: np.ndarray) -> dict[tuple[int, int], list[int]]:
    edges: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0, 0])
    for row in records:
        src, dst = int(row["src"]), int(row["dst"])
        fpk, bpk = int(row["fpk"]), int(row["bpk"])
        fby, bby = int(row["fby"]), int(row["bby"])
        forward = edges[(src, dst)]
        forward[0] += 1
        forward[1] += fpk
        forward[2] += fby
        if bpk or bby:
            reverse = edges[(dst, src)]
            reverse[1] += bpk
            reverse[2] += bby
    return edges


def export_one(
    binary_path: Path,
    manifest_path: Path,
    features_path: Path,
    output_dir: Path,
    label: int,
    top_edges: int,
) -> dict[str, Any]:
    records, record_count = load_records(binary_path)
    meta = pick_median_window(manifest_path, label)
    offset, count = int(meta["flow_offset"]), int(meta["flow_count"])
    if offset + count > record_count:
        raise ValueError(f"{meta['window_uid']}: manifest range exceeds binary records")
    edges = aggregate(records[offset : offset + count])
    nodes = sorted({node for edge in edges for node in edge})
    anonymized = {node: f"n{index + 1:03d}" for index, node in enumerate(nodes)}

    with features_path.open(newline="", encoding="utf-8") as handle:
        feature_rows = {
            row["window_uid"]: row for row in csv.DictReader(handle)
        }
    feature = feature_rows.get(meta["window_uid"])
    if feature is None:
        raise ValueError(f"Validated feature output is missing {meta['window_uid']}")
    checks = {
        "flow_count": count,
        "num_nodes": len(nodes),
        "num_edges": len(edges),
        "total_packets": sum(values[1] for values in edges.values()),
        "total_bytes": sum(values[2] for values in edges.values()),
        "forward_record_counts": sum(values[0] for values in edges.values()),
    }
    for name in ("flow_count", "num_nodes", "num_edges", "total_packets", "total_bytes"):
        if int(feature[name]) != checks[name]:
            raise AssertionError(
                f"{meta['window_uid']}: exported edge check {name}={checks[name]}, "
                f"validated output={feature[name]}"
            )
    if checks["forward_record_counts"] != count:
        raise AssertionError(f"{meta['window_uid']}: directed edge flow counts do not reconcile")

    category = "benign" if label == 0 else "ddos"
    output_dir.mkdir(parents=True, exist_ok=True)
    edge_path = output_dir / f"{category}_weighted_edges.csv"
    rows = sorted(edges.items())
    with edge_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["source_node", "destination_node", "flow_count", "packets", "bytes"])
        for (src, dst), values in rows:
            writer.writerow([anonymized[src], anonymized[dst], *values])

    ranked = sorted(
        edges.items(),
        key=lambda item: (-item[1][2], -item[1][1], anonymized[item[0][0]], anonymized[item[0][1]]),
    )[:top_edges]
    graph = nx.DiGraph()
    for (src, dst), values in ranked:
        graph.add_edge(anonymized[src], anonymized[dst], bytes=values[2], packets=values[1])
    figure, axis = plt.subplots(figsize=(13, 9))
    if graph.number_of_edges():
        position = nx.spring_layout(graph, seed=29, weight=None, k=1.6, iterations=250, scale=2.0)
        max_bytes = max((data["bytes"] for _, _, data in graph.edges(data=True)), default=0)
        widths = [
            0.8 + 3.5 * math.log1p(data["bytes"]) / math.log1p(max_bytes)
            if max_bytes else 1.0
            for _, _, data in graph.edges(data=True)
        ]
        nx.draw_networkx_nodes(graph, position, node_size=430, node_color="#dce8f2", ax=axis)
        nx.draw_networkx_labels(graph, position, font_size=6, ax=axis)
        nx.draw_networkx_edges(
            graph, position, width=widths, edge_color="#b33b31" if label else "#386b8c",
            arrows=True, arrowsize=11, connectionstyle="arc3,rad=0.07", ax=axis,
        )
    axis.set_title(
        f"Real CIC-DDoS2019 train window: {category} | "
        f"{count:,} flows | top {len(ranked)} edges by bytes\n"
        "Nodes are anonymized; the CSV contains the complete directed edge list"
    )
    axis.axis("off")
    figure.tight_layout()
    figure.savefig(output_dir / f"{category}_graph.png", dpi=180)
    figure.savefig(output_dir / f"{category}_graph.pdf")
    plt.close(figure)

    return {
        "dataset": "CIC-DDoS2019",
        "split": "train",
        "label": label,
        "class": category,
        "window_index": int(meta["window_index"]),
        "window_uid": meta["window_uid"],
        "flow_count": count,
        "unique_nodes": len(nodes),
        "unique_directed_edges": len(edges),
        "weighted_edge_rows": len(rows),
        "visualized_top_edges_by_bytes": len(ranked),
        "edge_list": str(edge_path),
        "features_reconciled": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--feature-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--top-edges", type=int, default=40)
    args = parser.parse_args()
    if args.top_edges < 1:
        parser.error("--top-edges must be positive")

    results = []
    for label in (0, 1):
        results.append(
            export_one(
                args.input_dir / "train.flows.bin",
                args.input_dir / "train.windows.csv",
                args.feature_dir / "train.features.csv",
                args.output_dir,
                label,
                args.top_edges,
            )
        )
    report = args.output_dir / "representative_graphs.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"PASS exported real benign and DDoS train graphs: {report}")
    for result in results:
        print(
            f"{result['class']}: window={result['window_index']} flows={result['flow_count']} "
            f"nodes={result['unique_nodes']} edges={result['unique_directed_edges']}"
        )


if __name__ == "__main__":
    main()
