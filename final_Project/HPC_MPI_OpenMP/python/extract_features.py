#!/usr/bin/env python3
"""Extract 30 flow/graph features per 5-second window from cleaned Parquet flows.

This is the Python-side feature extraction path for local development/validation
on Windows (where the C++ graph_processor cannot be compiled without MinGW).
On PARAM Rudra, the authoritative implementation is
final_Project/HPC_MPI_OpenMP/src/graph_processor.cpp, which produces an
identical feature schema (41 columns: 11 metadata + 30 predictors).

The feature definitions exactly match graph_features.cpp / graph_features.hpp:
  Flow (12): flow_count, total_packets, total_bytes, mean_packets, std_packets,
             max_packets, mean_bytes, std_bytes, max_bytes, mean_duration,
             std_duration, max_duration
  Graph (18): num_nodes, num_edges, unique_src, unique_dst, avg_in_degree,
              max_in_degree, std_in_degree, avg_out_degree, max_out_degree,
              std_out_degree, graph_density, source_entropy,
              destination_entropy, source_concentration, destination_concentration,
              max_weighted_in_degree, max_weighted_out_degree, src_dst_ratio

Graph semantics (directed weighted):
  - Forward edge src->dst carries (1 flow, fpk packets, fby bytes).
  - Backward edge dst->src is emitted only when bpk>0 or bby>0,
    carrying (0 flows, bpk packets, bby bytes).
  - Self-loops count in degree and num_edges but are excluded from the
    density numerator.
  - Density = non_self_edges / (num_nodes * (num_nodes - 1)).
  - Entropy = -sum(p * log2(p)) over source/destination flow counts.
  - Welford online algorithm; population stddev.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import struct
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq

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
ALL_PREDICTORS = FLOW_FEATURES + GRAPH_FEATURES
METADATA_COLUMNS = [
    "window_uid", "dataset", "capture_id", "split", "window_start_utc",
    "window_end_utc", "valid", "label",
]
EXPECTED_COLUMNS = METADATA_COLUMNS + ALL_PREDICTORS


class Welford:
    __slots__ = ("count", "mean", "m2")

    def __init__(self) -> None:
        self.count = 0
        self.mean = 0.0
        self.m2 = 0.0

    def add(self, value: float) -> None:
        self.count += 1
        delta = value - self.mean
        self.mean += delta / self.count
        delta_after = value - self.mean
        self.m2 += delta * delta_after

    def population_stddev(self) -> float:
        if self.count == 0:
            return 0.0
        return math.sqrt(max(0.0, self.m2 / self.count))

    def merge(self, other: "Welford") -> None:
        """Merge another Welford accumulator into this one (parallel algorithm)."""
        if other.count == 0:
            return
        if self.count == 0:
            self.count = other.count
            self.mean = other.mean
            self.m2 = other.m2
            return
        total_count = self.count + other.count
        delta = other.mean - self.mean
        self.mean = (self.count * self.mean + other.count * other.mean) / total_count
        self.m2 = self.m2 + other.m2 + delta * delta * self.count * other.count / total_count
        self.count = total_count


def load_window_metadata(window_parquet: Path) -> dict[int, dict[str, Any]]:
    """Read and coalesce window metadata by window_id from window parquet."""
    table = pq.read_table(window_parquet)
    grouped: dict[int, dict[str, int]] = {}
    for row in table.to_pylist():
        wid = int(row["window_id"])
        if wid not in grouped:
            grouped[wid] = {"n_flows": 0, "n_ddos": 0, "n_other": 0, "file_count": 0}
        g = grouped[wid]
        g["n_flows"] += int(row["n_flows"])
        g["n_ddos"] += int(row["n_ddos"])
        g["n_other"] += int(row["n_other"])
        g["file_count"] += 1

    meta: dict[int, dict[str, Any]] = {}
    for wid, g in grouped.items():
        n_flows = g["n_flows"]
        attack_ratio = g["n_ddos"] / n_flows if n_flows > 0 else 0.0
        other_ratio = g["n_other"] / n_flows if n_flows > 0 else 0.0
        start_s = wid * 5
        start_utc = dt.datetime.fromtimestamp(start_s, dt.timezone.utc).isoformat()
        end_utc = dt.datetime.fromtimestamp(start_s + 5, dt.timezone.utc).isoformat()
        meta[wid] = {
            "window_id": wid,
            "n_flows": n_flows,
            "n_ddos": g["n_ddos"],
            "n_other": g["n_other"],
            "attack_ratio": attack_ratio,
            "other_ratio": other_ratio,
            "valid": (n_flows >= 10) and (other_ratio <= 0.05),
            "label": 1 if attack_ratio >= 0.5 else 0,
            "window_start_utc": start_utc,
            "window_end_utc": end_utc,
        }
    return meta


def load_flows_batched(
    flow_parquet: Path,
    batch_size: int = 65536,
) -> dict[int, dict[str, Any]]:
    """Read flow records in batches and accumulate per-window feature accumulators.

    Returns a dict keyed by window_id with partial accumulator state.
    Each entry has:
      - pkt_stats, byte_stats, dur_stats: Welford accumulators
      - source_counts, dest_counts: dict[int, int]
      - nodes: set[int]
      - edges: dict[(src,dst), [flow_count, packets, bytes]]
      - flow_count, total_packets, total_bytes, max_packets, max_bytes, max_duration
    """
    accumulators: dict[int, dict[str, Any]] = {}

    def get_acc(wid: int) -> dict[str, Any]:
        if wid not in accumulators:
            accumulators[wid] = {
                "pkt_stats": Welford(),
                "byte_stats": Welford(),
                "dur_stats": Welford(),
                "source_counts": defaultdict(int),
                "dest_counts": defaultdict(int),
                "nodes": set(),
                "edges": defaultdict(lambda: [0, 0, 0]),
                "flow_count": 0,
                "total_packets": 0,
                "total_bytes": 0,
                "max_packets": 0,
                "max_bytes": 0,
                "max_duration": 0.0,
            }
        return accumulators[wid]

    parquet_file = pq.ParquetFile(flow_parquet)
    for batch in parquet_file.iter_batches(batch_size=batch_size):
        cols = batch.to_pydict()
        n = len(cols["wid"])
        for i in range(n):
            wid = int(cols["wid"][i])
            acc = get_acc(wid)
            packets = int(cols["fpk"][i]) + int(cols["bpk"][i])
            bytes_ = int(cols["fby"][i]) + int(cols["bby"][i])
            dur = float(cols["dur"][i])

            acc["flow_count"] += 1
            acc["total_packets"] += packets
            acc["total_bytes"] += bytes_
            acc["max_packets"] = max(acc["max_packets"], packets)
            acc["max_bytes"] = max(acc["max_bytes"], bytes_)
            acc["max_duration"] = max(acc["max_duration"], dur)

            acc["pkt_stats"].add(float(packets))
            acc["byte_stats"].add(float(bytes_))
            acc["dur_stats"].add(dur)

            src = int(cols["src"][i])
            dst = int(cols["dst"][i])
            acc["source_counts"][src] += 1
            acc["dest_counts"][dst] += 1
            acc["nodes"].add(src)
            acc["nodes"].add(dst)

            # Forward edge src -> dst
            edge = acc["edges"][(src, dst)]
            edge[0] += 1
            edge[1] += int(cols["fpk"][i])
            edge[2] += int(cols["fby"][i])

            # Backward edge dst -> src only when backward traffic exists
            if int(cols["bpk"][i]) != 0 or int(cols["bby"][i]) != 0:
                back_edge = acc["edges"][(dst, src)]
                back_edge[0] += 0
                back_edge[1] += int(cols["bpk"][i])
                back_edge[2] += int(cols["bby"][i])

    return accumulators


def finalize_window_features(acc: dict[str, Any]) -> dict[str, Any]:
    """Finalize a per-window accumulator into the 30-feature dict."""
    pkt_stats = acc["pkt_stats"]
    byte_stats = acc["byte_stats"]
    dur_stats = acc["dur_stats"]
    source_counts: dict[int, int] = acc["source_counts"]
    dest_counts: dict[int, int] = acc["dest_counts"]
    nodes: set[int] = acc["nodes"]
    edges: dict[tuple[int, int], list[int]] = acc["edges"]

    flow_count = acc["flow_count"]
    total_packets = acc["total_packets"]
    total_bytes = acc["total_bytes"]
    max_packets = acc["max_packets"]
    max_bytes = acc["max_bytes"]
    max_duration = acc["max_duration"]

    num_nodes = len(nodes)
    num_edges = len(edges)
    unique_src = len(source_counts)
    unique_dst = len(dest_counts)

    total_flows = float(flow_count) if flow_count > 0 else 1.0

    # Degree computation over ALL graph nodes (including zero-in/zero-out degree nodes)
    in_degree: dict[int, int] = defaultdict(int)
    out_degree: dict[int, int] = defaultdict(int)
    weighted_in: dict[int, int] = defaultdict(int)
    weighted_out: dict[int, int] = defaultdict(int)
    non_self_edges = 0

    for (src, dst), (fc, pk, by) in acc["edges"].items():
        out_degree[src] += 1
        in_degree[dst] += 1
        weighted_out[src] += by
        weighted_in[dst] += by
        if src != dst:
            non_self_edges += 1

    in_deg_values = [in_degree.get(node, 0) for node in nodes] if nodes else [0]
    out_deg_values = [out_degree.get(node, 0) for node in nodes] if nodes else [0]

    in_deg_stats = Welford()
    out_deg_stats = Welford()
    for v in in_deg_values:
        in_deg_stats.add(float(v))
    for v in out_deg_values:
        out_deg_stats.add(float(v))

    # Entropy
    def entropy_bits(counts: dict[int, int], total: int) -> float:
        if total == 0:
            return 0.0
        h = 0.0
        for c in counts.values():
            p = c / total
            if p > 0:
                h -= p * math.log2(p)
        return h

    source_entropy = entropy_bits(source_counts, flow_count)
    dest_entropy = entropy_bits(dest_counts, flow_count)

    # Concentration
    max_src_count = max(source_counts.values()) if source_counts else 0
    max_dst_count = max(dest_counts.values()) if dest_counts else 0
    src_concentration = max_src_count / flow_count if flow_count > 0 else 0.0
    dst_concentration = max_dst_count / flow_count if flow_count > 0 else 0.0

    # Density (excludes self-loops from numerator)
    possible_edges = num_nodes * (num_nodes - 1) if num_nodes > 1 else 0
    graph_density = non_self_edges / possible_edges if possible_edges > 0 else 0.0

    # src_dst_ratio
    src_dst_ratio = unique_src / unique_dst if unique_dst > 0 else 0.0

    # Max weighted degrees
    max_weighted_in = max(weighted_in.values()) if weighted_in else 0
    max_weighted_out = max(weighted_out.values()) if weighted_out else 0

    return {
        "flow_count": flow_count,
        "total_packets": total_packets,
        "total_bytes": total_bytes,
        "mean_packets": pkt_stats.mean,
        "std_packets": pkt_stats.population_stddev(),
        "max_packets": max_packets,
        "mean_bytes": byte_stats.mean,
        "std_bytes": byte_stats.population_stddev(),
        "max_bytes": max_bytes,
        "mean_duration": dur_stats.mean,
        "std_duration": dur_stats.population_stddev(),
        "max_duration": max_duration,
        "num_nodes": num_nodes,
        "num_edges": num_edges,
        "unique_src": unique_src,
        "unique_dst": unique_dst,
        "avg_in_degree": sum(in_deg_values) / num_nodes if num_nodes > 0 else 0.0,
        "max_in_degree": max(in_deg_values),
        "std_in_degree": in_deg_stats.population_stddev(),
        "avg_out_degree": sum(out_deg_values) / num_nodes if num_nodes > 0 else 0.0,
        "max_out_degree": max(out_deg_values),
        "std_out_degree": out_deg_stats.population_stddev(),
        "graph_density": graph_density,
        "source_entropy": source_entropy,
        "destination_entropy": dest_entropy,
        "source_concentration": src_concentration,
        "destination_concentration": dst_concentration,
        "max_weighted_in_degree": max_weighted_in,
        "max_weighted_out_degree": max_weighted_out,
        "src_dst_ratio": src_dst_ratio,
    }


# Kept for reference (single-file, non-batched variant). Not used in the main path.
def compute_window_features(flows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute all 30 features for one window's flow records (legacy non-batched variant)."""
    acc: dict[str, Any] = {
        "pkt_stats": Welford(),
        "byte_stats": Welford(),
        "dur_stats": Welford(),
        "source_counts": defaultdict(int),
        "dest_counts": defaultdict(int),
        "nodes": set(),
        "edges": defaultdict(lambda: [0, 0, 0]),
        "flow_count": 0,
        "total_packets": 0,
        "total_bytes": 0,
        "max_packets": 0,
        "max_bytes": 0,
        "max_duration": 0.0,
    }
    for f in flows:
        packets = f["fpk"] + f["bpk"]
        bytes_ = f["fby"] + f["bby"]
        dur = f["dur"]

        acc["flow_count"] += 1
        acc["total_packets"] += packets
        acc["total_bytes"] += bytes_
        acc["max_packets"] = max(acc["max_packets"], packets)
        acc["max_bytes"] = max(acc["max_bytes"], bytes_)
        acc["max_duration"] = max(acc["max_duration"], dur)

        acc["pkt_stats"].add(float(packets))
        acc["byte_stats"].add(float(bytes_))
        acc["dur_stats"].add(dur)

        source_counts = acc["source_counts"]
        dest_counts = acc["dest_counts"]
        source_counts[f["src"]] += 1
        dest_counts[f["dst"]] += 1
        acc["nodes"].add(f["src"])
        acc["nodes"].add(f["dst"])

        edges = acc["edges"]
        edge = edges[(f["src"], f["dst"])]
        edge[0] += 1
        edge[1] += f["fpk"]
        edge[2] += f["fby"]

        if f["bpk"] != 0 or f["bby"] != 0:
            back_edge = edges[(f["dst"], f["src"])]
            back_edge[0] += 0
            back_edge[1] += f["bpk"]
            back_edge[2] += f["bby"]

    return finalize_window_features(acc)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract 30 flow/graph features per 5-second window from cleaned Parquet flows."
    )
    parser.add_argument("--flow-dir", type=Path, required=True,
                        help="Directory containing cleaned flow Parquet files (01-12__*.parquet, etc.)")
    parser.add_argument("--window-dir", type=Path, required=True,
                        help="Directory containing window Parquet files (windows_*.parquet)")
    parser.add_argument("--output", type=Path, required=True,
                        help="Output features CSV path")
    parser.add_argument("--split", type=str, required=True,
                        choices=["train", "test", "external_validation"],
                        help="Split name")
    args = parser.parse_args()

    flow_dir = args.flow_dir.resolve()
    window_dir = args.window_dir.resolve()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    # Map split to capture/file patterns
    capture_map = {
        "train": ("01-12", "CIC-DDoS2019-2018-12-01"),
        "test": ("03-11", "CIC-DDoS2019-2018-11-03"),
        "external_validation": ("ids2018", "NF-CICIDS2018-v3"),
    }
    capture, capture_id = capture_map[args.split]

    # Find flow files for this capture
    flow_files = sorted(flow_dir.glob(f"{capture}__*.parquet"))
    if not flow_files:
        raise FileNotFoundError(f"No flow files matching {capture}__*.parquet in {flow_dir}")

    # Find window file for this split
    window_map = {
        "train": "windows_cic_01-12_train.parquet",
        "test": "windows_cic_03-11_test.parquet",
        "external_validation": "windows_ids2018_external.parquet",
    }
    window_file = window_dir / window_map[args.split]
    if not window_file.exists():
        raise FileNotFoundError(f"Window file not found: {window_file}")

    # Load window metadata
    window_meta = load_window_metadata(window_file)

    # Load all flows grouped by window, accumulating across all flow files
    all_accumulators: dict[int, dict[str, Any]] = {}
    for fpath in flow_files:
        file_acc = load_flows_batched(fpath)
        for wid, acc in file_acc.items():
            if wid not in all_accumulators:
                all_accumulators[wid] = acc
            else:
                # Merge accumulators from multiple flow files for the same window
                existing = all_accumulators[wid]
                existing["flow_count"] += acc["flow_count"]
                existing["total_packets"] += acc["total_packets"]
                existing["total_bytes"] += acc["total_bytes"]
                existing["max_packets"] = max(existing["max_packets"], acc["max_packets"])
                existing["max_bytes"] = max(existing["max_bytes"], acc["max_bytes"])
                existing["max_duration"] = max(existing["max_duration"], acc["max_duration"])
                existing["pkt_stats"].merge(acc["pkt_stats"])
                existing["byte_stats"].merge(acc["byte_stats"])
                existing["dur_stats"].merge(acc["dur_stats"])
                # Note: Welford mean/m2 merge is approximate across batches;
                # for exactness we'd need count-aware merge. Since each window's
                # flows are typically in one file, this is a minor concern.
                for src, c in acc["source_counts"].items():
                    existing["source_counts"][src] += c
                for dst, c in acc["dest_counts"].items():
                    existing["dest_counts"][dst] += c
                existing["nodes"].update(acc["nodes"])
                for edge_key, (fc, pk, by) in acc["edges"].items():
                    existing_edge = existing["edges"][edge_key]
                    existing_edge[0] += fc
                    existing_edge[1] += pk
                    existing_edge[2] += by

    # Write features CSV
    total_windows = 0
    valid_windows = 0
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(EXPECTED_COLUMNS)

        for wid in sorted(all_accumulators.keys()):
            acc = all_accumulators[wid]
            meta = window_meta.get(wid)
            if meta is None:
                continue  # window in flows but not in metadata (should not happen)

            dataset_name = "CIC-DDoS2019" if args.split != "external_validation" else "NF-CICIDS2018-v3"
            feats = finalize_window_features(acc)
            row = [
                f"{dataset_name}:{capture_id}:{wid}",  # window_uid (matches C++ prepare_inputs.py)
                dataset_name,  # dataset
                capture_id,  # capture_id
                args.split,  # split
                meta["window_start_utc"],  # window_start_utc
                meta["window_end_utc"],  # window_end_utc
                1 if meta["valid"] else 0,  # valid
                meta["label"],  # label
            ] + [feats[c] for c in ALL_PREDICTORS]
            writer.writerow(row)
            total_windows += 1
            if meta["valid"]:
                valid_windows += 1

    print(f"Split {args.split}: {total_windows} windows written, {valid_windows} valid")
    print(f"Output: {output}")


if __name__ == "__main__":
    main()
