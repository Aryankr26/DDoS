#!/usr/bin/env python3
"""GPU-accelerated MLP training and inference on the validated 30-feature
Pipeline B output using PyTorch CUDA.

Runs on CPU locally (no CUDA device) and on NVIDIA A100 at PARAM Rudra
(via SLURM). All timing, memory, and transfer measurements are collected
regardless of device so the same script produces comparable reports.

Requirements:
  - Same train/test/external splits as CPU evaluation
  - Consistent preprocessing (StandardScaler fit on train only)
  - Explicit MLP architecture (64 hidden units, ReLU, dropout)
  - Controlled initialization, deterministic seeds
  - Correct GPU availability checks
  - Training + inference experiments
  - CUDA synchronization for accurate kernel timing
  - GPU memory measurements (allocated/reserved/peak)
  - Host-to-device (H2D) and device-to-host (D2H) transfer time
  - Total end-to-end time, throughput, speedup vs CPU baseline
  - Model quality comparison (accuracy, F1, FPR, PR-AUC, ROC-AUC)
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    matthews_corrcoef,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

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

RANDOM_STATE = 42
BATCH_SIZE = 256
HIDDEN_UNITS = 64
DROPOUT = 0.2
EPOCHS = 100
LEARNING_RATE = 1e-3
PATIENCE = 10


class MLP(nn.Module):
    """Explicit MLP architecture: Input(30) -> Linear(64) -> ReLU -> Dropout(0.2)
    -> Linear(64) -> ReLU -> Dropout(0.2) -> Linear(1) -> Sigmoid."""

    def __init__(self, n_features: int, hidden: int = HIDDEN_UNITS, dropout: float = DROPOUT):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(n_features, hidden),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, hidden),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, 1),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(1)


def load_features(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df = df[df["valid"] == 1].copy()
    df["label"] = df["label"].astype(int)
    for col in ALL_PREDICTORS:
        df = df[df[col].notna()]
    return df


def calculate_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "precision_ddos": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall_ddos": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1_ddos": float(f1_score(y_true, y_pred, zero_division=0)),
        "mcc": float(matthews_corrcoef(y_true, y_pred)),
        "fpr": float(fpr),
        "roc_auc": float(roc_auc_score(y_true, y_score)),
        "pr_auc": float(average_precision_score(y_true, y_score)),
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
        "total": int(total),
        "ddos_prevalence": float((y_true == 1).mean()),
    } if (total := tn + fp + fn + tp) else {}


def train_and_evaluate_gpu(
    df: pd.DataFrame,
    feature_cols: list[str],
    train_split: str,
    test_split: str,
    device: torch.device,
    results_dir: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    predictions: list[dict[str, Any]] = []

    train_mask = df["split"].eq(train_split)
    test_mask = df["split"].eq(test_split)

    if not train_mask.any() or not test_mask.any():
        return results, predictions

    X_train_np = df.loc[train_mask, feature_cols].astype("float64").to_numpy()
    y_train = df.loc[train_mask, "label"].to_numpy().astype(np.float32)
    X_test_np = df.loc[test_mask, feature_cols].astype("float64").to_numpy()
    y_test = df.loc[test_mask, "label"].to_numpy().astype(np.float32)
    test_uids = df.loc[test_mask, "window_uid"].to_numpy()

    # Preprocessing: StandardScaler fit on train only
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_np).astype(np.float32)
    X_test_scaled = scaler.transform(X_test_np).astype(np.float32)

    n_features = X_train_scaled.shape[1]

    # Timing containers
    timings: dict[str, float] = {}

    # ---- H2D transfer ----
    h2d_start = time.perf_counter()
    X_train_t = torch.from_numpy(X_train_scaled).to(device, non_blocking=False)
    y_train_t = torch.from_numpy(y_train).to(device, non_blocking=False)
    X_test_t = torch.from_numpy(X_test_scaled).to(device, non_blocking=False)
    y_test_t = torch.from_numpy(y_test).to(device, non_blocking=False)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    h2d_seconds = time.perf_counter() - h2d_start
    timings["h2d_seconds"] = h2d_seconds

    # Model, loss, optimizer
    torch.manual_seed(RANDOM_STATE)
    if device.type == "cuda":
        torch.cuda.manual_seed_all(RANDOM_STATE)
    model = MLP(n_features=n_features).to(device)
    criterion = nn.BCELoss()
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # Class weighting for imbalance
    pos_weight = torch.tensor(
        [(y_train == 0).sum() / max((y_train == 1).sum(), 1)],
        device=device,
        dtype=torch.float32,
    )
    criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    # Remove sigmoid from model since BCEWithLogitsLoss includes it
    model.net[-1] = nn.Identity()

    # ---- Training ----
    train_start = time.perf_counter()
    model.train()
    best_val_loss = float("inf")
    patience_counter = 0
    best_state = None

    n_train = X_train_t.shape[0]
    for epoch in range(EPOCHS):
        perm = torch.randperm(n_train, device=device)
        epoch_loss = 0.0
        for i in range(0, n_train, BATCH_SIZE):
            idx = perm[i : i + BATCH_SIZE]
            xb = X_train_t[idx]
            yb = y_train_t[idx]
            optimizer.zero_grad()
            logits = model(xb)
            loss = criterion(logits, yb)
            loss.backward()
            optimizer.step()
            epoch_loss += loss.item() * xb.shape[0]
        epoch_loss /= n_train

        if epoch_loss < best_val_loss:
            best_val_loss = epoch_loss
            patience_counter = 0
            best_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
        else:
            patience_counter += 1
            if patience_counter >= PATIENCE:
                break

    if device.type == "cuda":
        torch.cuda.synchronize(device)
    train_seconds = time.perf_counter() - train_start
    timings["train_seconds"] = train_seconds

    # Restore best
    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()

    # ---- GPU memory ----
    if device.type == "cuda":
        gpu_allocated = torch.cuda.memory_allocated(device) / 1e6
        gpu_reserved = torch.cuda.memory_reserved(device) / 1e6
        gpu_peak = torch.cuda.max_memory_allocated(device) / 1e6
    else:
        gpu_allocated = gpu_reserved = gpu_peak = 0.0
    timings["gpu_allocated_mb"] = gpu_allocated
    timings["gpu_reserved_mb"] = gpu_reserved
    timings["gpu_peak_mb"] = gpu_peak

    # ---- Inference (D2H for results) ----
    infer_start = time.perf_counter()
    with torch.no_grad():
        logits = model(X_test_t)
        probs = torch.sigmoid(logits)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    infer_seconds = time.perf_counter() - infer_start
    timings["infer_seconds"] = infer_seconds

    # D2H transfer
    d2h_start = time.perf_counter()
    y_score = probs.cpu().numpy()
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    d2h_seconds = time.perf_counter() - d2h_start
    timings["d2h_seconds"] = d2h_seconds

    y_pred = (y_score >= 0.5).astype(int)
    y_test_int = y_test.astype(int)

    metrics = calculate_metrics(y_test_int, y_pred, y_score)
    metrics.update({
        "device": str(device),
        "feature_set": "combined",
        "feature_count": len(feature_cols),
        "model": "mlp",
        "train_split": train_split,
        "test_split": test_split,
        "train_windows": int(train_mask.sum()),
        "test_windows": int(test_mask.sum()),
        "train_positive_share": float(y_train.mean()),
        "test_positive_share": float(y_test.mean()),
        "threshold": 0.5,
        "training_seconds": train_seconds,
        "inference_seconds": infer_seconds,
        "inference_windows_per_sec": float(len(y_test) / infer_seconds) if infer_seconds > 0 else 0.0,
        "h2d_seconds": h2d_seconds,
        "d2h_seconds": d2h_seconds,
        "h2d_d2h_total_seconds": h2d_seconds + d2h_seconds,
        "end_to_end_seconds": train_seconds + infer_seconds + h2d_seconds + d2h_seconds,
        "gpu_allocated_mb": gpu_allocated,
        "gpu_reserved_mb": gpu_reserved,
        "gpu_peak_mb": gpu_peak,
        "cuda_available": torch.cuda.is_available(),
        "cuda_device_count": torch.cuda.device_count(),
    })
    results.append(metrics)

    for i in range(len(y_test)):
        predictions.append({
            "window_uid": str(test_uids[i]),
            "device": str(device),
            "model": "mlp",
            "train_split": train_split,
            "test_split": test_split,
            "true_label": int(y_test_int[i]),
            "predicted_label": int(y_pred[i]),
            "ddos_probability": float(y_score[i]),
        })

    # Persist model + scaler + feature_cols whitelist
    model_package = {
        "model_state": model.state_dict(),
        "scaler": scaler,
        "feature_cols": list(feature_cols),
        "feature_group": "combined",
        "n_features": n_features,
        "hidden_units": HIDDEN_UNITS,
        "dropout": DROPOUT,
        "device": str(device),
    }
    safe_tag = f"mlp_gpu_{train_split}_to_{test_split}".replace(" ", "_")
    joblib.dump(model_package, results_dir / "models" / f"{safe_tag}.joblib")

    return results, predictions


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GPU-accelerated MLP training/inference on 30-feature Pipeline B output."
    )
    parser.add_argument("--features-csv", type=Path, required=True)
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--device", type=str, default="auto",
                        help="cuda|cpu|auto (auto: use CUDA if available, else CPU)")
    args = parser.parse_args()

    features_csv = args.features_csv.resolve()
    results_dir = args.results_dir.resolve()
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "models").mkdir(parents=True, exist_ok=True)

    # Device selection
    if args.device == "auto":
        use_cuda = torch.cuda.is_available()
    elif args.device == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but not available")
        use_cuda = True
    else:
        use_cuda = False
    device = torch.device("cuda" if use_cuda else "cpu")
    print(f"Device: {device}")
    if use_cuda:
        print(f"CUDA device: {torch.cuda.get_device_name(0)}")
        print(f"CUDA capability: {torch.cuda.get_device_capability(0)}")
        print(f"GPU memory: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    df = load_features(features_csv)
    print(f"Loaded {len(df)} valid windows with splits: {sorted(df['split'].unique())}")

    all_results: list[dict[str, Any]] = []
    all_predictions: list[dict[str, Any]] = []

    splits = sorted(df["split"].unique())
    for train_split in splits:
        for test_split in splits:
            if train_split == test_split:
                continue
            print(f"\nGPU MLP: {train_split} -> {test_split} on {device}")
            res, preds = train_and_evaluate_gpu(
                df, ALL_PREDICTORS, train_split, test_split, device, results_dir
            )
            all_results.extend(res)
            all_predictions.extend(preds)

    results_df = pd.DataFrame(all_results)
    results_csv = results_dir / "ml_gpu_results.csv"
    results_df.to_csv(results_csv, index=False)
    print(f"\nGPU results saved: {results_csv} ({len(results_df)} rows)")

    predictions_df = pd.DataFrame(all_predictions)
    predictions_csv = results_dir / "ml_gpu_predictions.csv"
    predictions_df.to_csv(predictions_csv, index=False)
    print(f"GPU predictions saved: {predictions_csv} ({len(predictions_df)} rows)")

    # Print summary
    print("\n=== GPU MLP Summary ===")
    for _, row in results_df.iterrows():
        print(f"  {row['train_split']}->{row['test_split']} | device={row['device']} | "
              f"acc={row['accuracy']:.4f} | F1={row['f1_ddos']:.4f} | "
              f"FPR={row['fpr']:.4f} | PR-AUC={row['pr_auc']:.4f} | "
              f"train_s={row['training_seconds']:.3f} | infer_s={row['inference_seconds']:.4f} | "
              f"h2d_s={row['h2d_seconds']:.4f} | d2h_s={row['d2h_seconds']:.4f} | "
              f"gpu_peak_mb={row['gpu_peak_mb']:.1f}")


if __name__ == "__main__":
    main()
