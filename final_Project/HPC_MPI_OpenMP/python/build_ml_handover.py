#!/usr/bin/env python3
"""Split validated combined features into ML handover variants and write integrity summaries."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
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
METADATA = [
    "window_uid", "dataset", "capture_id", "split", "window_start_utc", "window_end_utc",
    "valid", "label",
]
INTEGER_FEATURES = {
    "flow_count", "total_packets", "total_bytes", "max_packets", "max_bytes",
    "num_nodes", "num_edges", "unique_src", "unique_dst", "max_in_degree", "max_out_degree",
    "max_weighted_in_degree", "max_weighted_out_degree",
}

DICTIONARY = [
    ("flow_count", "flow", "count of flow records in the window", "uint64", "flows",
     "Number of flow records assigned to this eligible window.", "No missing values; windows are nonempty.", "Compatible conceptually; input coverage differs."),
    ("total_packets", "flow", "sum_i(fpk_i + bpk_i)", "uint64", "packets",
     "Forward plus backward packets per record, summed within the window.", "Counters audited finite, nonnegative, integral.", "CIC forward/backward vs NF IN/OUT semantics may differ."),
    ("total_bytes", "flow", "sum_i(fby_i + bby_i)", "uint64", "bytes",
     "Forward plus backward bytes per record, summed within the window.", "Counters audited finite, nonnegative, integral.", "CIC packet-length counters vs NF byte counters require caution."),
    ("mean_packets", "flow", "mean_i(fpk_i + bpk_i)", "float64", "packets/flow",
     "Population mean total packets per flow.", "Zero for empty windows; empty windows are not emitted.", "CIC and NF direction fields differ."),
    ("std_packets", "flow", "population_std_i(fpk_i + bpk_i)", "float64", "packets/flow",
     "Population standard deviation of per-flow total packets.", "Welford population variance.", "CIC and NF direction fields differ."),
    ("max_packets", "flow", "max_i(fpk_i + bpk_i)", "uint64", "packets",
     "Maximum per-flow total packets.", "Zero only for an empty window.", "CIC and NF direction fields differ."),
    ("mean_bytes", "flow", "mean_i(fby_i + bby_i)", "float64", "bytes/flow",
     "Population mean total bytes per flow.", "Zero for empty windows; empty windows are not emitted.", "CIC and NF byte definitions differ."),
    ("std_bytes", "flow", "population_std_i(fby_i + bby_i)", "float64", "bytes/flow",
     "Population standard deviation of per-flow total bytes.", "Welford population variance.", "CIC and NF byte definitions differ."),
    ("max_bytes", "flow", "max_i(fby_i + bby_i)", "uint64", "bytes",
     "Maximum per-flow total bytes.", "Zero only for an empty window.", "CIC and NF byte definitions differ."),
    ("mean_duration", "flow", "mean_i(duration_i)", "float64", "seconds",
     "Population mean duration per flow; CIC microseconds and NF milliseconds were normalized to seconds upstream.", "Zero for empty windows; empty windows are not emitted.", "Units align; upstream duration-field semantics may vary."),
    ("std_duration", "flow", "population_std_i(duration_i)", "float64", "seconds",
     "Population standard deviation of flow duration.", "Welford population variance.", "Units align; upstream duration-field semantics may vary."),
    ("max_duration", "flow", "max_i(duration_i)", "float64", "seconds",
     "Maximum flow duration.", "Zero only for an empty window.", "Units align; upstream duration-field semantics may vary."),
    ("num_nodes", "graph", "number of unique src or dst IPv4 identities", "uint64", "nodes",
     "Distinct IPv4 identities in the window graph.", "No synthetic identities; source/destination fields were verified.", "Supported on both datasets."),
    ("num_edges", "graph", "number of unique directed edges", "uint64", "edges",
     "Unique directed edges after forward/backward traffic aggregation; includes self-loops.", "Zero for an empty graph.", "Supported on both datasets."),
    ("unique_src", "graph", "count(distinct flow.src)", "uint64", "nodes",
     "Unique source identities as represented by input flow records.", "No missing IP rows in audited input.", "Supported; exact flow-direction semantics differ by source format."),
    ("unique_dst", "graph", "count(distinct flow.dst)", "uint64", "nodes",
     "Unique destination identities as represented by input flow records.", "No missing IP rows in audited input.", "Supported; exact flow-direction semantics differ by source format."),
    ("avg_in_degree", "graph", "sum_v indegree(v) / num_nodes", "float64", "edges/node",
     "Mean distinct directed incoming edges, including zero-degree nodes and self-loops.", "Zero when no nodes.", "Supported on both datasets."),
    ("max_in_degree", "graph", "max_v indegree(v)", "uint64", "edges",
     "Maximum distinct directed incoming edges; self-loops count.", "Zero when no nodes.", "Supported on both datasets."),
    ("std_in_degree", "graph", "population_std_v(indegree(v))", "float64", "edges",
     "Population standard deviation of incoming degree over all graph nodes.", "Includes zero-degree nodes; self-loops count.", "Supported on both datasets."),
    ("avg_out_degree", "graph", "sum_v outdegree(v) / num_nodes", "float64", "edges/node",
     "Mean distinct directed outgoing edges, including zero-degree nodes and self-loops.", "Zero when no nodes.", "Supported on both datasets."),
    ("max_out_degree", "graph", "max_v outdegree(v)", "uint64", "edges",
     "Maximum distinct directed outgoing edges; self-loops count.", "Zero when no nodes.", "Supported on both datasets."),
    ("std_out_degree", "graph", "population_std_v(outdegree(v))", "float64", "edges",
     "Population standard deviation of outgoing degree over all graph nodes.", "Includes zero-degree nodes; self-loops count.", "Supported on both datasets."),
    ("graph_density", "graph", "unique_nonself_directed_edges / (N * (N - 1))", "float64", "ratio",
     "Directed simple-graph density; denominator excludes self-pairs.", "Zero for fewer than two nodes.", "Supported on both datasets."),
    ("source_entropy", "graph", "-sum_s p_s * log2(p_s)", "float64", "bits",
     "Base-2 Shannon entropy of the flow-record source distribution.", "Zero when no flows.", "Supported; depends on source flow orientation."),
    ("destination_entropy", "graph", "-sum_d p_d * log2(p_d)", "float64", "bits",
     "Base-2 Shannon entropy of the flow-record destination distribution.", "Zero when no flows.", "Supported; depends on destination flow orientation."),
    ("source_concentration", "graph", "max_s(source_flow_count_s) / flow_count", "float64", "ratio",
     "Largest share of flow records from one source identity.", "Zero when no flows.", "Supported; depends on source flow orientation."),
    ("destination_concentration", "graph", "max_d(destination_flow_count_d) / flow_count", "float64", "ratio",
     "Largest share of flow records to one destination identity.", "Zero when no flows.", "Supported; depends on destination flow orientation."),
    ("max_weighted_in_degree", "graph", "max_v sum_{u->v} edge_bytes(u,v)", "uint64", "bytes",
     "Maximum incoming byte-weighted degree; backward bytes contribute on the reverse edge.", "Zero when no traffic.", "Supported with CIC/NF byte-semantics caveat."),
    ("max_weighted_out_degree", "graph", "max_v sum_{v->u} edge_bytes(v,u)", "uint64", "bytes",
     "Maximum outgoing byte-weighted degree; backward bytes contribute on the reverse edge.", "Zero when no traffic.", "Supported with CIC/NF byte-semantics caveat."),
    ("src_dst_ratio", "graph", "unique_src / unique_dst", "float64", "ratio",
     "Ratio of unique flow sources to unique flow destinations.", "Zero when unique_dst is zero.", "Supported on both datasets."),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--feature-dir", type=Path, required=True)
    parser.add_argument("--manifest-dir", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--handover-dir", type=Path, required=True)
    args = parser.parse_args()
    handover = args.handover_dir.resolve()
    ready = handover / "01_ML_READY_DATA"
    ready.mkdir(parents=True, exist_ok=True)

    variants = {
        "flow": FLOW_FEATURES,
        "graph": GRAPH_FEATURES,
        "combined": FLOW_FEATURES + GRAPH_FEATURES,
    }
    columns_manifest = {
        "target_column": "label",
        "metadata_columns": METADATA,
        "metadata_not_for_X": ["window_uid", "dataset", "capture_id", "split", "window_start_utc",
                               "window_end_utc", "valid", "label"],
        "feature_columns": {name: columns for name, columns in variants.items()},
        "expected_feature_counts": {name: len(columns) for name, columns in variants.items()},
        "integer_features": sorted(INTEGER_FEATURES),
        "floating_features": sorted(set(FLOW_FEATURES + GRAPH_FEATURES) - INTEGER_FEATURES),
        "label_encoding": {"0": "benign/non-DDoS by the preprocessing window policy", "1": "DDoS"},
        "excluded_columns": [
            "raw IP addresses", "window ID", "file ID", "attack category", "attack counts",
            "attack ratio", "other-attack ratio", "invalidity reason",
        ],
    }
    (ready / "feature_columns.json").write_text(json.dumps(columns_manifest, indent=2), encoding="utf-8")

    split_manifest: dict[str, Any] = {
        "source_dataset_root": "D:/HPC/final_Project/DDoS_project_outputs/processed_full",
        "feature_generation": "C++ sequential/OpenMP/MPI/hybrid shared graph engine",
        "window_seconds": 5,
        "eligible_only": True,
        "splits": {},
        "external_compatibility": {
            "graph_features_supported": True,
            "flow_features_supported": True,
            "caveat": "NF IN/OUT packet and byte fields are not guaranteed to be semantically identical to CIC forward/backward counters.",
            "other_attack_policy": "External windows are valid only when non-DDoS attack share <= 5%.",
        },
    }
    summaries: list[dict[str, Any]] = []
    ranges: list[dict[str, Any]] = []
    checksums: list[dict[str, str]] = []
    for split in ("train", "test", "external_validation"):
        source = args.feature_dir / f"{split}.features.csv"
        if not source.exists():
            raise FileNotFoundError(source)
        table = pacsv.read_csv(source)
        names = table.column_names
        expected = [
            "window_index", "window_uid", "dataset", "capture_id", "split",
            "window_start_epoch_s", "window_end_epoch_s", "window_start_utc",
            "window_end_utc", "valid", "label", *FLOW_FEATURES, *GRAPH_FEATURES,
        ]
        if names != expected:
            raise ValueError(f"{split} schema mismatch: expected {expected}, found {names}")
        table = table.drop(["window_index"])
        table = table.set_column(
            table.schema.get_field_index("valid"), "valid", pc.cast(table["valid"], pa.bool_())
        )
        uids = table["window_uid"].to_pylist()
        if len(uids) != len(set(uids)):
            raise ValueError(f"{split}: duplicate window_uid in generated feature output")
        for column in FLOW_FEATURES + GRAPH_FEATURES:
            array = table[column]
            if array.null_count:
                raise ValueError(f"{split}.{column}: null feature values")
            if pa.types.is_floating(array.type):
                nonfinite = pc.sum(pc.cast(pc.invert(pc.is_finite(array)), pa.int64())).as_py() or 0
                if nonfinite:
                    raise ValueError(f"{split}.{column}: {nonfinite} non-finite features")
            if column in INTEGER_FEATURES and not pa.types.is_integer(array.type):
                raise TypeError(f"{split}.{column} should be integer-valued, got {array.type}")
            if column not in INTEGER_FEATURES and not pa.types.is_floating(array.type):
                raise TypeError(f"{split}.{column} should be floating-valued, got {array.type}")

        per_split_dir = ready / split
        per_split_dir.mkdir(parents=True, exist_ok=True)
        variant_uids: dict[str, list[str]] = {}
        for variant, feature_names in variants.items():
            columns = METADATA + feature_names
            variant_table = table.select(columns)
            variant_uids[variant] = variant_table["window_uid"].to_pylist()
            csv_path = per_split_dir / f"{variant}_features.csv"
            parquet_path = per_split_dir / f"{variant}_features.parquet"
            pacsv.write_csv(variant_table, csv_path)
            pq.write_table(variant_table, parquet_path, compression="zstd")
            for path in (csv_path, parquet_path):
                checksums.append({"path": str(path.relative_to(handover)), "sha256": sha256(path)})
            for feature in feature_names:
                values = variant_table[feature]
                bounds = pc.min_max(values).as_py()
                ranges.append({
                    "split": split,
                    "variant": variant,
                    "feature": feature,
                    "type": str(values.type),
                    "missing": values.null_count,
                    "min": bounds["min"],
                    "max": bounds["max"],
                })
        if any(value != variant_uids["combined"] for value in variant_uids.values()):
            raise AssertionError(f"{split}: feature variants do not share identical window IDs")

        with (args.manifest_dir / f"{split}.windows.csv").open(newline="", encoding="utf-8") as handle:
            manifest_rows = list(csv.DictReader(handle))
        valid_manifest = [row for row in manifest_rows if row["valid"] == "1"]
        if [row["window_uid"] for row in valid_manifest] != uids:
            raise AssertionError(f"{split}: ML feature IDs do not match valid manifest rows")
        all_windows = len(manifest_rows)
        invalid_windows = all_windows - len(valid_manifest)
        benign = sum(int(row["label"]) == 0 for row in valid_manifest)
        ddos = sum(int(row["label"]) == 1 for row in valid_manifest)
        all_flows = sum(int(row["flow_count"]) for row in manifest_rows)
        valid_flows = sum(int(row["flow_count"]) for row in valid_manifest)
        summaries.append({
            "dataset": table["dataset"][0].as_py() if table.num_rows else "",
            "split": split,
            "flows_all_windows": all_flows,
            "flows_in_valid_windows": valid_flows,
            "flows_excluded_invalid_windows": all_flows - valid_flows,
            "total_windows": all_windows,
            "valid_windows": len(valid_manifest),
            "invalid_windows": invalid_windows,
            "benign_windows_valid": benign,
            "ddos_windows_valid": ddos,
            "benign_ratio_valid": benign / len(valid_manifest) if valid_manifest else 0.0,
            "ddos_ratio_valid": ddos / len(valid_manifest) if valid_manifest else 0.0,
            "missing_feature_values": 0,
            "duplicate_window_uids": 0,
        })
        split_manifest["splits"][split] = {
            "total_windows": all_windows,
            "valid_windows": len(valid_manifest),
            "invalid_windows": invalid_windows,
            "output_rows": table.num_rows,
            "output_directory": str(per_split_dir.relative_to(handover)),
            "label_counts_valid": {"0": benign, "1": ddos},
        }

    summaries_path = ready / "dataset_summary.csv"
    with summaries_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
    ranges_path = ready / "feature_ranges.csv"
    with ranges_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(ranges[0]))
        writer.writeheader()
        writer.writerows(ranges)
    dictionary_path = ready / "feature_dictionary.csv"
    with dictionary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "feature_name", "category", "formula", "data_type", "unit", "interpretation",
            "missing_value_handling", "cross_dataset_compatibility",
        ])
        writer.writerows(DICTIONARY)

    checksums_path = ready / "dataset_checksums.sha256"
    with checksums_path.open("w", encoding="utf-8") as handle:
        for row in checksums:
            handle.write(f"{row['sha256']}  {row['path']}\n")
    (ready / "split_manifest.json").write_text(json.dumps(split_manifest, indent=2), encoding="utf-8")

    audit_json = json.loads((args.audit_dir / "dataset_audit.json").read_text(encoding="utf-8"))
    expected_splits = {row["split"]: row["windows"] for row in audit_json["window_tables"]}
    for row in summaries:
        if row["total_windows"] != expected_splits[row["split"]]:
            raise AssertionError(f"{row['split']}: prepared windows disagree with audited unique windows")
    print(f"ML handover variants written to {ready}")
    print(f"Rows: {[(row['split'], row['valid_windows']) for row in summaries]}")


if __name__ == "__main__":
    main()
