#!/usr/bin/env python3
"""Train and evaluate Logistic Regression, Random Forest, and MLP on the
validated 30-feature Pipeline B output.

Feature configurations:
  - flow_only:  12 flow features
  - graph_only: 18 graph features
  - combined:   30 features (12 flow + 18 graph)

Evaluation:
  - Two-way capture-day holdout: train on 01-12, test on 03-11 AND vice versa
  - External validation: train on 01-12, test on NF-CSE-CIC-IDS2018-v3
  - Class imbalance handled via class_weight='balanced' / balanced_subsample
  - Fixed random seeds for reproducibility
  - Models persisted with joblib

Metrics: accuracy, precision, recall, F1, balanced accuracy, FPR, ROC-AUC,
PR-AUC (average precision), confusion matrix, training time, inference time.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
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
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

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

METADATA_COLUMNS = [
    "window_uid", "dataset", "capture_id", "split", "window_start_utc",
    "window_end_utc", "valid", "label",
]

RANDOM_STATE = 42


def load_features(csv_path: Path) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    # Keep only valid windows
    df = df[df["valid"] == 1].copy()
    # Ensure label is int
    df["label"] = df["label"].astype(int)
    # Drop rows with missing predictors
    for col in ALL_PREDICTORS:
        df = df[df[col].notna()]
    return df


def calculate_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray) -> dict[str, Any]:
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    total = tn + fp + fn + tp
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
    }


def train_and_evaluate(
    df: pd.DataFrame,
    group_name: str,
    feature_cols: list[str],
    train_split: str,
    test_split: str,
    models_dir: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    predictions: list[dict[str, Any]] = []

    train_mask = df["split"].eq(train_split)
    test_mask = df["split"].eq(test_split)

    if not train_mask.any() or not test_mask.any():
        return results, predictions

    X_train_full = df.loc[train_mask, feature_cols].astype("float64")
    y_train = df.loc[train_mask, "label"].to_numpy()
    X_test_full = df.loc[test_mask, feature_cols].astype("float64")
    y_test = df.loc[test_mask, "label"].to_numpy()
    test_uids = df.loc[test_mask, "window_uid"].to_numpy()

    model_factories = {
        "logistic_regression": lambda: LogisticRegression(
            class_weight="balanced", max_iter=2000, random_state=RANDOM_STATE
        ),
        "random_forest": lambda: RandomForestClassifier(
            n_estimators=300, min_samples_leaf=2,
            class_weight="balanced_subsample", n_jobs=-1, random_state=RANDOM_STATE,
        ),
        "mlp": lambda: MLPClassifier(
            hidden_layer_sizes=(64,), max_iter=1000, random_state=RANDOM_STATE,
        ),
    }

    for model_name, factory in model_factories.items():
        model = factory()

        # Scale for LR and MLP
        if model_name in {"logistic_regression", "mlp"}:
            scaler = StandardScaler()
            X_fit = scaler.fit_transform(X_train_full)
            X_eval = scaler.transform(X_test_full)
            model_package = {
                "model": model,
                "scaler": scaler,
                "feature_cols": list(feature_cols),
                "feature_group": group_name,
                "model_name": model_name,
                "train_split": train_split,
            }
        else:
            X_fit = X_train_full
            X_eval = X_test_full
            model_package = {
                "model": model,
                "scaler": None,
                "feature_cols": list(feature_cols),
                "feature_group": group_name,
                "model_name": model_name,
                "train_split": train_split,
            }

        # Class weights for MLP
        if model_name == "mlp":
            weights = compute_sample_weight("balanced", y_train)
            fit_start = time.perf_counter()
            model.fit(X_fit, y_train, sample_weight=weights)
            fit_seconds = time.perf_counter() - fit_start
        else:
            fit_start = time.perf_counter()
            model.fit(X_fit, y_train)
            fit_seconds = time.perf_counter() - fit_start

        # Inference timing
        infer_start = time.perf_counter()
        y_score = model.predict_proba(X_eval)[:, 1]
        infer_seconds = time.perf_counter() - infer_start
        y_pred = (y_score >= 0.5).astype(int)

        metrics = calculate_metrics(y_test, y_pred, y_score)
        metrics.update({
            "feature_group": group_name,
            "feature_set": group_name,
            "feature_count": len(feature_cols),
            "model": model_name,
            "train_split": train_split,
            "test_split": test_split,
            "train_windows": int(train_mask.sum()),
            "test_windows": int(test_mask.sum()),
            "train_positive_share": float(y_train.mean()),
            "test_positive_share": float(y_test.mean()),
            "threshold": 0.5,
            "training_seconds": fit_seconds,
            "inference_seconds": infer_seconds,
            "inference_windows_per_sec": float(len(y_test) / infer_seconds) if infer_seconds > 0 else 0.0,
        })
        results.append(metrics)

        # Persist model + scaler + exact feature_cols whitelist
        safe_name = f"{model_name}_{train_split.replace(' ', '_')}_to_{test_split.replace(' ', '_')}_{group_name}"
        joblib.dump(model_package, models_dir / f"{safe_name}.joblib")

        for i in range(len(y_test)):
            predictions.append({
                "window_uid": str(test_uids[i]),
                "feature_group": group_name,
                "model": model_name,
                "train_split": train_split,
                "test_split": test_split,
                "true_label": int(y_test[i]),
                "predicted_label": int(y_pred[i]),
                "ddos_probability": float(y_score[i]),
            })

    return results, predictions


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train LR/RF/MLP on the validated 30-feature Pipeline B output."
    )
    parser.add_argument("--features-csv", type=Path, required=True,
                        help="Features CSV from extract_features.py (all splits concatenated)")
    parser.add_argument("--results-dir", type=Path, required=True,
                        help="Directory for results CSV, predictions CSV, and saved models")
    args = parser.parse_args()

    features_csv = args.features_csv.resolve()
    if not features_csv.is_file():
        print(f"ERROR: features CSV not found: {features_csv}", file=sys.stderr)
        sys.exit(1)
    results_dir = args.results_dir.resolve()
    results_dir.mkdir(parents=True, exist_ok=True)
    models_dir = results_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    df = load_features(features_csv)
    print(f"Loaded {len(df)} valid windows with splits: {sorted(df['split'].unique())}")
    print(f"Label distribution overall: {df['label'].value_counts().to_dict()}")
    print(f"Label distribution by split:")
    for split in sorted(df["split"].unique()):
        sub = df[df["split"] == split]
        print(f"  {split}: n={len(sub)}, DDoS={int((sub['label']==1).sum())} ({sub['label'].mean()*100:.1f}%)")

    all_results: list[dict[str, Any]] = []
    all_predictions: list[dict[str, Any]] = []

    splits = sorted(df["split"].unique())

    # Two-way capture-day holdout for each feature group
    for group_name, feature_cols in FEATURE_GROUPS.items():
        print(f"\n=== Feature group: {group_name} ({len(feature_cols)} features) ===")
        for i, train_split in enumerate(splits):
            for test_split in splits:
                if train_split == test_split:
                    continue
                print(f"  {train_split} -> {test_split} ...")
                res, preds = train_and_evaluate(df, group_name, feature_cols, train_split, test_split, models_dir)
                all_results.extend(res)
                all_predictions.extend(preds)

    # Save results
    results_df = pd.DataFrame(all_results)
    results_csv = results_dir / "ml_results.csv"
    results_df.to_csv(results_csv, index=False)
    print(f"\nResults saved: {results_csv} ({len(results_df)} rows)")

    predictions_df = pd.DataFrame(all_predictions)
    predictions_csv = results_dir / "ml_predictions.csv"
    predictions_df.to_csv(predictions_csv, index=False)
    print(f"Predictions saved: {predictions_csv} ({len(predictions_df)} rows)")

    # Print summary
    print("\n=== Summary (best F1 per direction/feature group) ===")
    for group_name in FEATURE_GROUPS:
        sub = results_df[results_df["feature_group"] == group_name]
        for _, row in sub.iterrows():
            print(f"  {row['train_split']}->{row['test_split']} | {row['model']:20s} | "
                  f"acc={row['accuracy']:.4f} | F1={row['f1_ddos']:.4f} | "
                  f"FPR={row['fpr']:.4f} | PR-AUC={row['pr_auc']:.4f} | "
                  f"ROC-AUC={row['roc_auc']:.4f} | train_s={row['training_seconds']:.3f}")


if __name__ == "__main__":
    main()
