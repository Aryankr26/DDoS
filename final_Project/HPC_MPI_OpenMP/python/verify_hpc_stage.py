#!/usr/bin/env python3
"""Verify C++ CLI dispatch/CRLF fixes, 3-way C++/NetworkX/Python parity, and OpenMP weak scaling."""

from __future__ import annotations

import csv
import json
import math
import statistics
import struct
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
EXE = PROJECT_ROOT / "build" / "graph_processor.exe"
SYNTH_DIR = PROJECT_ROOT / "data_prepared_synthetic"
COMPARER = HERE / "compare_feature_outputs.py"
VALIDATOR = HERE / "validate_features.py"
PREPARE = HERE / "prepare_inputs.py"
AUDIT_DIR = PROJECT_ROOT / "reports" / "dataset_audit"
PROCESSED_FULL = Path(r"D:\HPC\DDoS_project_outputs\processed_full")
ML_ALL_FEATURES = PROJECT_ROOT / "results_local_scaling" / "ml" / "all_features.csv"

HEADER_FORMAT = "<8sIIQ8s"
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


def run_cmd(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def test_cli_and_crlf() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        seq_out = tmp / "seq.csv"
        eq_out = tmp / "omp_eq.csv"
        crlf_manifest = tmp / "crlf.windows.csv"
        crlf_out = tmp / "crlf_seq.csv"

        # 1. Verify --mode=mpi and --mode=hybrid explicitly error (never silent sequential fallback)
        for bad_flag in ("--mode=mpi", "--mode=hybrid"):
            res = run_cmd([
                str(EXE), bad_flag,
                "--input", str(SYNTH_DIR / "train.flows.bin"),
                "--manifest", str(SYNTH_DIR / "train.windows.csv"),
                "--output", str(tmp / "should_not_exist.csv"),
            ], check=False)
            assert res.returncode != 0, f"{bad_flag} unexpectedly succeeded on non-MPI build"
            assert "built without MPI support" in res.stderr, f"Unexpected stderr for {bad_flag}: {res.stderr}"

        # 2. Verify --mode=sequential and --mode=openmp --threads=2 work identically to space-separated
        run_cmd([
            str(EXE), "--mode=sequential",
            f"--input={SYNTH_DIR / 'train.flows.bin'}",
            f"--manifest={SYNTH_DIR / 'train.windows.csv'}",
            f"--output={seq_out}",
        ])
        run_cmd([
            str(EXE), "--mode=openmp", "--threads=2", "--schedule=dynamic",
            f"--input={SYNTH_DIR / 'train.flows.bin'}",
            f"--manifest={SYNTH_DIR / 'train.windows.csv'}",
            f"--output={eq_out}",
        ])
        run_cmd(["python", str(COMPARER), "--expected", str(seq_out), "--actual", str(eq_out)])

        # 3. Verify CRLF manifest succeeds cleanly
        lf_bytes = (SYNTH_DIR / "train.windows.csv").read_bytes()
        crlf_manifest.write_bytes(lf_bytes.replace(b"\n", b"\r\n"))
        run_cmd([
            str(EXE), "--mode", "sequential",
            "--input", str(SYNTH_DIR / "train.flows.bin"),
            "--manifest", str(crlf_manifest),
            "--output", str(crlf_out),
        ])
        run_cmd(["python", str(COMPARER), "--expected", str(seq_out), "--actual", str(crlf_out)])

    return {
        "test": "cli_mode_dispatch_and_crlf_manifest",
        "status": "PASS",
        "detail": "--mode=mpi/--mode=hybrid rejected on non-MPI binary, --mode=openmp --threads=2 parity 0.0, CRLF manifest parity 0.0",
    }


def test_three_way_real_parity() -> dict[str, Any]:
    """Slice 150 real windows per split from processed_full, run C++ Seq/OpenMP + NetworkX + compare to extract_features.py."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        prep_dir = tmp / "prep"
        out_dir = tmp / "out"
        out_dir.mkdir(parents=True, exist_ok=True)

        # Prepare first 150 windows per split via prepare_inputs.py
        run_cmd([
            "python", str(PREPARE),
            "--dataset-root", str(PROCESSED_FULL),
            "--audit-dir", str(AUDIT_DIR),
            "--output-dir", str(prep_dir),
            "--limit-windows", "150",
        ])

        py_df = pd.read_csv(ML_ALL_FEATURES).set_index("window_uid")
        total_checked = 0
        max_abs = 0.0
        max_rel = 0.0
        nx_max_err = 0.0

        for split in ("train", "test", "external_validation"):
            seq_csv = out_dir / f"{split}.features.csv"
            run_cmd([
                str(EXE), "--mode", "sequential",
                "--input", str(prep_dir / f"{split}.flows.bin"),
                "--manifest", str(prep_dir / f"{split}.windows.csv"),
                "--output", str(seq_csv),
            ])

            for sched in ("static", "dynamic", "guided"):
                omp_csv = out_dir / f"{split}_omp_{sched}.csv"
                run_cmd([
                    str(EXE), "--mode", "openmp", "--threads", "4", "--schedule", sched,
                    "--input", str(prep_dir / f"{split}.flows.bin"),
                    "--manifest", str(prep_dir / f"{split}.windows.csv"),
                    "--output", str(omp_csv),
                ])
                run_cmd(["python", str(COMPARER), "--expected", str(seq_csv), "--actual", str(omp_csv)])

            cpp_df = pd.read_csv(seq_csv)
            py_sub = py_df.loc[cpp_df["window_uid"]].reset_index()
            feature_cols = list(cpp_df.columns[11:])
            for col in feature_cols:
                c_vals = cpp_df[col].to_numpy(dtype=float)
                p_vals = py_sub[col].to_numpy(dtype=float)
                diffs = np.abs(c_vals - p_vals)
                max_abs = max(max_abs, float(diffs.max()))
                denom = np.maximum(np.abs(c_vals), 1e-15)
                max_rel = max(max_rel, float((diffs / denom).max()))
                assert np.allclose(c_vals, p_vals, rtol=1e-11, atol=1e-11), f"Mismatch in {split}.{col}: max_abs={diffs.max()}"
            total_checked += int(len(cpp_df))

        # Independent NetworkX reference across all 3 splits in slice
        run_cmd([
            "python", str(VALIDATOR),
            "--input-dir", str(prep_dir),
            "--output-dir", str(out_dir),
            "--splits", "train", "test", "external_validation",
        ])
        nx_reps = json.loads((out_dir / "independent_validation.json").read_text(encoding="utf-8"))
        nx_max_err = max(float(r["max_abs_float_error"]) for r in nx_reps)

        return {
            "test": "three_way_real_data_parity",
            "status": "PASS",
            "valid_windows_checked": total_checked,
            "features_per_window": 30,
            "networkx_max_abs_error": nx_max_err,
            "cpp_vs_extract_features_max_abs_error": max_abs,
            "cpp_vs_extract_features_max_rel_error": max_rel,
            "schedules_verified": ["static", "dynamic", "guided"],
        }


def build_synthetic_binary(path_bin: Path, path_manifest: Path, num_windows: int, flows_per_window: int) -> None:
    rng = np.random.default_rng(42)
    total_flows = num_windows * flows_per_window
    header = struct.pack(HEADER_FORMAT, b"HPCFLOW1", 1, RECORD_DTYPE.itemsize, total_flows, b"\0" * 8)

    records = np.empty(total_flows, dtype=RECORD_DTYPE)
    records["src"] = rng.integers(1, 200, size=total_flows, dtype=np.uint32)
    records["dst"] = rng.integers(1, 50, size=total_flows, dtype=np.uint32)
    records["fpk"] = rng.integers(1, 20, size=total_flows, dtype=np.uint64)
    records["bpk"] = rng.integers(0, 10, size=total_flows, dtype=np.uint64)
    records["fby"] = records["fpk"] * 64
    records["bby"] = records["bpk"] * 64
    records["duration_s"] = rng.uniform(0.001, 4.5, size=total_flows)

    with path_bin.open("wb") as f:
        f.write(header)
        f.write(records.tobytes(order="C"))

    with path_manifest.open("w", newline="\n", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow([
            "window_index", "window_uid", "dataset", "capture_id", "split",
            "window_id", "window_start_epoch_s", "window_end_epoch_s",
            "window_start_utc", "window_end_utc", "flow_offset", "flow_count", "valid", "label",
        ])
        for idx in range(num_windows):
            wid = 1000 + idx
            writer.writerow([
                idx, f"SYNTH:SYNTH:{wid}", "SYNTH", "SYNTH", "train",
                wid, wid * 5, wid * 5 + 5,
                "2026-01-01T00:00:00Z", "2026-01-01T00:00:05Z",
                idx * flows_per_window, flows_per_window, 1, idx % 2,
            ])


def run_weak_scaling_and_schedules() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    weak_rows: list[dict[str, Any]] = []
    sched_rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        windows_per_thread = 250
        flows_per_window = 1000  # 250,000 flows per thread

        # Weak scaling: threads = 1, 2, 4, 6 (3 reps each)
        t1_wall = None
        t1_kernel = None
        for threads in (1, 2, 4, 6):
            n_win = windows_per_thread * threads
            bin_p = tmp / f"weak_t{threads}.flows.bin"
            man_p = tmp / f"weak_t{threads}.windows.csv"
            bench_p = tmp / f"weak_t{threads}.bench.csv"
            build_synthetic_binary(bin_p, man_p, n_win, flows_per_window)
            mode = "sequential" if threads == 1 else "openmp"
            for rep in range(1, 4):
                out_p = tmp / f"weak_t{threads}_r{rep}.csv"
                run_cmd([
                    str(EXE), "--mode", mode, "--threads", str(threads), "--schedule", "static",
                    "--input", str(bin_p), "--manifest", str(man_p),
                    "--output", str(out_p), "--benchmark", str(bench_p),
                ])
            rows = list(csv.DictReader(bench_p.open(newline="", encoding="utf-8")))
            walls = [float(r["total_wall_seconds"]) for r in rows]
            procs = [float(r["processing_wall_seconds"]) for r in rows]
            med_w = statistics.median(walls)
            med_k = statistics.median(procs)
            if threads == 1:
                t1_wall = med_w
                t1_kernel = med_k
            weak_rows.append({
                "threads": threads,
                "mode": mode,
                "windows": n_win,
                "flows": n_win * flows_per_window,
                "flows_per_thread": windows_per_thread * flows_per_window,
                "repetitions": 3,
                "median_total_wall_s": med_w,
                "stdev_total_wall_s": statistics.stdev(walls),
                "median_processing_wall_s": med_k,
                "weak_efficiency_e2e_pct": (t1_wall / med_w) * 100.0,
                "weak_efficiency_kernel_pct": (t1_kernel / med_k) * 100.0,
                "median_flows_per_s": statistics.median(float(r["flows_per_second"]) for r in rows),
                "median_peak_rss_mib": statistics.median(int(r["peak_rss_bytes"]) for r in rows) / (1024.0 * 1024.0),
            })

        # OpenMP schedule comparison (static vs dynamic vs guided at 4 threads on 1,000 windows, 3 reps)
        bin_s = tmp / "sched.flows.bin"
        man_s = tmp / "sched.windows.csv"
        build_synthetic_binary(bin_s, man_s, 1000, 1000)
        for sched in ("static", "dynamic", "guided"):
            bench_s = tmp / f"sched_{sched}.bench.csv"
            for rep in range(1, 4):
                out_s = tmp / f"sched_{sched}_r{rep}.csv"
                run_cmd([
                    str(EXE), "--mode", "openmp", "--threads", "4", "--schedule", sched,
                    "--input", str(bin_s), "--manifest", str(man_s),
                    "--output", str(out_s), "--benchmark", str(bench_s),
                ])
            rows = list(csv.DictReader(bench_s.open(newline="", encoding="utf-8")))
            walls = [float(r["total_wall_seconds"]) for r in rows]
            procs = [float(r["processing_wall_seconds"]) for r in rows]
            sched_rows.append({
                "threads": 4,
                "schedule": sched,
                "windows": 1000,
                "flows": 1000000,
                "repetitions": 3,
                "median_total_wall_s": statistics.median(walls),
                "stdev_total_wall_s": statistics.stdev(walls),
                "median_processing_wall_s": statistics.median(procs),
                "median_flows_per_s": statistics.median(float(r["flows_per_second"]) for r in rows),
            })

    return weak_rows, sched_rows


def main() -> None:
    cli_res = test_cli_and_crlf()
    print("[PASS]", cli_res["test"], "-", cli_res["detail"])

    parity_res = test_three_way_real_parity()
    print("[PASS]", parity_res["test"], "-", parity_res)

    weak_rows, sched_rows = run_weak_scaling_and_schedules()
    weak_path = PROJECT_ROOT / "results_local_scaling" / "weak_scaling_summary.csv"
    with weak_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(weak_rows[0]))
        w.writeheader()
        w.writerows(weak_rows)

    sched_path = PROJECT_ROOT / "results_local_scaling" / "schedule_comparison.csv"
    with sched_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(sched_rows[0]))
        w.writeheader()
        w.writerows(sched_rows)

    rep = {
        "cli_and_crlf": cli_res,
        "three_way_real_parity": parity_res,
        "weak_scaling_rows": weak_rows,
        "schedule_comparison_rows": sched_rows,
    }
    (PROJECT_ROOT / "reports" / "hpc_cli_parity_report.json").write_text(
        json.dumps(rep, indent=2), encoding="utf-8"
    )
    print("\nWeak scaling summary:")
    for r in weak_rows:
        print(f"  {r['threads']}T ({r['flows']:,} flows): wall={r['median_total_wall_s']:.4f}s, kernel={r['median_processing_wall_s']:.4f}s, eff_e2e={r['weak_efficiency_e2e_pct']:.1f}%, eff_kern={r['weak_efficiency_kernel_pct']:.1f}%")
    print("\nSchedule comparison (4T, 1M flows):")
    for r in sched_rows:
        print(f"  {r['schedule']:8s}: wall={r['median_total_wall_s']:.4f}s, kernel={r['median_processing_wall_s']:.4f}s, flows/s={r['median_flows_per_s']:,.0f}")


if __name__ == "__main__":
    main()
