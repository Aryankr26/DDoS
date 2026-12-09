import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import sklearn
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


METADATA_COLUMNS = {"capture", "window_start", "label"}
LOG_FEATURES = {
    "flow_count",
    "source_ip_count",
    "destination_ip_count",
    "node_count",
    "directed_edge_count",
    "max_out_degree",
    "max_in_degree",
    "max_edge_flow_count",
    "max_destination_flow_count",
    "total_packets",
    "total_bytes",
    "mean_flow_duration",
}


def load_dataset(path):
    data = pd.read_csv(path)
    required = METADATA_COLUMNS | LOG_FEATURES | {
        "max_edge_flow_share",
        "max_edge_packet_share",
        "max_edge_byte_share",
        "max_destination_flow_share",
    }
    missing = required.difference(data.columns)
    if missing:
        raise ValueError("Dataset is missing columns: %s" % ", ".join(sorted(missing)))
    if data.empty:
        raise ValueError("Dataset has no windows")
    if data.duplicated(["capture", "window_start"]).any():
        raise ValueError("Dataset contains duplicate capture/window rows")
    if not data["label"].isin([0, 1]).all():
        raise ValueError("Labels must be binary values 0 or 1")
    if data[list(LOG_FEATURES)].lt(0).any().any():
        raise ValueError("Log-transformed features must be non-negative")
    if not np.isfinite(data[list(required - METADATA_COLUMNS)].to_numpy()).all():
        raise ValueError("Model features contain missing or non-finite values")

    captures = sorted(data["capture"].unique())
    if len(captures) != 2:
        raise ValueError("Expected exactly two captures; found %d" % len(captures))
    for capture in captures:
        if data.loc[data["capture"] == capture, "label"].nunique() != 2:
            raise ValueError("Capture %s does not contain both classes" % capture)
    return data, captures


def make_features(frame, feature_columns):
    features = frame[feature_columns].astype("float64").copy()
    for column in LOG_FEATURES.intersection(feature_columns):
        features[column] = np.log1p(features[column])
    return features


def calculate_metrics(y_true, y_pred, y_score):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    specificity = tn / (tn + fp) if tn + fp else 0.0
    return {
        "accuracy": accuracy_score(y_true, y_pred),
        "balanced_accuracy": balanced_accuracy_score(y_true, y_pred),
        "precision_ddos": precision_score(y_true, y_pred, zero_division=0),
        "recall_ddos": recall_score(y_true, y_pred, zero_division=0),
        "f1_ddos": f1_score(y_true, y_pred, zero_division=0),
        "specificity_benign": specificity,
        "roc_auc": roc_auc_score(y_true, y_score),
        "average_precision": average_precision_score(y_true, y_score),
        "mcc": matthews_corrcoef(y_true, y_pred),
        "true_negative": int(tn),
        "false_positive": int(fp),
        "false_negative": int(fn),
        "true_positive": int(tp),
    }


def model_factories(random_state):
    return {
        "logistic_regression": lambda: LogisticRegression(
            class_weight="balanced",
            max_iter=2000,
            random_state=random_state,
        ),
        "random_forest": lambda: RandomForestClassifier(
            n_estimators=300,
            min_samples_leaf=2,
            class_weight="balanced_subsample",
            n_jobs=-1,
            random_state=random_state,
        ),
        "mlp": lambda: MLPClassifier(
            hidden_layer_sizes=(64,),
            max_iter=1000,
            random_state=random_state,
        ),
    }


def run_experiment(data, captures, random_state, feature_groups=None):
    if feature_groups is None:
        feature_groups = {
            "combined": sorted(set(data.columns) - METADATA_COLUMNS)
        }
    results = []
    predictions = []

    for feature_set, feature_columns in feature_groups.items():
        missing = set(feature_columns).difference(data.columns)
        if missing:
            raise ValueError(
                "Feature set %s contains unknown columns: %s"
                % (feature_set, ", ".join(sorted(missing)))
            )
        if set(feature_columns) & METADATA_COLUMNS:
            raise ValueError("Metadata or label columns cannot be model features")
        transformed = make_features(data, feature_columns)

        for train_capture, test_capture in (
            (captures[0], captures[1]),
            (captures[1], captures[0]),
        ):
            train_mask = data["capture"].eq(train_capture)
            test_mask = data["capture"].eq(test_capture)
            x_train = transformed.loc[train_mask]
            x_test = transformed.loc[test_mask]
            y_train = data.loc[train_mask, "label"].astype("int64")
            y_test = data.loc[test_mask, "label"].astype("int64")

            for model_name, factory in model_factories(random_state).items():
                model = factory()
                x_fit = x_train
                x_eval = x_test
                if model_name in {"logistic_regression", "mlp"}:
                    scaler = StandardScaler()
                    x_fit = scaler.fit_transform(x_train)
                    x_eval = scaler.transform(x_test)

                if model_name == "mlp":
                    weights = compute_sample_weight("balanced", y_train)
                    model.fit(x_fit, y_train, sample_weight=weights)
                else:
                    model.fit(x_fit, y_train)

                y_score = model.predict_proba(x_eval)[:, 1]
                y_pred = (y_score >= 0.5).astype("int64")
                metrics = calculate_metrics(y_test, y_pred, y_score)
                results.append(
                    {
                        "feature_set": feature_set,
                        "model": model_name,
                        "train_capture": train_capture,
                        "test_capture": test_capture,
                        "train_windows": int(train_mask.sum()),
                        "test_windows": int(test_mask.sum()),
                        "train_positive_share": float(y_train.mean()),
                        "test_positive_share": float(y_test.mean()),
                        "threshold": 0.5,
                        "iterations": getattr(model, "n_iter_", None),
                        **metrics,
                    }
                )

                predictions.append(
                    pd.DataFrame(
                        {
                            "feature_set": feature_set,
                            "model": model_name,
                            "train_capture": train_capture,
                            "test_capture": test_capture,
                            "capture": data.loc[test_mask, "capture"].to_numpy(),
                            "window_start": data.loc[
                                test_mask, "window_start"
                            ].to_numpy(),
                            "label": y_test.to_numpy(),
                            "predicted_label": y_pred,
                            "ddos_probability": y_score,
                        }
                    )
                )

    return pd.DataFrame(results), pd.concat(predictions, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate baseline classifiers with two-way capture-day holdout."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("derived/graph_windows.csv"),
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=Path("derived/cross_capture_results.csv"),
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        default=Path("derived/cross_capture_predictions.csv"),
    )
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    if args.results.exists() or args.predictions.exists():
        parser.error("Choose output paths that do not already exist")
    data, captures = load_dataset(args.input)
    results, predictions = run_experiment(data, captures, args.random_state)
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.predictions.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.results, index=False)
    predictions.to_csv(args.predictions, index=False)
    print("scikit-learn=%s" % sklearn.__version__)
    print("Model features: %s" % ", ".join(sorted(set(data.columns) - METADATA_COLUMNS)))
    print(results.to_string(index=False))
    print("Results: %s" % args.results)
    print("Predictions: %s" % args.predictions)


if __name__ == "__main__":
    main()
