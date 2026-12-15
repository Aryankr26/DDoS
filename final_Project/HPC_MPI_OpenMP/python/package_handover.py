#!/usr/bin/env python3
"""Assemble the ML handover package and a compressed archive from validated outputs."""

from __future__ import annotations

import argparse
import csv
import shutil
import zipfile
from pathlib import Path


def copy_file(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def plot_results(project: Path, handover: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    benchmarks = list(csv.DictReader((project / "results_full" / "benchmark_results.csv").open(
        newline="", encoding="utf-8"
    )))
    selected = {split: {} for split in ("train", "test", "external_validation")}
    split_by_windows = {"5482": "train", "4873": "test", "72170": "external_validation"}
    for row in benchmarks:
        split = split_by_windows.get(row["all_windows"])
        if split is not None:
            selected[split][row["mode"]] = float(row["total_wall_seconds"])
    if any(set(modes) != {"sequential", "openmp"} for modes in selected.values()):
        raise ValueError("Benchmark CSV must contain sequential and OpenMP rows for all three splits")

    splits = ["train", "test", "external_validation"]
    sequential = [selected[split]["sequential"] for split in splits]
    openmp = [selected[split]["openmp"] for split in splits]
    positions = list(range(len(splits)))
    width = 0.36
    figure, axis = plt.subplots(figsize=(8, 4.5))
    axis.bar([position - width / 2 for position in positions], sequential, width, label="Sequential")
    axis.bar([position + width / 2 for position in positions], openmp, width, label="OpenMP (4 threads)")
    axis.set_xticks(positions, ["CIC train", "CIC test", "External"])
    axis.set_ylabel("End-to-end wall time (seconds)")
    axis.set_title("Local full-data CPU runs (single observations)")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    target = handover / "03_HPC_BENCHMARKS" / "local_cpu_walltime.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(target, dpi=160)
    plt.close(figure)

    summary = list(csv.DictReader((handover / "01_ML_READY_DATA" / "dataset_summary.csv").open(
        newline="", encoding="utf-8"
    )))
    figure, axis = plt.subplots(figsize=(8, 4.5))
    x = list(range(len(summary)))
    axis.bar(x, [int(row["benign_windows_valid"]) for row in summary], label="Label 0")
    axis.bar(
        x,
        [int(row["ddos_windows_valid"]) for row in summary],
        bottom=[int(row["benign_windows_valid"]) for row in summary],
        label="Label 1 (DDoS)",
    )
    axis.set_xticks(x, ["CIC train", "CIC test", "External"])
    axis.set_ylabel("Eligible windows")
    axis.set_title("Valid window label counts")
    axis.legend()
    axis.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    target = handover / "05_VALIDATION_REPORTS" / "valid_window_labels.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(target, dpi=160)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--handover-dir", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    project = args.project_dir.resolve()
    handover = args.handover_dir.resolve()
    handover.mkdir(parents=True, exist_ok=True)

    copy_file(
        project / "README.md",
        handover / "06_DOCUMENTATION" / "HPC_PIPELINE_README.md",
    )
    for name in ("PROJECT_STATUS.md", "EXPERIMENT_LOG.md", "FEATURE_SPECIFICATION.md"):
        copy_file(project / "reports" / name, handover / "06_DOCUMENTATION" / name)
    copy_file(
        project / "reports" / "dataset_audit" / "dataset_validation_report.md",
        handover / "05_VALIDATION_REPORTS" / "dataset_validation_report.md",
    )
    copy_file(
        project / "reports" / "dataset_audit" / "dataset_audit.json",
        handover / "05_VALIDATION_REPORTS" / "dataset_audit.json",
    )
    copy_file(
        project / "data_prepared" / "input_preparation_report.json",
        handover / "05_VALIDATION_REPORTS" / "input_preparation_report.json",
    )
    copy_file(
        project / "results_full" / "independent_validation.json",
        handover / "05_VALIDATION_REPORTS" / "independent_validation.json",
    )
    copy_file(
        project / "results_full" / "benchmark_results.csv",
        handover / "03_HPC_BENCHMARKS" / "local_benchmark_results.csv",
    )

    for split in ("train", "test", "external_validation"):
        copy_file(
            project / "results_full" / f"{split}.features.csv",
            handover / "02_GRAPH_OUTPUTS" / f"{split}.features.csv",
        )
        copy_file(
            project / "results_full" / "openmp" / f"{split}.parity.json",
            handover / "03_HPC_BENCHMARKS" / f"{split}.openmp_parity.json",
        )
    source_files = [
        "Makefile",
        "requirements.txt",
        "src/graph_features.cpp",
        "src/graph_features.hpp",
        "src/graph_processor.cpp",
        "tests/test_graph_features.cpp",
        "scripts/build_local.ps1",
        "scripts/test_local.ps1",
        "scripts/compile_cluster.sh",
        "python/audit_dataset.py",
        "python/prepare_inputs.py",
        "python/validate_features.py",
        "python/compare_feature_outputs.py",
        "python/build_ml_handover.py",
        "python/package_handover.py",
        "slurm/run_seq.slurm",
        "slurm/run_openmp.slurm",
        "slurm/run_mpi.slurm",
        "slurm/run_hybrid.slurm",
    ]
    for relative in source_files:
        copy_file(
            project / Path(relative),
            handover / "04_SOURCE_CODE" / Path(relative),
        )

    plot_results(project, handover)

    archive = args.archive.resolve()
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as output:
        for path in sorted(handover.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(handover.parent))
    with zipfile.ZipFile(archive, "r") as check:
        corrupt = check.testzip()
        if corrupt is not None:
            raise RuntimeError(f"ZIP CRC check failed for {corrupt}")
        members = check.namelist()
    if not members:
        raise RuntimeError("Handover archive unexpectedly contains no files")
    print(f"Packaged {len(members)} files into {archive} ({archive.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
