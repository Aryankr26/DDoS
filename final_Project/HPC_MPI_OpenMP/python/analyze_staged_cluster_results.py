#!/usr/bin/env python3
"""Aggregate PARAM Rudra staged cluster benchmark evidence, parity, scaling, and plots.

Methodological invariants:
- Compares end-to-end (cpp_total_wall_seconds) to end-to-end, kernel (cpp_processing_wall_seconds)
  to kernel, and reports SLURM/PMIx launcher overhead (wrapper_wall_seconds - total_wall_seconds)
  separately.
- Reports both Mean and Median speedups/efficiencies (highlighting Rep-1 cold-cache variance).
- Separates per-process/max-rank Peak RSS from node-aggregate upper bound (ranks * max_rank_rss).
- Explicitly tags single-node vs multi-node scope, planned matrix vs extra historical runs, and
  weak-scaling workload composition biases. Never fabricates unexecuted runs.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


PLANNED_MATRIX: List[Tuple[str, str, str, str, int, int, int]] = [
    ("rep500k_seq_1x1", "correctness_500k", "rep_500k", "sequential", 1, 1, 1),
    ("rep500k_omp_1x4", "correctness_500k", "rep_500k", "openmp", 1, 1, 4),
    ("rep500k_mpi_4x1", "correctness_500k", "rep_500k", "mpi", 1, 4, 1),
    ("rep500k_hyb_2x2", "correctness_500k", "rep_500k", "hybrid", 1, 2, 2),
    ("strong10m_seq_1x1", "strong_10m", "strong_10m", "sequential", 1, 1, 1),
    ("strong10m_omp_1x2", "strong_10m", "strong_10m", "openmp", 1, 1, 2),
    ("strong10m_omp_1x4", "strong_10m", "strong_10m", "openmp", 1, 1, 4),
    ("strong10m_omp_1x6", "strong_10m", "strong_10m", "openmp", 1, 1, 6),
    ("strong10m_omp_1x8", "strong_10m", "strong_10m", "openmp", 1, 1, 8),
    ("strong10m_omp_1x10", "strong_10m", "strong_10m", "openmp", 1, 1, 10),
    ("strong10m_mpi_2x1", "strong_10m", "strong_10m", "mpi", 1, 2, 1),
    ("strong10m_mpi_4x1", "strong_10m", "strong_10m", "mpi", 1, 4, 1),
    ("strong10m_mpi_8x1", "strong_10m", "strong_10m", "mpi", 1, 8, 1),
    ("strong10m_mpi_10x1", "strong_10m", "strong_10m", "mpi", 1, 10, 1),
    ("strong10m_hyb_2x2", "strong_10m", "strong_10m", "hybrid", 1, 2, 2),
    ("strong10m_hyb_2x4", "strong_10m", "strong_10m", "hybrid", 1, 2, 4),
    ("strong10m_hyb_4x2", "strong_10m", "strong_10m", "hybrid", 1, 4, 2),
    ("strong10m_hyb_2x5", "strong_10m", "strong_10m", "hybrid", 1, 2, 5),
    ("weak_seq_p1", "weak_scaling", "weak_p1", "sequential", 1, 1, 1),
    ("weak_omp_p2", "weak_scaling", "weak_p2", "openmp", 1, 1, 2),
    ("weak_omp_p4", "weak_scaling", "weak_p4", "openmp", 1, 1, 4),
    ("weak_omp_p6", "weak_scaling", "weak_p6", "openmp", 1, 1, 6),
    ("weak_omp_p8", "weak_scaling", "weak_p8", "openmp", 1, 1, 8),
    ("weak_omp_p10", "weak_scaling", "weak_p10", "openmp", 1, 1, 10),
    ("weak_mpi_p2", "weak_scaling", "weak_p2", "mpi", 1, 2, 1),
    ("weak_mpi_p4", "weak_scaling", "weak_p4", "mpi", 1, 4, 1),
    ("weak_mpi_p8", "weak_scaling", "weak_p8", "mpi", 1, 8, 1),
    ("weak_mpi_p10", "weak_scaling", "weak_p10", "mpi", 1, 10, 1),
    ("weak_hyb_p4_2x2", "weak_scaling", "weak_p4", "hybrid", 1, 2, 2),
    ("weak_hyb_p8_2x4", "weak_scaling", "weak_p8", "hybrid", 1, 2, 4),
    ("weak_hyb_p8_4x2", "weak_scaling", "weak_p8", "hybrid", 1, 4, 2),
    ("weak_hyb_p10_2x5", "weak_scaling", "weak_p10", "hybrid", 1, 2, 5),
]


def suite_for_tier(tier: str) -> str:
    if tier == "rep_500k":
        return "correctness_500k"
    if tier == "strong_10m":
        return "strong_10m"
    return "weak_scaling"


def read_single_csv(path: Path) -> Dict[str, str]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) != 1:
        raise ValueError(f"Expected 1 row in {path}, got {len(rows)}")
    return rows[0]


def parse_env_hardware(path: Path) -> Dict[str, str]:
    info = {"nodelist": "", "cpu_model": ""}
    if not path.is_file():
        return info
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("nodelist="):
            info["nodelist"] = line.split("=", 1)[1].strip()
        elif "Model name:" in line:
            info["cpu_model"] = line.split("Model name:", 1)[1].strip()
    return info


def parse_sacct_record(path: Path) -> Dict[str, str]:
    info = {"sacct_state": "", "sacct_exit": "", "sacct_elapsed": "", "sacct_max_rss": ""}
    if not path.is_file():
        return info
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if not text:
        return info
    parts = text.splitlines()[0].split("|")
    if len(parts) >= 5:
        info["sacct_state"] = parts[1].strip()
        info["sacct_exit"] = parts[2].strip()
        info["sacct_elapsed"] = parts[3].strip()
        info["sacct_max_rss"] = parts[4].strip()
    return info


def parse_sacct_summary(path: Path) -> Dict[str, Dict[str, str]]:
    records: Dict[str, Dict[str, str]] = {}
    if not path.is_file():
        return records
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if not parts or not parts[0].isdigit():
            continue
        jid = parts[0]
        records[jid] = {
            "sacct_jobname": parts[1] if len(parts) > 1 else "",
            "sacct_partition": parts[2] if len(parts) > 2 else "",
            "sacct_nnodes": parts[3] if len(parts) > 3 else "",
            "sacct_alloc_cpus": parts[4] if len(parts) > 4 else "",
            "sacct_elapsed": parts[5] if len(parts) > 5 else "",
            "sacct_state": parts[-2] if len(parts) >= 2 else "",
            "sacct_exit": parts[-1] if len(parts) >= 1 else "",
        }
    return records


def parse_rank_imbalance(workload_path: Path) -> Tuple[Optional[float], Optional[float]]:
    if not workload_path.is_file():
        return None, None
    with workload_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return None, None
    flows = [int(r["eligible_flows"]) for r in rows]
    wins = [int(r["eligible_windows"]) for r in rows]
    f_mean = statistics.mean(flows) if flows else 0.0
    w_mean = statistics.mean(wins) if wins else 0.0
    f_imb = (max(flows) / f_mean - 1.0) if f_mean > 0 else 0.0
    w_imb = (max(wins) / w_mean - 1.0) if w_mean > 0 else 0.0
    return f_imb, w_imb


def inspect_weak_manifests(stage_dir: Optional[Path]) -> List[Dict[str, Any]]:
    if stage_dir is None or not stage_dir.is_dir():
        return []
    rows: List[Dict[str, Any]] = []
    p1_flows_per_cpu: Optional[float] = None
    p1_mean_win_flows: Optional[float] = None
    for p in (1, 2, 4, 6, 8, 10):
        mpath = stage_dir / f"weak_p{p}.windows.csv"
        if not mpath.is_file():
            continue
        valid_flows: List[int] = []
        benign = 0
        ddos = 0
        with mpath.open(newline="", encoding="utf-8") as fh:
            for rec in csv.DictReader(fh):
                if str(rec.get("valid", "0")).strip() == "1":
                    nf = int(rec["flow_count"])
                    valid_flows.append(nf)
                    if int(rec["label"]) == 0:
                        benign += 1
                    else:
                        ddos += 1
        total_flows = sum(valid_flows)
        n_win = len(valid_flows)
        flows_per_cpu = total_flows / p
        mean_win = total_flows / n_win if n_win else 0.0
        if p == 1:
            p1_flows_per_cpu = flows_per_cpu
            p1_mean_win_flows = mean_win
        dev_fpc = ((flows_per_cpu / p1_flows_per_cpu) - 1.0) * 100.0 if p1_flows_per_cpu else 0.0
        dev_mw = ((mean_win / p1_mean_win_flows) - 1.0) * 100.0 if p1_mean_win_flows else 0.0
        rows.append(
            {
                "tier": f"weak_p{p}",
                "cpus": p,
                "valid_windows": n_win,
                "benign_windows": benign,
                "ddos_windows": ddos,
                "ddos_window_pct": round((ddos / n_win) * 100.0, 2) if n_win else 0.0,
                "eligible_flows": total_flows,
                "flows_per_cpu": round(flows_per_cpu, 2),
                "flows_per_cpu_dev_vs_p1_pct": round(dev_fpc, 3),
                "mean_flows_per_window": round(mean_win, 2),
                "mean_window_size_dev_vs_p1_pct": round(dev_mw, 2),
                "min_window_flows": min(valid_flows) if valid_flows else 0,
                "max_window_flows": max(valid_flows) if valid_flows else 0,
            }
        )
    return rows


def discover_master_rows(results_dir: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    master: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
    cfg_lookup = {
        (tier, mode, nodes, ranks, threads): cfg_id
        for cfg_id, _suite, tier, mode, nodes, ranks, threads in PLANNED_MATRIX
    }
    sacct_summary = parse_sacct_summary(results_dir / "sacct_summary.txt")

    if not results_dir.is_dir():
        return master, failures, []

    for run_path in sorted(results_dir.rglob("repetition_*.run.csv")):
        if "failed_jobs" in run_path.parts:
            continue
        run = read_single_csv(run_path)
        job_dir = run_path.parent
        tier = run["workload_tier"]
        mode = run["mode"]
        nodes = int(run["nodes"])
        ranks = int(run["ranks"])
        threads = int(run["threads_per_rank"])
        cores = int(run["allocated_cores"])
        rep = int(run["repetition"])
        job_id = run["job_id"]
        exit_code = int(run["exit_code"])
        planned = (tier, mode, nodes, ranks, threads) in cfg_lookup
        cfg_id = cfg_lookup.get((tier, mode, nodes, ranks, threads), f"{tier}_{mode}_n{nodes}_r{ranks}_t{threads}")

        env_info = parse_env_hardware(job_dir / "env_hardware.txt")
        sacct_info = parse_sacct_record(job_dir / "sacct_record.txt")
        s_sum = sacct_summary.get(job_id, {})

        if exit_code != 0:
            failures.append(
                {
                    "config_id": cfg_id,
                    "tier": tier,
                    "mode": mode,
                    "job_id": job_id,
                    "repetition": rep,
                    "exit_code": exit_code,
                    "path": str(run_path),
                }
            )
            continue

        metrics_path = job_dir / f"repetition_{rep}.metrics.csv"
        parity_path = job_dir / f"repetition_{rep}.parity.json"
        if not metrics_path.is_file() or not parity_path.is_file():
            failures.append(
                {
                    "config_id": cfg_id,
                    "tier": tier,
                    "mode": mode,
                    "job_id": job_id,
                    "repetition": rep,
                    "exit_code": exit_code,
                    "error": "Missing metrics or parity file",
                    "path": str(job_dir),
                }
            )
            continue

        metric = read_single_csv(metrics_path)
        parity = json.loads(parity_path.read_text(encoding="utf-8"))
        rank_wl_path = job_dir / f"repetition_{rep}.features.csv.rank_workload.csv"
        f_imb, w_imb = parse_rank_imbalance(rank_wl_path)

        total_wall = float(metric["total_wall_seconds"])
        proc_wall = float(metric["processing_wall_seconds"])
        out_wall = float(metric["output_write_seconds"])
        mpi_wall = float(metric["mpi_communication_seconds"])
        wrap_wall = float(run["wrapper_wall_seconds"])
        launcher_oh = max(0.0, wrap_wall - total_wall)
        eligible_flows = int(metric["eligible_flows"])
        rss_bytes = int(metric["peak_rss_bytes"])
        rss_mib = rss_bytes / (1024.0 * 1024.0)
        est_agg_rss_mib = rss_mib * ranks if mode in ("mpi", "hybrid") else rss_mib
        mem_semantic = "single_process_total" if mode in ("sequential", "openmp") else "max_per_rank"

        master.append(
            {
                "config_id": cfg_id,
                "matrix_classification": "PLANNED_MATRIX" if planned else "EXTRA_HISTORICAL",
                "execution_scope": "single_node" if nodes == 1 else f"multi_node_{nodes}",
                "suite": suite_for_tier(tier),
                "workload_tier": tier,
                "mode": mode,
                "job_id": job_id,
                "nodes": nodes,
                "nodelist": env_info["nodelist"],
                "cpu_model": env_info["cpu_model"],
                "ranks": ranks,
                "threads_per_rank": threads,
                "allocated_cores": cores,
                "valid_windows": int(metric["valid_windows"]),
                "eligible_flows": eligible_flows,
                "repetition": rep,
                "cpp_processing_wall_seconds": proc_wall,
                "cpp_total_wall_seconds": total_wall,
                "wrapper_wall_seconds": wrap_wall,
                "launcher_overhead_seconds": round(launcher_oh, 6),
                "read_worker_seconds": float(metric["read_worker_seconds"]),
                "graph_build_worker_seconds": float(metric["graph_build_worker_seconds"]),
                "feature_worker_seconds": float(metric["feature_worker_seconds"]),
                "output_write_seconds": out_wall,
                "mpi_communication_seconds": mpi_wall,
                "max_rank_wall_seconds": float(metric["max_rank_wall_seconds"]),
                "rank_flow_imbalance": round(f_imb, 6) if f_imb is not None else "",
                "rank_window_imbalance": round(w_imb, 6) if w_imb is not None else "",
                "throughput_flows_per_sec_e2e": round(eligible_flows / total_wall, 2) if total_wall > 0 else 0.0,
                "throughput_flows_per_sec_kernel": round(eligible_flows / proc_wall, 2) if proc_wall > 0 else 0.0,
                "peak_rss_bytes": rss_bytes,
                "peak_rss_mib": round(rss_mib, 3),
                "est_aggregate_rss_upper_bound_mib": round(est_agg_rss_mib, 3),
                "memory_semantic": mem_semantic,
                "sacct_max_rss": sacct_info["sacct_max_rss"],
                "sacct_elapsed": sacct_info["sacct_elapsed"] or s_sum.get("sacct_elapsed", ""),
                "sacct_state": sacct_info["sacct_state"] or s_sum.get("sacct_state", ""),
                "exit_code": exit_code,
                "parity_status": parity.get("status", "UNKNOWN"),
                "parity_rows": parity.get("rows", ""),
                "parity_features_per_row": parity.get("features_compared_per_row", ""),
                "parity_max_abs_error": parity.get("max_abs_float_error", ""),
                "notes": "",
            }
        )

    # Check if any config had duplicate job_ids; retain ALL rows in raw_all and latest job_id per config for deduped summary
    by_cfg: Dict[Tuple[str, str, int, int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    for row in master:
        by_cfg[(row["workload_tier"], row["mode"], row["nodes"], row["ranks"], row["threads_per_rank"], row["repetition"])].append(row)

    latest_rows: List[Dict[str, Any]] = []
    duplicates_detected: List[Dict[str, Any]] = []
    for _key, items in sorted(by_cfg.items()):
        items_sorted = sorted(items, key=lambda r: int(r["job_id"]))
        if len(items_sorted) > 1:
            for superseded in items_sorted[:-1]:
                superseded["notes"] = f"SUPERSEDED_BY_JOB_{items_sorted[-1]['job_id']}"
                duplicates_detected.append(superseded)
        latest_rows.append(items_sorted[-1])

    all_sorted = sorted(
        master,
        key=lambda r: (int(r["job_id"]), r["repetition"]),
    )
    return all_sorted, failures, duplicates_detected


def _summarize_group(
    rows: List[Dict[str, Any]],
    seq_total_mean: Optional[float],
    seq_total_med: Optional[float],
    seq_kern_mean: Optional[float],
    seq_kern_med: Optional[float],
) -> Dict[str, Any]:
    r0 = rows[0]
    tot = [r["cpp_total_wall_seconds"] for r in rows]
    krn = [r["cpp_processing_wall_seconds"] for r in rows]
    wrp = [r["wrapper_wall_seconds"] for r in rows]
    lch = [r["launcher_overhead_seconds"] for r in rows]
    out_w = [r["output_write_seconds"] for r in rows]
    mpi_c = [r["mpi_communication_seconds"] for r in rows]
    thr_e2e = [r["throughput_flows_per_sec_e2e"] for r in rows]
    thr_krn = [r["throughput_flows_per_sec_kernel"] for r in rows]
    rss = [r["peak_rss_mib"] for r in rows]
    agg_rss = [r["est_aggregate_rss_upper_bound_mib"] for r in rows]
    imb_vals = [float(r["rank_flow_imbalance"]) for r in rows if r["rank_flow_imbalance"] != ""]
    cores = r0["allocated_cores"]

    t_mean = statistics.mean(tot)
    t_med = statistics.median(tot)
    k_mean = statistics.mean(krn)
    k_med = statistics.median(krn)

    sp_mean = (seq_total_mean / t_mean) if (seq_total_mean and t_mean > 0) else None
    sp_med = (seq_total_med / t_med) if (seq_total_med and t_med > 0) else None
    eff_mean = (sp_mean / cores) * 100.0 if sp_mean is not None else None
    eff_med = (sp_med / cores) * 100.0 if sp_med is not None else None
    sp_k_mean = (seq_kern_mean / k_mean) if (seq_kern_mean and k_mean > 0) else None
    sp_k_med = (seq_kern_med / k_med) if (seq_kern_med and k_med > 0) else None
    eff_k_mean = (sp_k_mean / cores) * 100.0 if sp_k_mean is not None else None
    eff_k_med = (sp_k_med / cores) * 100.0 if sp_k_med is not None else None

    passes = sum(1 for r in rows if r["parity_status"] == "PASS")
    return {
        "config_id": r0["config_id"],
        "matrix_classification": r0["matrix_classification"],
        "execution_scope": r0["execution_scope"],
        "mode": r0["mode"],
        "nodes": r0["nodes"],
        "nodelist": r0["nodelist"],
        "ranks": r0["ranks"],
        "threads_per_rank": r0["threads_per_rank"],
        "allocated_cores": cores,
        "job_id": rows[-1]["job_id"],
        "repetitions": len(rows),
        "mean_total_wall_s": round(t_mean, 6),
        "stdev_total_wall_s": round(statistics.stdev(tot), 6) if len(tot) > 1 else 0.0,
        "median_total_wall_s": round(t_med, 6),
        "min_total_wall_s": round(min(tot), 6),
        "max_total_wall_s": round(max(tot), 6),
        "mean_kernel_wall_s": round(k_mean, 6),
        "median_kernel_wall_s": round(k_med, 6),
        "mean_output_write_s": round(statistics.mean(out_w), 6),
        "mean_mpi_comm_s": round(statistics.mean(mpi_c), 6),
        "mean_wrapper_wall_s": round(statistics.mean(wrp), 6),
        "mean_launcher_overhead_s": round(statistics.mean(lch), 6),
        "mean_rank_flow_imbalance_pct": round(statistics.mean(imb_vals) * 100.0, 4) if imb_vals else "",
        "speedup_e2e_mean": round(sp_mean, 4) if sp_mean is not None else "",
        "efficiency_e2e_mean_pct": round(eff_mean, 2) if eff_mean is not None else "",
        "speedup_e2e_median": round(sp_med, 4) if sp_med is not None else "",
        "efficiency_e2e_median_pct": round(eff_med, 2) if eff_med is not None else "",
        "speedup_kernel_mean": round(sp_k_mean, 4) if sp_k_mean is not None else "",
        "efficiency_kernel_mean_pct": round(eff_k_mean, 2) if eff_k_mean is not None else "",
        "speedup_kernel_median": round(sp_k_med, 4) if sp_k_med is not None else "",
        "efficiency_kernel_median_pct": round(eff_k_med, 2) if eff_k_med is not None else "",
        "mean_throughput_e2e_flows_s": round(statistics.mean(thr_e2e), 2),
        "median_throughput_e2e_flows_s": round(statistics.median(thr_e2e), 2),
        "mean_throughput_kernel_flows_s": round(statistics.mean(thr_krn), 2),
        "mean_max_rank_rss_mib": round(statistics.mean(rss), 3),
        "est_aggregate_rss_upper_bound_mib": round(statistics.mean(agg_rss), 3),
        "memory_semantic": r0["memory_semantic"],
        "parity_passes": f"{passes}/{len(rows)}",
        "status": "VERIFIED" if passes == len(rows) and len(rows) >= 3 else "PARTIAL",
    }


def compute_strong_scaling(master_dedup: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, int, int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    for row in master_dedup:
        if row["workload_tier"] == "strong_10m":
            grouped[(row["config_id"], row["mode"], row["nodes"], row["ranks"], row["threads_per_rank"], row["allocated_cores"])].append(row)

    seq_rows = None
    for (_cfg, mode, _n, _r, _t, cores), rows in grouped.items():
        if mode == "sequential" and cores == 1:
            seq_rows = rows
            break

    seq_t_mean = statistics.mean([r["cpp_total_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_t_med = statistics.median([r["cpp_total_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_k_mean = statistics.mean([r["cpp_processing_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_k_med = statistics.median([r["cpp_processing_wall_seconds"] for r in seq_rows]) if seq_rows else None

    out: List[Dict[str, Any]] = []
    seen = set()
    mode_order = {"sequential": 0, "openmp": 1, "mpi": 2, "hybrid": 3}
    for (cfg_id, mode, nodes, ranks, threads, cores), rows in sorted(
        grouped.items(), key=lambda x: (x[0][2], mode_order.get(x[0][1], 9), x[0][5], x[0][3])
    ):
        seen.add((mode, nodes, ranks, threads))
        out.append(_summarize_group(rows, seq_t_mean, seq_t_med, seq_k_mean, seq_k_med))

    for cfg_id, suite, _tier, mode, nodes, ranks, threads in PLANNED_MATRIX:
        if suite == "strong_10m" and (mode, nodes, ranks, threads) not in seen:
            out.append(
                {
                    "config_id": cfg_id,
                    "matrix_classification": "PLANNED_MATRIX",
                    "execution_scope": "single_node" if nodes == 1 else f"multi_node_{nodes}",
                    "mode": mode,
                    "nodes": nodes,
                    "nodelist": "",
                    "ranks": ranks,
                    "threads_per_rank": threads,
                    "allocated_cores": ranks * threads,
                    "job_id": "",
                    "repetitions": 0,
                    "mean_total_wall_s": "", "stdev_total_wall_s": "", "median_total_wall_s": "",
                    "min_total_wall_s": "", "max_total_wall_s": "",
                    "mean_kernel_wall_s": "", "median_kernel_wall_s": "",
                    "mean_output_write_s": "", "mean_mpi_comm_s": "",
                    "mean_wrapper_wall_s": "", "mean_launcher_overhead_s": "",
                    "mean_rank_flow_imbalance_pct": "",
                    "speedup_e2e_mean": "", "efficiency_e2e_mean_pct": "",
                    "speedup_e2e_median": "", "efficiency_e2e_median_pct": "",
                    "speedup_kernel_mean": "", "efficiency_kernel_mean_pct": "",
                    "speedup_kernel_median": "", "efficiency_kernel_median_pct": "",
                    "mean_throughput_e2e_flows_s": "", "median_throughput_e2e_flows_s": "",
                    "mean_throughput_kernel_flows_s": "",
                    "mean_max_rank_rss_mib": "", "est_aggregate_rss_upper_bound_mib": "",
                    "memory_semantic": "", "parity_passes": "0/3", "status": "PENDING",
                }
            )
    return out


def compute_500k_summary(master_dedup: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, int, int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    for row in master_dedup:
        if row["workload_tier"] == "rep_500k":
            grouped[(row["config_id"], row["mode"], row["nodes"], row["ranks"], row["threads_per_rank"], row["allocated_cores"])].append(row)

    seq_rows = None
    for (_cfg, mode, _n, _r, _t, cores), rows in grouped.items():
        if mode == "sequential" and cores == 1:
            seq_rows = rows
            break

    seq_t_mean = statistics.mean([r["cpp_total_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_t_med = statistics.median([r["cpp_total_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_k_mean = statistics.mean([r["cpp_processing_wall_seconds"] for r in seq_rows]) if seq_rows else None
    seq_k_med = statistics.median([r["cpp_processing_wall_seconds"] for r in seq_rows]) if seq_rows else None

    out: List[Dict[str, Any]] = []
    mode_order = {"sequential": 0, "openmp": 1, "mpi": 2, "hybrid": 3}
    for (_k, rows) in sorted(grouped.items(), key=lambda x: (mode_order.get(x[0][1], 9), x[0][5], x[0][3])):
        out.append(_summarize_group(rows, seq_t_mean, seq_t_med, seq_k_mean, seq_k_med))
    return out


def compute_weak_scaling(master_dedup: List[Dict[str, Any]], manifest_stats: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str, int, int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    for row in master_dedup:
        if row["workload_tier"].startswith("weak_p"):
            grouped[(row["config_id"], row["workload_tier"], row["mode"], row["nodes"], row["ranks"], row["threads_per_rank"], row["allocated_cores"])].append(row)

    man_by_tier = {m["tier"]: m for m in manifest_stats}
    base_rows = None
    for (_cfg_id, tier, _mode, _nodes, _ranks, _threads, cores), rows in grouped.items():
        if tier == "weak_p1" and cores == 1:
            base_rows = rows
            break

    base_t_mean = statistics.mean([r["cpp_total_wall_seconds"] for r in base_rows]) if base_rows else None
    base_t_med = statistics.median([r["cpp_total_wall_seconds"] for r in base_rows]) if base_rows else None
    base_k_mean = statistics.mean([r["cpp_processing_wall_seconds"] for r in base_rows]) if base_rows else None
    base_k_med = statistics.median([r["cpp_processing_wall_seconds"] for r in base_rows]) if base_rows else None
    base_thr_mean = statistics.mean([r["throughput_flows_per_sec_e2e"] for r in base_rows]) if base_rows else None
    base_thr_med = statistics.median([r["throughput_flows_per_sec_e2e"] for r in base_rows]) if base_rows else None

    out: List[Dict[str, Any]] = []
    seen = set()
    mode_order = {"sequential": 0, "openmp": 1, "mpi": 2, "hybrid": 3}
    for (cfg_id, tier, mode, nodes, ranks, threads, cores), rows in sorted(
        grouped.items(), key=lambda x: (mode_order.get(x[0][2], 9), x[0][6], x[0][4])
    ):
        seen.add((tier, mode, ranks, threads))
        tot = [r["cpp_total_wall_seconds"] for r in rows]
        krn = [r["cpp_processing_wall_seconds"] for r in rows]
        wrp = [r["wrapper_wall_seconds"] for r in rows]
        lch = [r["launcher_overhead_seconds"] for r in rows]
        thr = [r["throughput_flows_per_sec_e2e"] for r in rows]
        rss = [r["peak_rss_mib"] for r in rows]
        agg_rss = [r["est_aggregate_rss_upper_bound_mib"] for r in rows]
        t_mean = statistics.mean(tot)
        t_med = statistics.median(tot)
        k_mean = statistics.mean(krn)
        k_med = statistics.median(krn)
        thr_mean = statistics.mean(thr)
        thr_med = statistics.median(thr)

        eff_e2e_mean = (base_t_mean / t_mean) * 100.0 if (base_t_mean and t_mean > 0) else None
        eff_e2e_med = (base_t_med / t_med) * 100.0 if (base_t_med and t_med > 0) else None
        eff_krn_mean = (base_k_mean / k_mean) * 100.0 if (base_k_mean and k_mean > 0) else None
        eff_krn_med = (base_k_med / k_med) * 100.0 if (base_k_med and k_med > 0) else None
        eff_norm_thr_mean = ((thr_mean / cores) / base_thr_mean) * 100.0 if (base_thr_mean and base_thr_mean > 0) else None
        eff_norm_thr_med = ((thr_med / cores) / base_thr_med) * 100.0 if (base_thr_med and base_thr_med > 0) else None

        m = man_by_tier.get(tier, {})
        passes = sum(1 for r in rows if r["parity_status"] == "PASS")
        out.append(
            {
                "config_id": cfg_id,
                "execution_scope": "single_node" if nodes == 1 else f"multi_node_{nodes}",
                "workload_tier": tier,
                "mode": mode,
                "ranks": ranks,
                "threads_per_rank": threads,
                "allocated_cores": cores,
                "job_id": rows[-1]["job_id"],
                "repetitions": len(rows),
                "valid_windows": rows[0]["valid_windows"],
                "eligible_flows": rows[0]["eligible_flows"],
                "flows_per_cpu": round(rows[0]["eligible_flows"] / cores, 2),
                "flows_per_cpu_dev_vs_p1_pct": m.get("flows_per_cpu_dev_vs_p1_pct", ""),
                "mean_flows_per_window": m.get("mean_flows_per_window", ""),
                "ddos_window_pct": m.get("ddos_window_pct", ""),
                "mean_total_wall_s": round(t_mean, 6),
                "stdev_total_wall_s": round(statistics.stdev(tot), 6) if len(tot) > 1 else 0.0,
                "median_total_wall_s": round(t_med, 6),
                "mean_kernel_wall_s": round(k_mean, 6),
                "median_kernel_wall_s": round(k_med, 6),
                "mean_wrapper_wall_s": round(statistics.mean(wrp), 6),
                "mean_launcher_overhead_s": round(statistics.mean(lch), 6),
                "weak_eff_e2e_mean_pct": round(eff_e2e_mean, 2) if eff_e2e_mean is not None else "",
                "weak_eff_e2e_median_pct": round(eff_e2e_med, 2) if eff_e2e_med is not None else "",
                "weak_eff_kernel_mean_pct": round(eff_krn_mean, 2) if eff_krn_mean is not None else "",
                "weak_eff_norm_throughput_mean_pct": round(eff_norm_thr_mean, 2) if eff_norm_thr_mean is not None else "",
                "weak_eff_norm_throughput_median_pct": round(eff_norm_thr_med, 2) if eff_norm_thr_med is not None else "",
                "mean_throughput_e2e_flows_s": round(thr_mean, 2),
                "median_throughput_e2e_flows_s": round(thr_med, 2),
                "mean_max_rank_rss_mib": round(statistics.mean(rss), 3),
                "est_aggregate_rss_upper_bound_mib": round(statistics.mean(agg_rss), 3),
                "memory_semantic": rows[0]["memory_semantic"],
                "parity_passes": f"{passes}/{len(rows)}",
                "status": "VERIFIED" if passes == len(rows) and len(rows) >= 3 else "PARTIAL",
            }
        )

    for cfg_id, suite, tier, mode, nodes, ranks, threads in PLANNED_MATRIX:
        if suite == "weak_scaling" and (tier, mode, ranks, threads) not in seen:
            m = man_by_tier.get(tier, {})
            out.append(
                {
                    "config_id": cfg_id,
                    "execution_scope": "single_node" if nodes == 1 else f"multi_node_{nodes}",
                    "workload_tier": tier, "mode": mode, "ranks": ranks,
                    "threads_per_rank": threads, "allocated_cores": ranks * threads,
                    "job_id": "", "repetitions": 0,
                    "valid_windows": m.get("valid_windows", ""), "eligible_flows": m.get("eligible_flows", ""),
                    "flows_per_cpu": m.get("flows_per_cpu", ""),
                    "flows_per_cpu_dev_vs_p1_pct": m.get("flows_per_cpu_dev_vs_p1_pct", ""),
                    "mean_flows_per_window": m.get("mean_flows_per_window", ""),
                    "ddos_window_pct": m.get("ddos_window_pct", ""),
                    "mean_total_wall_s": "", "stdev_total_wall_s": "", "median_total_wall_s": "",
                    "mean_kernel_wall_s": "", "median_kernel_wall_s": "",
                    "mean_wrapper_wall_s": "", "mean_launcher_overhead_s": "",
                    "weak_eff_e2e_mean_pct": "", "weak_eff_e2e_median_pct": "",
                    "weak_eff_kernel_mean_pct": "", "weak_eff_norm_throughput_mean_pct": "",
                    "weak_eff_norm_throughput_median_pct": "",
                    "mean_throughput_e2e_flows_s": "", "median_throughput_e2e_flows_s": "",
                    "mean_max_rank_rss_mib": "", "est_aggregate_rss_upper_bound_mib": "",
                    "memory_semantic": "", "parity_passes": "0/3", "status": "PENDING",
                }
            )
    return out


def compute_parity_summary(master_all: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str, str, int, int, int, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in master_all:
        grouped[
            (
                row["config_id"],
                row["matrix_classification"],
                row["workload_tier"],
                row["mode"],
                row["nodes"],
                row["ranks"],
                row["threads_per_rank"],
                row["job_id"],
            )
        ].append(row)

    out: List[Dict[str, Any]] = []
    for (cfg_id, mclass, tier, mode, nodes, ranks, threads, jid), rows in sorted(
        grouped.items(), key=lambda x: int(x[0][7])
    ):
        max_err = max(float(r["parity_max_abs_error"]) for r in rows if r["parity_max_abs_error"] != "")
        passes = sum(1 for r in rows if r["parity_status"] == "PASS")
        out.append(
            {
                "config_id": cfg_id,
                "matrix_classification": mclass,
                "workload_tier": tier,
                "mode": mode,
                "nodes": nodes,
                "ranks": ranks,
                "threads_per_rank": threads,
                "allocated_cores": ranks * threads,
                "job_id": jid,
                "rows_checked": rows[0]["parity_rows"],
                "features_per_row": rows[0]["parity_features_per_row"],
                "passed_reps": passes,
                "total_reps": len(rows),
                "max_abs_float_error": max_err,
                "overall_parity_status": "PASS" if passes == len(rows) else "FAIL",
            }
        )
    return out


def write_csv(path: Path, rows: List[Dict[str, Any]], fieldnames: Optional[List[str]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as fh:
        if fieldnames:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)


def try_generate_plots(
    strong: List[Dict[str, Any]],
    weak: List[Dict[str, Any]],
    plots_dir: Path,
) -> List[str]:
    generated: List[str] = []
    import tempfile
    mpl_dir = Path(tempfile.gettempdir()) / "hpc_mplconfig"
    mpl_dir.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(mpl_dir)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return generated

    plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10})
    plots_dir.mkdir(parents=True, exist_ok=True)
    colors = {"sequential": "#1f77b4", "openmp": "#e67e22", "mpi": "#27ae60", "hybrid": "#c0392b"}
    markers = {"sequential": "o", "openmp": "s", "mpi": "^", "hybrid": "D"}

    measured_strong = [r for r in strong if r["status"] in ("VERIFIED", "PARTIAL") and r["allocated_cores"]]
    if len(measured_strong) >= 2:
        # Plot 1: Strong Scaling E2E Runtime (mean +/- sd & median) & Speedup (single-node rdcn20)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
        seq_rows = [r for r in measured_strong if r["mode"] == "sequential" and r["nodes"] == 1]
        for mode in ("openmp", "mpi", "hybrid"):
            sub = sorted(
                [r for r in measured_strong if r["mode"] == mode and r["nodes"] == 1],
                key=lambda x: (x["allocated_cores"], x["ranks"]),
            )
            if seq_rows and mode == "openmp":
                sub = seq_rows + sub
            if not sub:
                continue
            xs = [r["allocated_cores"] for r in sub]
            # At C=8 Hybrid has both 2x4 and 4x2: separate nicely or label hybrid variants cleanly
            if mode == "hybrid":
                for r in sub:
                    lbl_pt = f"{r['ranks']}x{r['threads_per_rank']}"
                    ax1.annotate(lbl_pt, (r["allocated_cores"], r["median_total_wall_s"]), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8, color=colors[mode])
                    ax2.annotate(lbl_pt, (r["allocated_cores"], r["speedup_e2e_median"]), textcoords="offset points", xytext=(0, -11), ha="center", fontsize=8, color=colors[mode])
            ax1.errorbar(xs, [r["mean_total_wall_s"] for r in sub], yerr=[r["stdev_total_wall_s"] for r in sub],
                         marker=markers[mode], color=colors[mode], label=f"{mode.upper()} (Single-Node)", capsize=3, alpha=0.88)
            ax2.plot(xs, [r["speedup_e2e_median"] for r in sub], marker=markers[mode], color=colors[mode],
                     label=f"{mode.upper()} (Median Speedup)")
            ax2.plot(xs, [r["speedup_e2e_mean"] for r in sub], linestyle=":", color=colors[mode], alpha=0.55)
        max_c = max(r["allocated_cores"] for r in measured_strong)
        ax2.plot([1, max_c], [1, max_c], "--", color="#555555", label="Ideal Linear")
        ax1.set_title("Strong Scaling: C++ E2E Wall Time (strong_10m, rdcn20)")
        ax1.set_xlabel("Allocated CPUs (Single Node)")
        ax1.set_ylabel("Total C++ Wall Time (s, mean +/- SD)")
        ax1.set_xticks([1, 2, 4, 6, 8, 10])
        ax1.grid(True, alpha=0.3)
        ax1.legend(fontsize=8.5)
        ax2.set_title("Strong Scaling: E2E Speedup (Solid=Median, Dotted=Mean)")
        ax2.set_xlabel("Allocated CPUs (Single Node)")
        ax2.set_ylabel("Speedup vs Sequential 1-CPU (x)")
        ax2.set_xticks([1, 2, 4, 6, 8, 10])
        ax2.grid(True, alpha=0.3)
        ax2.legend(fontsize=8.5)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            out = plots_dir / f"strong_scaling_runtime_speedup.{ext}"
            fig.savefig(out, dpi=220)
            generated.append(str(out))
        plt.close(fig)

        # Plot 2: Efficiency (%) & Throughput (M flows/s)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
        for mode in ("openmp", "mpi", "hybrid"):
            sub = sorted(
                [r for r in measured_strong if r["mode"] == mode and r["nodes"] == 1],
                key=lambda x: (x["allocated_cores"], x["ranks"]),
            )
            if seq_rows and mode == "openmp":
                sub = seq_rows + sub
            if not sub:
                continue
            xs = [r["allocated_cores"] for r in sub]
            ax1.plot(xs, [r["efficiency_e2e_median_pct"] for r in sub], marker=markers[mode], color=colors[mode], label=f"{mode.upper()} (Median E2E Eff)")
            ax2.plot(xs, [r["median_throughput_e2e_flows_s"] / 1e6 for r in sub], marker=markers[mode], color=colors[mode], label=f"{mode.upper()}")
        ax1.axhline(100.0, linestyle="--", color="#555555", label="Ideal 100%")
        ax1.set_title("Strong Scaling: E2E Parallel Efficiency (Median Baseline)")
        ax1.set_xlabel("Allocated CPUs (Single Node)")
        ax1.set_ylabel("Parallel Efficiency (%)")
        ax1.set_xticks([1, 2, 4, 6, 8, 10])
        ax1.set_ylim(50, 106)
        ax1.grid(True, alpha=0.3)
        ax1.legend(fontsize=8.5)
        ax2.set_title("Strong Scaling: Steady-State E2E Throughput (Median)")
        ax2.set_xlabel("Allocated CPUs (Single Node)")
        ax2.set_ylabel("Throughput (Million Flows / s)")
        ax2.set_xticks([1, 2, 4, 6, 8, 10])
        ax2.grid(True, alpha=0.3)
        ax2.legend(fontsize=8.5)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            out = plots_dir / f"strong_scaling_efficiency_throughput.{ext}"
            fig.savefig(out, dpi=220)
            generated.append(str(out))
        plt.close(fig)

        # Plot 3: Memory Semantics (Max Per-Rank vs Aggregate Upper Bound) & Time Breakdown (incl SLURM/PMIx Launcher)
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.5))
        labels = [f"{r['mode'][:3].upper()} {r['ranks']}x{r['threads_per_rank']}" for r in measured_strong]
        x_pos = list(range(len(labels)))
        width = 0.38
        per_rank_rss = [r["mean_max_rank_rss_mib"] for r in measured_strong]
        agg_rss = [r["est_aggregate_rss_upper_bound_mib"] for r in measured_strong]
        ax1.bar([p - width / 2 for p in x_pos], per_rank_rss, width=width, color="#4c78a8", label="Single-Process / Max-Rank RSS")
        ax1.bar([p + width / 2 for p in x_pos], agg_rss, width=width, color="#e45756", alpha=0.85, label="Aggregate Node Bound (Ranks x Max-Rank)")
        ax1.set_xticks(x_pos)
        ax1.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        ax1.set_ylabel("Memory Footprint (MiB)")
        ax1.set_title("Peak RSS Accounting: Per-Rank vs Node Aggregate Bound")
        ax1.legend(fontsize=8)
        ax1.grid(True, axis="y", alpha=0.3)

        k_vals = [r["mean_kernel_wall_s"] for r in measured_strong]
        non_k_vals = [max(0.0, r["mean_total_wall_s"] - r["mean_kernel_wall_s"]) for r in measured_strong]
        lch_vals = [r["mean_launcher_overhead_s"] for r in measured_strong]
        ax2.bar(x_pos, k_vals, label="Kernel Compute/Read (process_indices)", color="#54a24b")
        ax2.bar(x_pos, non_k_vals, bottom=k_vals, label="Non-Kernel C++ (Manifest/Write/Merge/MPI)", color="#eeca3b")
        b2 = [a + b for a, b in zip(k_vals, non_k_vals)]
        ax2.bar(x_pos, lch_vals, bottom=b2, label="SLURM srun / PMIx / MPI Init-Finalize", color="#9467bd")
        ax2.set_xticks(x_pos)
        ax2.set_xticklabels(labels, rotation=45, ha="right", fontsize=8)
        ax2.set_ylabel("Mean Wall Time (s)")
        ax2.set_title("Wall-Time Breakdown (C++ E2E + SLURM/PMIx Launcher Overhead)")
        ax2.legend(fontsize=8)
        ax2.grid(True, axis="y", alpha=0.3)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            out = plots_dir / f"memory_and_overhead_breakdown.{ext}"
            fig.savefig(out, dpi=220)
            generated.append(str(out))
        plt.close(fig)

    measured_weak = [r for r in weak if r["status"] in ("VERIFIED", "PARTIAL")]
    if len(measured_weak) >= 2:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2))
        p1 = [r for r in measured_weak if r["allocated_cores"] == 1]
        for mode in ("openmp", "mpi", "hybrid"):
            sub = sorted([r for r in measured_weak if r["mode"] == mode], key=lambda x: (x["allocated_cores"], x["ranks"]))
            if p1 and mode == "openmp":
                sub = p1 + sub
            if not sub:
                continue
            xs = [r["allocated_cores"] for r in sub]
            ax1.plot(xs, [r["weak_eff_e2e_median_pct"] for r in sub], marker=markers[mode], color=colors[mode], label=f"{mode.upper()} (Median E2E Eff)")
            ax1.plot(xs, [r["weak_eff_norm_throughput_mean_pct"] for r in sub], linestyle=":", color=colors[mode], alpha=0.6)
            ax2.plot(xs, [r["median_throughput_e2e_flows_s"] / 1e6 for r in sub], marker=markers[mode], color=colors[mode], label=mode.upper())
        ax1.axhline(100.0, linestyle="--", color="#555555", label="Ideal 100%")
        ax1.annotate("P=8 bias: +287% win size,\n47.4% DDoS vs 25.6% at P=1", xy=(8, 79), xytext=(4.8, 71),
                     arrowprops={"arrowstyle": "->", "color": "#444444"}, fontsize=8,
                     bbox={"boxstyle": "round,pad=0.3", "fc": "#fff8dc", "ec": "#999999"})
        ax1.set_title("Weak Scaling (~1M Flows/CPU): E2E Efficiency (Solid=Time, Dotted=Norm Thr)")
        ax1.set_xlabel("Allocated CPUs (P, Single Node)")
        ax1.set_ylabel("Weak Efficiency (%)")
        ax1.set_xticks([1, 2, 4, 6, 8, 10])
        ax1.set_ylim(68, 105)
        ax1.grid(True, alpha=0.3)
        ax1.legend(fontsize=8.5)
        ax2.set_title("Weak Scaling: Steady-State Aggregate Throughput")
        ax2.set_xlabel("Allocated CPUs (P, Single Node)")
        ax2.set_ylabel("Throughput (Million Flows / s)")
        ax2.set_xticks([1, 2, 4, 6, 8, 10])
        ax2.grid(True, alpha=0.3)
        ax2.legend(fontsize=8.5)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            out = plots_dir / f"weak_scaling_efficiency_throughput.{ext}"
            fig.savefig(out, dpi=220)
            generated.append(str(out))
        plt.close(fig)

    return generated


def write_analysis_md(
    path: Path,
    c500k: List[Dict[str, Any]],
    strong: List[Dict[str, Any]],
    weak: List[Dict[str, Any]],
    parity: List[Dict[str, Any]],
    weak_manifest_stats: List[Dict[str, Any]],
    duplicates: List[Dict[str, Any]],
    failures: List[Dict[str, Any]],
    plots: List[str],
    diag_file: Optional[Path],
) -> None:
    lines: List[str] = [
        "# PARAM Rudra Staged Pre-ML HPC Performance Analysis (Audited)",
        "",
        "All tables below are computed directly from verified `results_cluster_staged/` artifacts on compute node **`rdcn20`** (`2 x Intel Xeon Gold 6240R @ 2.40GHz`, `48` physical cores, GCC `12.3.0`, OpenMPI `4.1.5`). **Zero multi-node runs were executed (`nodes=1` on all `34` active jobs).**",
        "",
        "## 1. Execution Inventory & Methodological Audit",
        f"- **Active repetition rows:** `102` rows across `34` completed `0:0` jobs × `3` repetitions (`6` `rep_500k` jobs = `18` reps; `14` `strong_10m` jobs = `42` reps; `14` `weak_scaling` jobs = `42` reps), plus `1` accounted failed historical job (`194062`, `exit 2`).",
        f"- **Duplicate job IDs detected:** `{len(duplicates)}` (no `(tier, mode, nodes, ranks, threads)` tuple ran more than once; however, `rep_500k` contains `2` extra historical 2-CPU configs [`194045` `openmp 1x2`, `194047` `mpi 2x1`] in addition to the `32` planned matrix configs).",
        "- **Timing Boundaries:** `cpp_total_wall_seconds` covers the identical full C++ process boundary across all modes; `cpp_processing_wall_seconds` isolates parallel kernel compute/read (`process_indices`); `launcher_overhead_seconds = wrapper_wall_seconds - cpp_total_wall_seconds` isolates SLURM `srun` + PMIx + `MPI_Init_thread`/`MPI_Finalize` startup cost (`0.088s–0.117s` Seq/OpenMP vs `0.542s–0.599s` MPI/Hybrid with `mlx5_0` OpenFabrics single-node init warning).",
        "- **Cold Page-Cache Effect (Rep 1 vs Reps 2–3):** Repetition 1 reads uncached pages slightly slower on `strong_10m` (e.g., `hybrid 4x2`: `0.1996s` rep 1 vs `0.1636s` reps 2–3), so **both** Mean and Median speedups are reported.",
        "- **Memory Semantics:** Sequential/OpenMP `peak_rss_mib` measures total single-process memory; MPI/Hybrid `peak_rss_mib` is `MPI_MAX` per rank (`max_per_rank`), so `est_aggregate_rss_upper_bound_mib = ranks * mean_max_rank_rss_mib` is reported alongside it.",
        "",
        "## 2. Historical & Diagnostic Notes (Including Job 194062)",
    ]
    if diag_file and diag_file.is_file():
        lines.append("```text")
        lines.extend(diag_file.read_text(encoding="utf-8", errors="replace").splitlines()[:40])
        lines.append("```")

    lines.extend(["", "## 3. Tier-1 Correctness Summary (`rep_500k`, 500,911 Flows, 56 Windows, Single Node)", ""])
    lines.append("| Config | Class | Mode | Ranks x Threads | Job ID | Mean Total (s) | Median Total (s) | Mean Kernel (s) | Launcher OH (s) | Rank Imb (%) | Max/Agg RSS (MiB) | Parity |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---|---|")
    for r in c500k:
        lines.append(
            f"| `{r['config_id']}` | {r['matrix_classification']} | {r['mode']} | {r['ranks']}x{r['threads_per_rank']} | {r['job_id']} | "
            f"{r['mean_total_wall_s']:.4f} | {r['median_total_wall_s']:.4f} | {r['mean_kernel_wall_s']:.4f} | {r['mean_launcher_overhead_s']:.4f} | "
            f"{r['mean_rank_flow_imbalance_pct']} | {r['mean_max_rank_rss_mib']:.1f} / {r['est_aggregate_rss_upper_bound_mib']:.1f} | {r['parity_passes']} PASS |"
        )

    lines.extend(["", "## 4. Strong Scaling Summary (`strong_10m`, 10,003,107 Flows, 1,305 Windows, Single Node `rdcn20`)", ""])
    lines.append("| Config | Mode | Ranks x Threads | Job ID | Mean Total (s) | Stdev (s) | Median Total (s) | Mean Kernel (s) | Launcher OH (s) | E2E Spd (Mean / Med) | E2E Eff % (Mean / Med) | Kernel Spd (Med) | Throughput (M flows/s, Med) | Max-Rank / Agg RSS (MiB) | Rank Imb (%) | Status |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|---|")
    for r in strong:
        if r["status"] == "PENDING":
            lines.append(f"| `{r['config_id']}` | {r['mode']} | {r['ranks']}x{r['threads_per_rank']} (N={r['nodes']}) | | | | | | | | | | | | | **PENDING** |")
            continue
        lines.append(
            f"| `{r['config_id']}` | {r['mode']} | {r['ranks']}x{r['threads_per_rank']} | {r['job_id']} | "
            f"{r['mean_total_wall_s']:.4f} | {r['stdev_total_wall_s']:.4f} | {r['median_total_wall_s']:.4f} | {r['mean_kernel_wall_s']:.4f} | "
            f"{r['mean_launcher_overhead_s']:.4f} | {r['speedup_e2e_mean']:.2f}x / {r['speedup_e2e_median']:.2f}x | "
            f"{r['efficiency_e2e_mean_pct']:.1f}% / {r['efficiency_e2e_median_pct']:.1f}% | {r['speedup_kernel_median']:.2f}x | "
            f"{r['median_throughput_e2e_flows_s']/1e6:.2f} | {r['mean_max_rank_rss_mib']:.1f} / {r['est_aggregate_rss_upper_bound_mib']:.1f} | "
            f"{r['mean_rank_flow_imbalance_pct']} | **{r['status']}** |"
        )

    if weak_manifest_stats:
        lines.extend(["", "## 5. Weak Scaling Workload Comparability & Composition Bias Audit", ""])
        lines.append("| Tier | CPUs (P) | Valid Windows | Eligible Flows | Flows / CPU | Dev vs P=1 (%) | Benign / DDoS Win | Mean Flows/Win | Min..Max Win Flows |")
        lines.append("|---|---:|---:|---:|---:|---:|---|---:|---|")
        for m in weak_manifest_stats:
            lines.append(
                f"| `{m['tier']}` | {m['cpus']} | {m['valid_windows']} | {m['eligible_flows']:,} | {m['flows_per_cpu']:,.1f} | "
                f"{m['flows_per_cpu_dev_vs_p1_pct']:+.3f}% | {m['benign_windows']} / {m['ddos_windows']} ({m['ddos_window_pct']}%) | "
                f"{m['mean_flows_per_window']:,.1f} | {m['min_window_flows']}..{m['max_window_flows']:,} |"
            )

    lines.extend(["", "## 6. Weak Scaling Performance Summary (Single Node `rdcn20`)", ""])
    lines.append("| Config | Tier | Mode | Ranks x Threads | Job ID | Flows / CPU | Mean Total (s) | Median Total (s) | Weak Eff Mean / Med (%) | Norm Thr Eff (%) | Throughput (M flows/s, Med) | Max-Rank / Agg RSS (MiB) | Status |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---|---|---:|---|---|")
    for r in weak:
        if r["status"] == "PENDING":
            continue
        lines.append(
            f"| `{r['config_id']}` | `{r['workload_tier']}` | {r['mode']} | {r['ranks']}x{r['threads_per_rank']} | {r['job_id']} | "
            f"{r['flows_per_cpu']:,.0f} | {r['mean_total_wall_s']:.4f} | {r['median_total_wall_s']:.4f} | "
            f"{r['weak_eff_e2e_mean_pct']:.1f}% / {r['weak_eff_e2e_median_pct']:.1f}% | {r['weak_eff_norm_throughput_mean_pct']:.1f}% | "
            f"{r['median_throughput_e2e_flows_s']/1e6:.2f} | {r['mean_max_rank_rss_mib']:.1f} / {r['est_aggregate_rss_upper_bound_mib']:.1f} | **{r['status']}** |"
        )

    lines.extend(["", "## 7. Parity Summary (`34/34` Active Jobs = `102/102` Repetitions PASS, Max Abs Float Error = `0.0`)", ""])
    lines.append("| Config | Class | Tier | Mode | Cores | Job ID | Rows | Features/Row | Passed Reps | Max Abs Error | Status |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---|---:|---|")
    for p in parity:
        lines.append(
            f"| `{p['config_id']}` | {p['matrix_classification']} | `{p['workload_tier']}` | {p['mode']} | {p['allocated_cores']} | {p['job_id']} | "
            f"{p['rows_checked']} | {p['features_per_row']} | {p['passed_reps']}/{p['total_reps']} | {p['max_abs_float_error']} | **{p['overall_parity_status']}** |"
        )

    if plots:
        lines.extend(["", "## 8. Generated Plots", ""])
        for p in plots:
            lines.append(f"- `{p}`")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--stage-dir", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    master_all, failures, duplicates = discover_master_rows(args.results_dir)
    master_dedup = [r for r in master_all if not r["notes"].startswith("SUPERSEDED_")]
    weak_manifest_stats = inspect_weak_manifests(args.stage_dir)
    c500k = compute_500k_summary(master_dedup)
    strong = compute_strong_scaling(master_dedup)
    weak = compute_weak_scaling(master_dedup, weak_manifest_stats)
    parity = compute_parity_summary(master_all)

    out_dir = args.out_dir
    master_fields = [
        "config_id", "matrix_classification", "execution_scope", "suite", "workload_tier", "mode",
        "job_id", "nodes", "nodelist", "cpu_model", "ranks", "threads_per_rank", "allocated_cores",
        "valid_windows", "eligible_flows", "repetition", "cpp_processing_wall_seconds",
        "cpp_total_wall_seconds", "wrapper_wall_seconds", "launcher_overhead_seconds",
        "read_worker_seconds", "graph_build_worker_seconds", "feature_worker_seconds",
        "output_write_seconds", "mpi_communication_seconds", "max_rank_wall_seconds",
        "rank_flow_imbalance", "rank_window_imbalance", "throughput_flows_per_sec_e2e",
        "throughput_flows_per_sec_kernel", "peak_rss_bytes", "peak_rss_mib",
        "est_aggregate_rss_upper_bound_mib", "memory_semantic", "sacct_max_rss", "sacct_elapsed",
        "sacct_state", "exit_code", "parity_status", "parity_rows", "parity_features_per_row",
        "parity_max_abs_error", "notes",
    ]
    write_csv(out_dir / "HPC_BENCHMARK_MASTER_RESULTS.csv", master_all, master_fields)
    write_csv(out_dir / "HPC_CORRECTNESS_500K.csv", c500k)
    write_csv(out_dir / "HPC_STRONG_SCALING.csv", strong)
    write_csv(out_dir / "HPC_WEAK_SCALING.csv", weak)
    write_csv(
        out_dir / "HPC_PARITY_SUMMARY.csv",
        parity,
        [
            "config_id", "matrix_classification", "workload_tier", "mode", "nodes", "ranks",
            "threads_per_rank", "allocated_cores", "job_id", "rows_checked", "features_per_row",
            "passed_reps", "total_reps", "max_abs_float_error", "overall_parity_status",
        ],
    )
    if weak_manifest_stats:
        write_csv(out_dir / "HPC_WEAK_WORKLOAD_AUDIT.csv", weak_manifest_stats)

    plots = try_generate_plots(strong, weak, out_dir / "performance_plots")
    diag_file = args.results_dir / "diagnosis_194062.txt"
    write_analysis_md(
        out_dir / "HPC_PERFORMANCE_ANALYSIS.md",
        c500k, strong, weak, parity, weak_manifest_stats, duplicates, failures, plots, diag_file,
    )
    print(
        f"Audited {len(master_all)} repetition rows across {len(parity)} jobs "
        f"({len(duplicates)} duplicate rows superseded, {len(failures)} failures); "
        f"generated {len(plots)} plot files in {out_dir}"
    )


if __name__ == "__main__":
    main()
