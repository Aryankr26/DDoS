#!/usr/bin/env python3
"""Independent Phase-E validation for PyTorch GPU/CPU MLP results, predictions,
confusion matrices, saved checkpoints, hardware telemetry, and baseline comparison.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from train_ml_gpu import FEATURE_GROUPS, MLP


def validate_directory(
    results_dir: Path,
    require_cuda: bool = False,
    cpu_baseline_csv: Path | None = None,
) -> dict[str, Any]:
    res_csv = results_dir / "ml_gpu_results.csv"
    pred_csv = results_dir / "ml_gpu_predictions.csv"
    meta_json = results_dir / "run_metadata.json"
    models_dir = results_dir / "models"

    for req in (res_csv, pred_csv, meta_json, models_dir):
        if not req.exists():
            raise FileNotFoundError(f"Missing required artifact: {req}")

    meta = json.loads(meta_json.read_text(encoding="utf-8"))
    df_res = pd.read_csv(res_csv)
    df_pred = pd.read_csv(pred_csv)
    if df_res.empty or df_pred.empty:
        raise AssertionError("ml_gpu_results.csv or ml_gpu_predictions.csv is empty")

    # Numeric finite check
    num_cols_res = df_res.select_dtypes(include=[np.number]).columns
    if not np.isfinite(df_res[num_cols_res].to_numpy(dtype=np.float64)).all():
        raise AssertionError("Non-finite NaN/Inf numeric metric in ml_gpu_results.csv")
    if not np.isfinite(df_pred["ddos_probability"].to_numpy(dtype=np.float64)).all():
        raise AssertionError("Non-finite ddos_probability in ml_gpu_predictions.csv")
    probs = df_pred["ddos_probability"].to_numpy(dtype=np.float64)
    if (probs < 0.0).any() or (probs > 1.0).any():
        raise AssertionError("ddos_probability out of [0, 1] bounds")

    # Hardware checks when genuine CUDA evidence is required
    if require_cuda:
        if not meta.get("cuda_available", False) or meta.get("device_actual") != "cuda":
            raise AssertionError(f"Expected real CUDA run, got metadata: device={meta.get('device_actual')}, cuda_available={meta.get('cuda_available')}")
        cuda_name = meta.get("cuda_properties", {}).get("cuda_device_name", "")
        if not cuda_name:
            raise AssertionError("Missing cuda_device_name in run_metadata.json")
        if not (df_res["device"] == "cuda").all() or not df_res["cuda_available"].all():
            raise AssertionError("Results CSV contains non-CUDA rows under --require-cuda")
        for col in ("h2d_seconds", "training_seconds", "inference_seconds", "d2h_seconds", "gpu_peak_mb"):
            if (df_res[col] <= 0.0).any():
                raise AssertionError(f"Expected strictly positive CUDA measurement for {col}")

    # Recompute metrics & confusion matrices from saved predictions and inspect checkpoints
    recomputed_checks: list[dict[str, Any]] = []
    multi_group = df_res["feature_set"].nunique() > 1
    for _, row in df_res.iterrows():
        fset = str(row["feature_set"])
        tr = str(row["train_split"])
        te = str(row["test_split"])
        sub = df_pred[
            (df_pred["feature_set"] == fset)
            & (df_pred["train_split"] == tr)
            & (df_pred["test_split"] == te)
        ]
        if len(sub) != int(row["total"]):
            raise AssertionError(f"Prediction row count mismatch for {tr}->{te} ({fset}): {len(sub)} vs {row['total']}")

        y_true = sub["true_label"].to_numpy(dtype=int)
        y_pred = sub["predicted_label"].to_numpy(dtype=int)
        y_prob = sub["ddos_probability"].to_numpy(dtype=np.float64)
        tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
        if (int(tn), int(fp), int(fn), int(tp)) != (
            int(row["true_negative"]), int(row["false_positive"]), int(row["false_negative"]), int(row["true_positive"])
        ):
            raise AssertionError(f"Confusion matrix mismatch for {tr}->{te} ({fset})")

        re_f1 = float(f1_score(y_true, y_pred, zero_division=0))
        re_acc = float(accuracy_score(y_true, y_pred))
        re_prec = float(precision_score(y_true, y_pred, zero_division=0))
        re_rec = float(recall_score(y_true, y_pred, zero_division=0))
        re_fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
        re_roc = float(roc_auc_score(y_true, y_prob))
        re_pr = float(average_precision_score(y_true, y_prob))
        for name, v1, v2 in (
            ("f1_ddos", re_f1, float(row["f1_ddos"])),
            ("accuracy", re_acc, float(row["accuracy"])),
            ("precision_ddos", re_prec, float(row["precision_ddos"])),
            ("recall_ddos", re_rec, float(row["recall_ddos"])),
            ("fpr", re_fpr, float(row["fpr"])),
            ("roc_auc", re_roc, float(row["roc_auc"])),
            ("pr_auc", re_pr, float(row["pr_auc"])),
        ):
            if not math.isclose(v1, v2, rel_tol=1e-9, abs_tol=1e-9):
                raise AssertionError(f"{tr}->{te} ({fset}) metric {name} mismatch: recomputed={v1} vs recorded={v2}")

        suffix = f"_{fset}" if (multi_group or fset != "combined") else ""
        ckpt_path = models_dir / f"mlp_gpu_{tr}_to_{te}{suffix}.joblib".replace(" ", "_")
        if not ckpt_path.is_file() or ckpt_path.stat().st_size == 0:
            raise FileNotFoundError(f"Missing or empty checkpoint: {ckpt_path}")
        pkg = joblib.load(ckpt_path)
        expected_cols = FEATURE_GROUPS[fset]
        if list(pkg.get("feature_cols", [])) != expected_cols:
            raise AssertionError(f"Checkpoint feature_cols mismatch in {ckpt_path.name}")
        net = MLP(n_features=int(pkg["n_features"]), hidden=int(pkg["hidden_units"]), dropout=float(pkg["dropout"]))
        net.net[-1] = torch.nn.Identity()
        net.load_state_dict(pkg["model_state"])
        net.eval()
        with torch.no_grad():
            out = torch.sigmoid(net(torch.zeros((2, int(pkg["n_features"])), dtype=torch.float32)))
        if out.shape != (2,) or not torch.isfinite(out).all():
            raise AssertionError(f"Checkpoint forward check failed for {ckpt_path.name}")

        recomputed_checks.append({
            "train_split": tr,
            "test_split": te,
            "feature_set": fset,
            "rows_verified": len(sub),
            "checkpoint": ckpt_path.name,
            "f1_ddos": re_f1,
            "pr_auc": re_pr,
            "status": "PASS",
        })

    comparison: list[dict[str, Any]] = []
    if cpu_baseline_csv is not None and cpu_baseline_csv.is_file():
        df_cpu = pd.read_csv(cpu_baseline_csv)
        for _, row in df_res.iterrows():
            match = df_cpu[
                (df_cpu["train_split"] == row["train_split"])
                & (df_cpu["test_split"] == row["test_split"])
                & (df_cpu.get("feature_set", df_cpu.get("feature_group")) == row["feature_set"])
            ]
            if not match.empty:
                # Prefer PyTorch CPU row if comparing ml_gpu_results CPU, else sklearn MLP
                if "model" in match.columns and (match["model"] == "mlp").any():
                    match = match[match["model"] == "mlp"]
                crow = match.iloc[0]
                cpu_t = float(crow["training_seconds"])
                gpu_t = float(row["training_seconds"])
                comparison.append({
                    "train_split": row["train_split"],
                    "test_split": row["test_split"],
                    "feature_set": row["feature_set"],
                    "cpu_device": str(crow.get("device", "cpu_sklearn")),
                    "gpu_device": str(row["cuda_device_name"]),
                    "cpu_train_s": cpu_t,
                    "gpu_train_s": gpu_t,
                    "train_speedup_vs_cpu": round(cpu_t / gpu_t, 3) if gpu_t > 0 else None,
                    "cpu_f1": float(crow["f1_ddos"]),
                    "gpu_f1": float(row["f1_ddos"]),
                    "f1_delta": round(float(row["f1_ddos"]) - float(crow["f1_ddos"]), 6),
                })

    report = {
        "status": "PASS",
        "require_cuda": require_cuda,
        "device_actual": meta.get("device_actual"),
        "cuda_device_name": meta.get("cuda_properties", {}).get("cuda_device_name", "CPU"),
        "torch_version": meta.get("torch_version"),
        "torch_cuda_version": meta.get("torch_cuda_version"),
        "input_sha256": meta.get("input_sha256"),
        "runs_validated": len(recomputed_checks),
        "predictions_validated": int(len(df_pred)),
        "checks": recomputed_checks,
        "cpu_vs_gpu_comparison": comparison,
    }
    out_path = results_dir / "gpu_validation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--require-cuda", action="store_true")
    parser.add_argument("--cpu-baseline-csv", type=Path, default=None)
    args = parser.parse_args()
    rep = validate_directory(args.results_dir, require_cuda=args.require_cuda, cpu_baseline_csv=args.cpu_baseline_csv)
    print(
        f"PASS gpu_validation: device={rep['device_actual']} ({rep['cuda_device_name']}) "
        f"runs={rep['runs_validated']} preds={rep['predictions_validated']}"
    )


if __name__ == "__main__":
    main()
