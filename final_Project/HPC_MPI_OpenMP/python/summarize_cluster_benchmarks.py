#!/usr/bin/env python3
"""Summarize actual successful scaling runs and generate measured-only plots."""

from __future__ import annotations

import argparse
import csv
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def read_one(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 1:
        raise ValueError(f"Expected one data row in {path}, got {len(rows)}")
    return rows[0]


def load_runs(
    results_dir: Path,
    dataset_tag: str,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    measurements = []
    failures = []
    for run_path in sorted(results_dir.rglob("repetition_*.run.csv")):
        run = read_one(run_path)
        if run["dataset_tag"] != dataset_tag:
            continue
        if dataset_tag == "full" and run["physical_core_binding_confirmed"] != "YES":
            raise ValueError(f"Full-data run lacks physical-core binding confirmation: {run_path}")
        if int(run["exit_code"]) != 0:
            failures.append(run)
            continue
        metrics_path = run_path.with_suffix(".metrics.csv")
        if not metrics_path.exists():
            raise FileNotFoundError(f"Successful run has no metrics file: {metrics_path}")
        metric = read_one(metrics_path)
        output_name = run["output"].replace("\\", "/").rsplit("/", 1)[-1]
        output_path = metrics_path.parent / output_name
        if not output_path.exists():
            raise FileNotFoundError(f"Successful run has no output: {output_path}")
        rank_path = output_path.with_name(output_path.name + ".rank_workload.csv")
        rank_flow_imbalance = math.nan
        rank_window_imbalance = math.nan
        if rank_path.exists():
            with rank_path.open(newline="", encoding="utf-8") as handle:
                ranks = list(csv.DictReader(handle))
            for name, target in (
                ("eligible_flows", "flow"),
                ("eligible_windows", "window"),
            ):
                loads = [int(row[name]) for row in ranks]
                mean = statistics.mean(loads) if loads else 0
                imbalance = max(loads) / mean - 1.0 if mean else 0.0
                if target == "flow":
                    rank_flow_imbalance = imbalance
                else:
                    rank_window_imbalance = imbalance
        elif run["mode"] in ("mpi", "hybrid"):
            raise FileNotFoundError(f"MPI run is missing rank workload data: {rank_path}")
        measurements.append(
            {
                **run,
                **metric,
                "wrapper_wall_seconds": float(run["wrapper_wall_seconds"]),
                "rank_flow_imbalance": rank_flow_imbalance,
                "rank_window_imbalance": rank_window_imbalance,
                "metrics_path": str(metrics_path),
            }
        )
    if not measurements:
        raise ValueError(f"No successful measured runs found under {results_dir}")
    return measurements, failures


def summarize(
    measurements: list[dict[str, Any]],
    minimum_repetitions: int,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for row in measurements:
        grouped[
            (row["dataset_tag"], row["split"], row["mode"], int(row["allocated_cores"]))
        ].append(row)
    for key, rows in grouped.items():
        if len(rows) < minimum_repetitions:
            raise ValueError(
                f"Only {len(rows)} successful repetitions for {key}; "
                f"need at least {minimum_repetitions}"
            )

    baseline: dict[tuple[str, str], float] = {}
    for data_tag, split in {(key[0], key[1]) for key in grouped}:
        key = (data_tag, split, "sequential", 1)
        if key not in grouped:
            raise ValueError(f"Missing sequential one-core baseline for {data_tag}/{split}")
        baseline[(data_tag, split)] = statistics.median(
            float(row["total_wall_seconds"]) for row in grouped[key]
        )

    output = []
    for (data_tag, split, mode, cores), rows in sorted(grouped.items()):
        median_wall = statistics.median(float(row["total_wall_seconds"]) for row in rows)
        speedup = baseline[(data_tag, split)] / median_wall
        output.append(
            {
                "dataset_tag": data_tag,
                "split": split,
                "mode": mode,
                "physical_core_binding_confirmed": rows[0]["physical_core_binding_confirmed"],
                "allocated_cores": cores,
                "successful_repetitions": len(rows),
                "median_total_wall_seconds": median_wall,
                "stdev_total_wall_seconds": (
                    statistics.stdev(float(row["total_wall_seconds"]) for row in rows)
                    if len(rows) > 1 else 0.0
                ),
                "speedup_vs_sequential_1core": speedup,
                "parallel_efficiency": speedup / cores,
                "median_flows_per_second": statistics.median(
                    float(row["flows_per_second"]) for row in rows
                ),
                "median_windows_per_second": statistics.median(
                    float(row["windows_per_second"]) for row in rows
                ),
                "median_read_worker_seconds": statistics.median(
                    float(row["read_worker_seconds"]) for row in rows
                ),
                "median_graph_build_worker_seconds": statistics.median(
                    float(row["graph_build_worker_seconds"]) for row in rows
                ),
                "median_feature_worker_seconds": statistics.median(
                    float(row["feature_worker_seconds"]) for row in rows
                ),
                "median_processing_wall_seconds": statistics.median(
                    float(row["processing_wall_seconds"]) for row in rows
                ),
                "median_output_write_seconds": statistics.median(
                    float(row["output_write_seconds"]) for row in rows
                ),
                "median_mpi_communication_seconds": statistics.median(
                    float(row["mpi_communication_seconds"]) for row in rows
                ),
                "median_mpi_communication_fraction": statistics.median(
                    float(row["mpi_communication_seconds"])
                    / max(float(row["total_wall_seconds"]), 1e-12)
                    for row in rows
                ),
                "median_peak_rss_bytes": statistics.median(
                    int(row["peak_rss_bytes"]) for row in rows
                ),
                "median_wrapper_wall_seconds": statistics.median(
                    float(row["wrapper_wall_seconds"]) for row in rows
                ),
                "median_rank_flow_imbalance": statistics.median(
                    row["rank_flow_imbalance"] for row in rows
                    if not math.isnan(row["rank_flow_imbalance"])
                ) if any(not math.isnan(row["rank_flow_imbalance"]) for row in rows) else "",
                "median_rank_window_imbalance": statistics.median(
                    row["rank_window_imbalance"] for row in rows
                    if not math.isnan(row["rank_window_imbalance"])
                ) if any(not math.isnan(row["rank_window_imbalance"]) for row in rows) else "",
                "phase_measurement_scope": rows[0]["phase_measurement_scope"],
            }
        )
    return output


def save_plots(summary: list[dict[str, Any]], output_dir: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_dir.mkdir(parents=True, exist_ok=True)
    splits = ("train", "test", "external_validation")
    data_tags = sorted({str(row["dataset_tag"]) for row in summary})
    panels = [
        ("execution_time", "median_total_wall_seconds", "Median end-to-end time (s)", False),
        ("speedup", "speedup_vs_sequential_1core", "Speedup vs sequential one-core", False),
        ("efficiency", "parallel_efficiency", "Parallel efficiency", False),
        ("throughput", "median_flows_per_second", "Median throughput (flows/s)", False),
        ("mpi_communication", "median_mpi_communication_seconds", "MPI communication (s)", False),
        ("mpi_communication_fraction", "median_mpi_communication_fraction",
         "MPI communication / end-to-end wall", False),
        ("peak_memory", "median_peak_rss_bytes", "Median peak RSS (bytes)", False),
        ("strong_scaling", "median_total_wall_seconds", "Median time; ideal strong-scaling line (s)", True),
    ]
    for data_tag in data_tags:
        for plot_name, column, ylabel, include_ideal in panels:
            figure, axes = plt.subplots(1, 3, figsize=(15, 4.5), squeeze=False)
            for axis, split in zip(axes[0], splits):
                rows = [
                    row for row in summary
                    if row["dataset_tag"] == data_tag and row["split"] == split
                ]
                if not rows:
                    axis.set_visible(False)
                    continue
                modes = sorted({row["mode"] for row in rows})
                for mode in modes:
                    points = sorted(
                        (int(row["allocated_cores"]), float(row[column]))
                        for row in rows if row["mode"] == mode
                    )
                    if points:
                        axis.plot(
                            [point[0] for point in points],
                            [point[1] for point in points],
                            marker="o",
                            label=mode,
                        )
                if include_ideal:
                    baseline = next(
                        float(row["median_total_wall_seconds"])
                        for row in rows
                        if row["mode"] == "sequential" and int(row["allocated_cores"]) == 1
                    )
                    ideal_x = sorted({1, *[int(row["allocated_cores"]) for row in rows]})
                    axis.plot(
                        ideal_x,
                        [baseline / core for core in ideal_x],
                        linestyle="--",
                        color="black",
                        label="ideal",
                    )
                elif plot_name == "speedup":
                    ideal_x = sorted({1, *[int(row["allocated_cores"]) for row in rows]})
                    axis.plot(
                        ideal_x, ideal_x, linestyle="--", color="black", label="ideal"
                    )
                axis.set_title(split.replace("_", " "))
                axis.set_xlabel("Allocated CPU cores")
                axis.set_ylabel(ylabel)
                axis.set_xticks(sorted({int(row["allocated_cores"]) for row in rows}))
                axis.grid(alpha=0.25)
                if plot_name == "execution_time" or include_ideal:
                    axis.set_yscale("log")
                axis.legend(fontsize=8)
            figure.tight_layout()
            for extension in ("png", "pdf"):
                figure.savefig(output_dir / f"{data_tag}_{plot_name}.{extension}", dpi=170)
            plt.close(figure)

        figure, axes = plt.subplots(1, 3, figsize=(15, 4.5), squeeze=False)
        phase_columns = [
            ("median_read_worker_seconds", "read worker"),
            ("median_graph_build_worker_seconds", "graph-build worker"),
            ("median_feature_worker_seconds", "feature worker"),
            ("median_output_write_seconds", "output/write"),
        ]
        for axis, split in zip(axes[0], splits):
            rows = [
                row for row in summary
                if row["dataset_tag"] == data_tag and row["split"] == split
            ]
            if not rows:
                axis.set_visible(False)
                continue
            for mode in sorted({row["mode"] for row in rows}):
                mode_rows = sorted(
                    (int(row["allocated_cores"]), row)
                    for row in rows if row["mode"] == mode
                )
                for column, label in phase_columns:
                    axis.plot(
                        [cores for cores, _ in mode_rows],
                        [float(row[column]) for _, row in mode_rows],
                        marker="o",
                        label=f"{mode}: {label}",
                    )
            axis.set_title(split.replace("_", " "))
            axis.set_xlabel("Allocated CPU cores")
            axis.set_ylabel("Recorded phase seconds (see measurement scope)")
            axis.grid(alpha=0.25)
            axis.legend(fontsize=6, ncol=2)
        figure.tight_layout()
        for extension in ("png", "pdf"):
            figure.savefig(output_dir / f"{data_tag}_phase_times.{extension}", dpi=170)
        plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--minimum-repetitions", type=int, default=3)
    parser.add_argument("--dataset-tag", choices=("full", "synthetic", "real_smoke"), default="full")
    args = parser.parse_args()
    if args.minimum_repetitions < 1:
        parser.error("--minimum-repetitions must be positive")
    measurements, failures = load_runs(args.results_dir, args.dataset_tag)
    summary = summarize(measurements, args.minimum_repetitions)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = args.output_dir / "cluster_benchmark_summary.csv"
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    if failures:
        failure_path = args.output_dir / "failed_cluster_runs.csv"
        with failure_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(failures[0]))
            writer.writeheader()
            writer.writerows(failures)
    save_plots(summary, args.output_dir / "plots")
    print(
        f"PASS summarized {len(measurements)} successful measured repetitions "
        f"across {len(summary)} mode/split/core configurations; "
        f"{len(failures)} failed repetitions recorded"
    )


if __name__ == "__main__":
    main()
