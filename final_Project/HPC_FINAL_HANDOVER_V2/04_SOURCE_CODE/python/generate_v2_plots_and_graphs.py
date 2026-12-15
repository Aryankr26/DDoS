#!/usr/bin/env python3
"""Generate representative graph exports across all splits, graph statistics, and local scaling plots."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pyarrow.csv as pacsv

from export_representative_graphs import export_one


GRAPH_STAT_COLS = [
    "flow_count",
    "num_nodes",
    "num_edges",
    "unique_src",
    "unique_dst",
    "avg_in_degree",
    "max_in_degree",
    "avg_out_degree",
    "max_out_degree",
    "graph_density",
    "source_entropy",
    "destination_entropy",
    "source_concentration",
    "destination_concentration",
    "max_weighted_in_degree",
    "max_weighted_out_degree",
    "src_dst_ratio",
]


def export_all_split_graphs(data_dir: Path, feature_dir: Path, out_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for split in ("train", "test", "external_validation"):
        split_dir = out_dir / split
        split_dir.mkdir(parents=True, exist_ok=True)
        for label in (0, 1):
            info = export_one(
                data_dir / f"{split}.flows.bin",
                data_dir / f"{split}.windows.csv",
                feature_dir / f"{split}.features.csv",
                split_dir,
                label,
                top_edges=40,
            )
            info["split"] = split
            info["dataset"] = "NF-CICIDS2018-v3" if split == "external_validation" else "CIC-DDoS2019"
            records.append(info)
    (out_dir / "representative_graphs_all_splits.json").write_text(
        json.dumps(records, indent=2), encoding="utf-8"
    )
    return records


def compute_graph_statistics(feature_dir: Path, stats_dir: Path) -> None:
    stats_dir.mkdir(parents=True, exist_ok=True)
    rows_out: list[dict[str, Any]] = []
    for split in ("train", "test", "external_validation"):
        table = pacsv.read_csv(feature_dir / f"{split}.features.csv")
        labels = table["label"].to_numpy()
        for label_val, label_name in ((0, "benign_or_non_ddos"), (1, "ddos"), (None, "all")):
            mask = np.ones(len(labels), dtype=bool) if label_val is None else (labels == label_val)
            count = int(mask.sum())
            for col in GRAPH_STAT_COLS:
                vals = table[col].to_numpy(zero_copy_only=False).astype(np.float64)[mask]
                rows_out.append({
                    "split": split,
                    "label_group": label_name,
                    "window_count": count,
                    "feature": col,
                    "mean": float(np.mean(vals)),
                    "std": float(np.std(vals)),
                    "min": float(np.min(vals)),
                    "p25": float(np.percentile(vals, 25)),
                    "median": float(np.median(vals)),
                    "p75": float(np.percentile(vals, 75)),
                    "p95": float(np.percentile(vals, 95)),
                    "max": float(np.max(vals)),
                })
    csv_path = stats_dir / "graph_feature_statistics_by_split_label.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows_out[0]))
        writer.writeheader()
        writer.writerows(rows_out)
    (stats_dir / "graph_feature_statistics_by_split_label.json").write_text(
        json.dumps(rows_out, indent=2), encoding="utf-8"
    )


def summarize_and_plot_local_scaling(bench_csv: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    plots_dir = out_dir / "performance_plots"
    plots_dir.mkdir(parents=True, exist_ok=True)

    with bench_csv.open(newline="", encoding="utf-8") as handle:
        raw_rows = list(csv.DictReader(handle))

    split_map = {"5482": "train", "4873": "test", "72170": "external_validation"}
    enriched: list[dict[str, Any]] = []
    for idx, row in enumerate(raw_rows):
        split = split_map[row["all_windows"]]
        enriched.append({
            "run_order": idx + 1,
            "environment": "local_windows_i5_11400_6c12t",
            "split": split,
            "mode": row["mode"],
            "ranks": int(row["ranks"]),
            "threads": int(row["threads"]),
            "total_cpus": int(row["ranks"]) * int(row["threads"]),
            "schedule": row["schedule"],
            "all_windows": int(row["all_windows"]),
            "valid_windows": int(row["valid_windows"]),
            "eligible_flows": int(row["eligible_flows"]),
            "read_worker_seconds": float(row["read_worker_seconds"]),
            "graph_build_worker_seconds": float(row["graph_build_worker_seconds"]),
            "feature_worker_seconds": float(row["feature_worker_seconds"]),
            "processing_wall_seconds": float(row["processing_wall_seconds"]),
            "output_write_seconds": float(row["output_write_seconds"]),
            "total_wall_seconds": float(row["total_wall_seconds"]),
            "flows_per_second": float(row["flows_per_second"]),
            "windows_per_second": float(row["windows_per_second"]),
            "peak_rss_bytes": int(row["peak_rss_bytes"]),
            "phase_measurement_scope": row["phase_measurement_scope"],
        })

    # Save enriched raw CSV
    raw_out = out_dir / "benchmark_results.csv"
    with raw_out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(enriched[0]))
        writer.writeheader()
        writer.writerows(enriched)

    grouped: dict[tuple[str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in enriched:
        grouped[(row["split"], row["mode"], row["total_cpus"])].append(row)

    baselines: dict[str, float] = {}
    kernel_baselines: dict[str, float] = {}
    for split in ("train", "test", "external_validation"):
        seq_rows = grouped[(split, "sequential", 1)]
        baselines[split] = statistics.median(r["total_wall_seconds"] for r in seq_rows)
        kernel_baselines[split] = statistics.median(r["processing_wall_seconds"] for r in seq_rows)

    summary_rows: list[dict[str, Any]] = []
    for (split, mode, cpus), rows in sorted(grouped.items(), key=lambda x: (("train", "test", "external_validation").index(x[0][0]), x[0][2], x[0][1])):
        walls = [r["total_wall_seconds"] for r in rows]
        procs = [r["processing_wall_seconds"] for r in rows]
        med_wall = statistics.median(walls)
        med_proc = statistics.median(procs)
        speedup = baselines[split] / med_wall
        kernel_speedup = kernel_baselines[split] / med_proc
        eff_pct = (speedup / cpus) * 100.0
        reduction_pct = (1.0 - med_wall / baselines[split]) * 100.0
        summary_rows.append({
            "environment": "local_windows_i5_11400_6c12t",
            "split": split,
            "mode": mode,
            "ranks": rows[0]["ranks"],
            "threads": rows[0]["threads"],
            "allocated_cpus": cpus,
            "repetitions": len(rows),
            "valid_windows": rows[0]["valid_windows"],
            "eligible_flows": rows[0]["eligible_flows"],
            "median_total_wall_s": med_wall,
            "min_total_wall_s": min(walls),
            "max_total_wall_s": max(walls),
            "stdev_total_wall_s": statistics.stdev(walls) if len(walls) > 1 else 0.0,
            "median_processing_wall_s": med_proc,
            "speedup_end_to_end": speedup,
            "speedup_kernel": kernel_speedup,
            "parallel_efficiency_pct": eff_pct,
            "runtime_reduction_pct": reduction_pct,
            "median_flows_per_s": statistics.median(r["flows_per_second"] for r in rows),
            "median_windows_per_s": statistics.median(r["windows_per_second"] for r in rows),
            "median_read_worker_s": statistics.median(r["read_worker_seconds"] for r in rows),
            "median_graph_build_worker_s": statistics.median(r["graph_build_worker_seconds"] for r in rows),
            "median_feature_worker_s": statistics.median(r["feature_worker_seconds"] for r in rows),
            "median_output_write_s": statistics.median(r["output_write_seconds"] for r in rows),
            "median_peak_rss_mib": statistics.median(r["peak_rss_bytes"] for r in rows) / (1024.0 * 1024.0),
        })

    sum_out = out_dir / "benchmark_summary.csv"
    with sum_out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)

    splits = ("train", "test", "external_validation")
    split_titles = {
        "train": "CIC Train (50.05M flows, 3,176 windows)",
        "test": "CIC Test (19.87M flows, 1,780 windows)",
        "external_validation": "External NF-CICIDS2018-v3 (16.69M flows, 57,344 windows)",
    }
    colors = {"train": "#1f77b4", "test": "#2ca02c", "external_validation": "#d62728"}

    # 1. Execution time vs threads (with min/max error bars)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), squeeze=False)
    for ax, split in zip(axes[0], splits):
        srows = [r for r in summary_rows if r["split"] == split]
        xs = [r["allocated_cpus"] for r in srows]
        ys = [r["median_total_wall_s"] for r in srows]
        yerr_low = [r["median_total_wall_s"] - r["min_total_wall_s"] for r in srows]
        yerr_high = [r["max_total_wall_s"] - r["median_total_wall_s"] for r in srows]
        ax.errorbar(xs, ys, yerr=[yerr_low, yerr_high], marker="o", capsize=4, color=colors[split], label="End-to-end wall (median, min-max)")
        ax.plot(xs, [r["median_processing_wall_s"] for r in srows], marker="s", linestyle="--", color="gray", label="Processing kernel wall")
        ax.set_title(split_titles[split], fontsize=9.5)
        ax.set_xlabel("Threads (1 = sequential, 2-8 = OpenMP)")
        ax.set_ylabel("Wall time (s)")
        ax.set_xticks(xs)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
    fig.suptitle("Local CPU Execution Time vs Threads (Intel Core i5-11400, 6C/12T, 3 reps)", fontsize=11, y=1.02)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_execution_time.{ext}", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # 2. Speedup vs threads (end-to-end and kernel)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), squeeze=False)
    for split in splits:
        srows = [r for r in summary_rows if r["split"] == split]
        xs = [r["allocated_cpus"] for r in srows]
        axes[0][0].plot(xs, [r["speedup_end_to_end"] for r in srows], marker="o", color=colors[split], label=split)
        axes[0][1].plot(xs, [r["speedup_kernel"] for r in srows], marker="o", color=colors[split], label=split)
    ideal_x = [1, 2, 4, 6, 8]
    for ax, title in ((axes[0][0], "End-to-End Speedup"), (axes[0][1], "Compute Kernel Speedup")):
        ax.plot(ideal_x, ideal_x, "k--", label="Ideal linear")
        ax.axvline(6, color="orange", linestyle=":", label="6 physical cores")
        ax.set_title(title)
        ax.set_xlabel("Threads")
        ax.set_ylabel("Speedup vs 1-thread sequential")
        ax.set_xticks(ideal_x)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
    fig.suptitle("Local OpenMP Speedup Across Dataset Splits (Intel Core i5-11400, 6C/12T)", fontsize=11, y=1.02)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_speedup.{ext}", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # 3. Parallel efficiency (%) vs threads
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for split in splits:
        srows = [r for r in summary_rows if r["split"] == split]
        ax.plot([r["allocated_cpus"] for r in srows], [r["parallel_efficiency_pct"] for r in srows], marker="o", color=colors[split], label=split)
    ax.axhline(100.0, color="black", linestyle="--", label="100% ideal")
    ax.axvline(6, color="orange", linestyle=":", label="6 physical cores")
    ax.set_title("Local OpenMP Parallel Efficiency (End-to-End)")
    ax.set_xlabel("Threads")
    ax.set_ylabel("Parallel efficiency (%)")
    ax.set_xticks(ideal_x)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8.5)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_parallel_efficiency.{ext}", dpi=180)
    plt.close(fig)

    # 4. Throughput (flows/s and windows/s) vs threads
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), squeeze=False)
    for split in splits:
        srows = [r for r in summary_rows if r["split"] == split]
        xs = [r["allocated_cpus"] for r in srows]
        axes[0][0].plot(xs, [r["median_flows_per_s"] / 1e6 for r in srows], marker="o", color=colors[split], label=split)
        axes[0][1].plot(xs, [r["median_windows_per_s"] for r in srows], marker="o", color=colors[split], label=split)
    axes[0][0].set_title("Flow Processing Throughput")
    axes[0][0].set_ylabel("Million flows / second")
    axes[0][1].set_title("Window Processing Throughput")
    axes[0][1].set_ylabel("Eligible windows / second")
    for ax in axes[0]:
        ax.set_xlabel("Threads")
        ax.set_xticks(ideal_x)
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8.5)
    fig.suptitle("Local Throughput Scaling by Split (Intel Core i5-11400, 6C/12T)", fontsize=11, y=1.02)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_throughput.{ext}", dpi=180, bbox_inches="tight")
    plt.close(fig)

    # 5. Peak memory usage (MiB) vs threads
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for split in splits:
        srows = [r for r in summary_rows if r["split"] == split]
        ax.plot([r["allocated_cpus"] for r in srows], [r["median_peak_rss_mib"] for r in srows], marker="o", color=colors[split], label=split)
    ax.set_title("Local Peak Working Set (RSS) vs Threads")
    ax.set_xlabel("Threads")
    ax.set_ylabel("Median peak RSS (MiB)")
    ax.set_xticks(ideal_x)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8.5)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_memory_usage.{ext}", dpi=180)
    plt.close(fig)

    # 6. Worker-summed phase breakdown (sequential 1 thread vs OpenMP 6 threads)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), squeeze=False)
    for ax, split in zip(axes[0], splits):
        srows = [r for r in summary_rows if r["split"] == split]
        xs = np.arange(len(srows))
        read_s = np.array([r["median_read_worker_s"] for r in srows])
        graph_s = np.array([r["median_graph_build_worker_s"] for r in srows])
        feat_s = np.array([r["median_feature_worker_s"] for r in srows])
        out_s = np.array([r["median_output_write_s"] for r in srows])
        ax.bar(xs, read_s, label="I/O read (worker sum)")
        ax.bar(xs, graph_s, bottom=read_s, label="Graph build (worker sum)")
        ax.bar(xs, feat_s, bottom=read_s + graph_s, label="Feature extraction (worker sum)")
        ax.bar(xs, out_s, bottom=read_s + graph_s + feat_s, label="CSV write (wall)")
        ax.plot(xs, [r["median_total_wall_s"] for r in srows], "ko-", label="Total elapsed wall")
        ax.set_xticks(xs, [f"{r['allocated_cpus']}T" for r in srows])
        ax.set_title(split.replace("_", " "))
        ax.set_xlabel("Thread configuration")
        ax.set_ylabel("Seconds")
        ax.grid(axis="y", alpha=0.25)
        ax.legend(fontsize=7.5)
    fig.suptitle("Phase Worker Time Sums vs Elapsed Wall Time (Note: worker sums scale with thread count)", fontsize=11, y=1.02)
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(plots_dir / f"local_phase_breakdown.{ext}", dpi=180, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--handover-dir", type=Path, required=True)
    args = parser.parse_args()

    proj = args.project_dir.resolve()
    handover = args.handover_dir.resolve()

    export_all_split_graphs(
        proj / "data_prepared",
        proj / "results_full",
        handover / "02_GRAPH_OUTPUTS" / "_raw_exports",
    )
    compute_graph_statistics(
        proj / "results_full",
        handover / "02_GRAPH_OUTPUTS" / "graph_statistics",
    )
    summarize_and_plot_local_scaling(
        proj / "results_local_scaling" / "local_scaling_benchmark_results.csv",
        handover / "03_HPC_BENCHMARKS",
    )
    print("Generated all split graphs, statistics, and local scaling plots successfully.")


if __name__ == "__main__":
    main()
