#!/usr/bin/env python3
"""GPU-accelerated MLP training and inference on the validated 30-feature
Pipeline B output using PyTorch CUDA.

Supports CPU execution locally (only when --device cpu or --device auto on
non-CUDA hosts) and NVIDIA A100 execution on PARAM Rudra (--device cuda).
If --device cuda is requested and CUDA is unavailable, fails explicitly.

Provenance & timing semantics:
  - Resets torch.cuda.reset_peak_memory_stats(device) before each run.
  - Performs an untimed CUDA context warmup once when CUDA is active.
  - Separates H2D transfer, training, inference, D2H transfer, and end-to-end
    synchronized wall times.
  - Fits StandardScaler strictly on the training split inside each experiment.
  - Saves checkpoints with exact feature_cols whitelist, metrics CSV,
    predictions CSV, and run_metadata.json (hardware, versions, input SHA-256).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import random
import socket
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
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
FEATURE_GROUPS = {
    "flow_only": FLOW_FEATURES,
    "graph_only": GRAPH_FEATURES,
    "combined": ALL_PREDICTORS,
}

RANDOM_STATE = 42
BATCH_SIZE = 256
HIDDEN_UNITS = 64
DROPOUT = 0.2
EPOCHS = 100
LEARNING_RATE = 1e-3
PATIENCE = 10


class MLP(nn.Module):
    """Explicit MLP architecture: Input(F) -> Linear(64) -> ReLU -> Dropout(0.2)
    -> Linear(64) -> ReLU -> Dropout(0.2) -> Linear(1) -> Output/Sigmoid."""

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


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def set_deterministic_seeds(seed: int, device: torch.device) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if device.type == "cuda":
        torch.cuda.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)


def load_features(input_path: Path) -> pd.DataFrame:
    if not input_path.is_file():
        raise FileNotFoundError(f"Features file not found: {input_path}")
    if input_path.suffix.lower() == ".parquet":
        df = pd.read_parquet(input_path)
    else:
        df = pd.read_csv(input_path)

    required_meta = {"window_uid", "split", "valid", "label"}
    missing_meta = sorted(required_meta - set(df.columns))
    if missing_meta:
        raise ValueError(f"Missing required metadata columns: {missing_meta}")
    missing_pred = [c for c in ALL_PREDICTORS if c not in df.columns]
    if missing_pred:
        raise ValueError(f"Missing required Pipeline B predictors: {missing_pred}")

    df = df[df["valid"] == 1].copy()
    if df.empty:
        raise ValueError("Dataset has zero valid windows (valid == 1)")
    df["label"] = df["label"].astype(int)

    vals = df[ALL_PREDICTORS].to_numpy(dtype=np.float64)
    if np.isnan(vals).any() or np.isinf(vals).any():
        raise ValueError("Non-finite (NaN/Inf) predictor values detected in valid windows")
    return df


def resolve_device(device_arg: str) -> torch.device:
    req = device_arg.strip().lower()
    if req == "auto":
        use_cuda = torch.cuda.is_available()
    elif req == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError(
                "CUDA execution explicitly requested (--device cuda) but torch.cuda.is_available() is False."
            )
        use_cuda = True
    elif req == "cpu":
        use_cuda = False
    else:
        raise ValueError(f"Unsupported --device '{device_arg}'; expected cuda|cpu|auto")
    return torch.device("cuda" if use_cuda else "cpu")


def warmup_cuda(device: torch.device) -> None:
    if device.type != "cuda":
        return
    dummy = torch.zeros((64, len(ALL_PREDICTORS)), dtype=torch.float32, device=device)
    layer = nn.Linear(len(ALL_PREDICTORS), HIDDEN_UNITS, device=device)
    with torch.no_grad():
        _ = layer(dummy)
    del dummy, layer
    torch.cuda.synchronize(device)
    torch.cuda.reset_peak_memory_stats(device)


def calculate_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    total = int(tn + fp + fn + tp)
    if total == 0:
        return {}
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "precision_ddos": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall_ddos": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1_ddos": float(f1_score(y_true, y_pred, zero_division=0)),
        "mcc": float(matthews_corrcoef(y_true, y_pred)),
        "fpr": fpr,
        "roc_auc": float(roc_auc_score(y_true, y_score)),
        "pr_auc": float(average_precision_score(y_true, y_score)),
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
        "total": total,
        "ddos_prevalence": float((y_true == 1).mean()),
    }


def train_and_evaluate_gpu(
    df: pd.DataFrame,
    group_name: str,
    feature_cols: list[str],
    train_split: str,
    test_split: str,
    device: torch.device,
    results_dir: Path,
    seed: int = RANDOM_STATE,
    save_all_groups_suffix: bool = False,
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

    # Preprocessing strictly fit on training split
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train_np).astype(np.float32)
    X_test_scaled = scaler.transform(X_test_np).astype(np.float32)
    n_features = X_train_scaled.shape[1]

    if device.type == "cuda":
        torch.cuda.synchronize(device)
        torch.cuda.reset_peak_memory_stats(device)

    # ---- H2D transfer ----
    h2d_start = time.perf_counter()
    X_train_t = torch.from_numpy(X_train_scaled).to(device, non_blocking=False)
    y_train_t = torch.from_numpy(y_train).to(device, non_blocking=False)
    X_test_t = torch.from_numpy(X_test_scaled).to(device, non_blocking=False)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
        if X_train_t.device.type != "cuda" or X_test_t.device.type != "cuda":
            raise RuntimeError("Tensor placement check failed: expected CUDA tensors")
    h2d_seconds = time.perf_counter() - h2d_start

    # Model, loss, optimizer
    set_deterministic_seeds(seed, device)
    model = MLP(n_features=n_features).to(device)
    model.net[-1] = nn.Identity()  # Logits output for BCEWithLogitsLoss
    pos_weight = torch.tensor(
        [(y_train == 0).sum() / max((y_train == 1).sum(), 1)],
        device=device,
        dtype=torch.float32,
    )
    criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # ---- Training ----
    train_start = time.perf_counter()
    model.train()
    best_train_loss = float("inf")
    patience_counter = 0
    best_state = None
    epochs_trained = 0

    n_train = X_train_t.shape[0]
    for epoch in range(EPOCHS):
        epochs_trained = epoch + 1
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

        if epoch_loss < best_train_loss:
            best_train_loss = epoch_loss
            patience_counter = 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            patience_counter += 1
            if patience_counter >= PATIENCE:
                break

    if device.type == "cuda":
        torch.cuda.synchronize(device)
    train_seconds = time.perf_counter() - train_start

    if best_state is not None:
        model.load_state_dict({k: v.to(device) for k, v in best_state.items()})
    model.eval()

    # ---- Inference (on device) ----
    infer_start = time.perf_counter()
    with torch.no_grad():
        logits = model(X_test_t)
        probs = torch.sigmoid(logits)
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    infer_seconds = time.perf_counter() - infer_start

    # ---- D2H transfer ----
    d2h_start = time.perf_counter()
    y_score = probs.cpu().numpy()
    if device.type == "cuda":
        torch.cuda.synchronize(device)
    d2h_seconds = time.perf_counter() - d2h_start

    # ---- GPU memory telemetry (per run after reset_peak_memory_stats) ----
    if device.type == "cuda":
        gpu_allocated = torch.cuda.memory_allocated(device) / 1e6
        gpu_reserved = torch.cuda.memory_reserved(device) / 1e6
        gpu_peak = torch.cuda.max_memory_allocated(device) / 1e6
        cuda_device_name = torch.cuda.get_device_name(device)
    else:
        gpu_allocated = gpu_reserved = gpu_peak = 0.0
        cuda_device_name = "CPU"

    if np.isnan(y_score).any() or np.isinf(y_score).any():
        raise ValueError("Non-finite prediction probabilities encountered")

    y_pred = (y_score >= 0.5).astype(int)
    y_test_int = y_test.astype(int)

    metrics = calculate_metrics(y_test_int, y_pred, y_score)
    metrics.update({
        "device": str(device),
        "cuda_device_name": cuda_device_name,
        "feature_set": group_name,
        "feature_count": len(feature_cols),
        "model": "mlp",
        "train_split": train_split,
        "test_split": test_split,
        "train_windows": int(train_mask.sum()),
        "test_windows": int(test_mask.sum()),
        "train_positive_share": float(y_train.mean()),
        "test_positive_share": float(y_test.mean()),
        "threshold": 0.5,
        "seed": int(seed),
        "epochs_trained": int(epochs_trained),
        "best_train_loss": float(best_train_loss),
        "training_seconds": float(train_seconds),
        "inference_seconds": float(infer_seconds),
        "inference_windows_per_sec": float(len(y_test) / infer_seconds) if infer_seconds > 0 else 0.0,
        "h2d_seconds": float(h2d_seconds),
        "d2h_seconds": float(d2h_seconds),
        "h2d_d2h_total_seconds": float(h2d_seconds + d2h_seconds),
        "end_to_end_seconds": float(train_seconds + infer_seconds + h2d_seconds + d2h_seconds),
        "gpu_allocated_mb": float(gpu_allocated),
        "gpu_reserved_mb": float(gpu_reserved),
        "gpu_peak_mb": float(gpu_peak),
        "cuda_available": bool(torch.cuda.is_available()),
        "cuda_device_count": int(torch.cuda.device_count()) if torch.cuda.is_available() else 0,
    })
    results.append(metrics)

    for i in range(len(y_test)):
        predictions.append({
            "window_uid": str(test_uids[i]),
            "device": str(device),
            "feature_set": group_name,
            "model": "mlp",
            "train_split": train_split,
            "test_split": test_split,
            "true_label": int(y_test_int[i]),
            "predicted_label": int(y_pred[i]),
            "ddos_probability": float(y_score[i]),
        })

    cpu_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
    model_package = {
        "model_state": cpu_state,
        "scaler": scaler,
        "feature_cols": list(feature_cols),
        "feature_group": group_name,
        "n_features": n_features,
        "hidden_units": HIDDEN_UNITS,
        "dropout": DROPOUT,
        "device": str(device),
        "cuda_device_name": cuda_device_name,
        "seed": int(seed),
    }
    suffix = f"_{group_name}" if (save_all_groups_suffix or group_name != "combined") else ""
    safe_tag = f"mlp_gpu_{train_split}_to_{test_split}{suffix}".replace(" ", "_")
    joblib.dump(model_package, results_dir / "models" / f"{safe_tag}.joblib")

    return results, predictions


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GPU-accelerated MLP training/inference on 30-feature Pipeline B output."
    )
    parser.add_argument("--features-csv", type=Path, required=True,
                        help="Authoritative valid-window features CSV/CSV.GZ/Parquet")
    parser.add_argument("--results-dir", type=Path, required=True)
    parser.add_argument("--device", type=str, default="auto",
                        help="cuda|cpu|auto (cuda fails explicitly if CUDA unavailable)")
    parser.add_argument("--feature-groups", nargs="+", default=["combined"],
                        choices=list(FEATURE_GROUPS.keys()),
                        help="Feature sets to evaluate (default: combined)")
    parser.add_argument("--seed", type=int, default=RANDOM_STATE)
    args = parser.parse_args()

    features_path = args.features_csv.resolve()
    results_dir = args.results_dir.resolve()
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "models").mkdir(parents=True, exist_ok=True)

    device = resolve_device(args.device)
    print(f"Device: {device}")
    cuda_props: dict[str, Any] = {}
    if device.type == "cuda":
        props = torch.cuda.get_device_properties(0)
        cuda_props = {
            "cuda_device_name": torch.cuda.get_device_name(0),
            "cuda_capability": ".".join(map(str, torch.cuda.get_device_capability(0))),
            "total_memory_bytes": int(props.total_memory),
            "multi_processor_count": int(props.multi_processor_count),
        }
        print(f"CUDA device: {cuda_props['cuda_device_name']}")
        print(f"CUDA capability: {cuda_props['cuda_capability']}")
        print(f"GPU memory: {props.total_memory / 1e9:.2f} GB")
        warmup_cuda(device)

    input_sha = sha256_file(features_path)
    df = load_features(features_path)
    print(f"Loaded {len(df)} valid windows (sha256={input_sha[:16]}...) with splits: {sorted(df['split'].unique())}")

    all_results: list[dict[str, Any]] = []
    all_predictions: list[dict[str, Any]] = []
    splits = sorted(df["split"].unique())
    multi_group = len(args.feature_groups) > 1

    for group_name in args.feature_groups:
        feature_cols = FEATURE_GROUPS[group_name]
        for train_split in splits:
            for test_split in splits:
                if train_split == test_split:
                    continue
                print(f"\nPyTorch MLP ({group_name}): {train_split} -> {test_split} on {device}")
                res, preds = train_and_evaluate_gpu(
                    df,
                    group_name,
                    feature_cols,
                    train_split,
                    test_split,
                    device,
                    results_dir,
                    seed=args.seed,
                    save_all_groups_suffix=multi_group,
                )
                all_results.extend(res)
                all_predictions.extend(preds)

    results_df = pd.DataFrame(all_results)
    results_csv = results_dir / "ml_gpu_results.csv"
    results_df.to_csv(results_csv, index=False)
    print(f"\nPyTorch results saved: {results_csv} ({len(results_df)} rows)")

    predictions_df = pd.DataFrame(all_predictions)
    predictions_csv = results_dir / "ml_gpu_predictions.csv"
    predictions_df.to_csv(predictions_csv, index=False)
    print(f"PyTorch predictions saved: {predictions_csv} ({len(predictions_df)} rows)")

    metadata = {
        "hostname": socket.gethostname(),
        "python_version": platform.python_version(),
        "torch_version": torch.__version__,
        "torch_cuda_version": torch.version.cuda,
        "sklearn_version": sklearn.__version__,
        "device_requested": args.device,
        "device_actual": str(device),
        "cuda_available": bool(torch.cuda.is_available()),
        "cuda_properties": cuda_props,
        "input_file": str(features_path),
        "input_sha256": input_sha,
        "valid_windows_loaded": int(len(df)),
        "feature_groups": list(args.feature_groups),
        "seed": int(args.seed),
        "hyperparameters": {
            "batch_size": BATCH_SIZE,
            "hidden_units": HIDDEN_UNITS,
            "dropout": DROPOUT,
            "max_epochs": EPOCHS,
            "learning_rate": LEARNING_RATE,
            "early_stopping_patience": PATIENCE,
            "loss": "BCEWithLogitsLoss(pos_weight)",
        },
        "results_csv": str(results_csv),
        "predictions_csv": str(predictions_csv),
    }
    meta_path = results_dir / "run_metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Metadata saved: {meta_path}")

    print("\n=== PyTorch MLP Summary ===")
    for _, row in results_df.iterrows():
        print(
            f"  {row['train_split']}->{row['test_split']} [{row['feature_set']}] | "
            f"device={row['device']} ({row['cuda_device_name']}) | "
            f"acc={row['accuracy']:.4f} | F1={row['f1_ddos']:.4f} | "
            f"FPR={row['fpr']:.4f} | PR-AUC={row['pr_auc']:.4f} | "
            f"train_s={row['training_seconds']:.3f} | infer_s={row['inference_seconds']:.4f} | "
            f"h2d_s={row['h2d_seconds']:.4f} | d2h_s={row['d2h_seconds']:.4f} | "
            f"gpu_peak_mb={row['gpu_peak_mb']:.2f}"
        )


if __name__ == "__main__":
    main()
