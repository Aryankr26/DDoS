import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_curve
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

from evaluate_ablation import FEATURE_GROUPS
from evaluate_models import (
    calculate_metrics,
    load_dataset,
    make_features,
    model_factories,
)


TRAIN_FRACTION = 0.8


def choose_threshold(y_true, y_score):
    false_positive_rate, true_positive_rate, thresholds = roc_curve(
        y_true, y_score, drop_intermediate=False
    )
    balanced_accuracy = (
        true_positive_rate + 1.0 - false_positive_rate
    ) / 2.0
    best_accuracy = float(balanced_accuracy.max())
    candidates = thresholds[
        np.isclose(balanced_accuracy, best_accuracy, rtol=0.0, atol=1e-12)
        & np.isfinite(thresholds)
    ]
    threshold = min(candidates, key=lambda value: (abs(value - 0.5), -value))
    return float(threshold), best_accuracy


def fit_model(model_name, x_train, y_train, random_state):
    model = model_factories(random_state)[model_name]()
    scaler = None
    x_fit = x_train
    if model_name in {"logistic_regression", "mlp"}:
        scaler = StandardScaler()
        x_fit = scaler.fit_transform(x_train)

    if isinstance(model, MLPClassifier):
        weights = compute_sample_weight("balanced", y_train)
        model.fit(x_fit, y_train, sample_weight=weights)
    else:
        model.fit(x_fit, y_train)
    return model, scaler


def score_model(model, scaler, features):
    x_eval = scaler.transform(features) if scaler is not None else features
    return model.predict_proba(x_eval)[:, 1]


def make_prediction_rows(
    feature_set,
    model_name,
    train_capture,
    test_capture,
    split,
    frame,
    labels,
    scores,
    threshold,
):
    return pd.DataFrame(
        {
            "feature_set": feature_set,
            "model": model_name,
            "train_capture": train_capture,
            "test_capture": test_capture,
            "split": split,
            "capture": frame["capture"].to_numpy(),
            "window_start": frame["window_start"].to_numpy(),
            "label": labels.to_numpy(),
            "ddos_probability": scores,
            "threshold": threshold,
            "predicted_label": (scores >= threshold).astype("int64"),
            "predicted_label_0_5": (scores >= 0.5).astype("int64"),
        }
    )


def run_threshold_experiment(data, captures, random_state):
    ordered = data.copy()
    ordered["window_start"] = pd.to_datetime(
        ordered["window_start"], errors="raise"
    )
    results = []
    predictions = []

    for feature_set, feature_columns in FEATURE_GROUPS.items():
        features = make_features(ordered, feature_columns)
        for train_capture, test_capture in (
            (captures[0], captures[1]),
            (captures[1], captures[0]),
        ):
            capture_rows = ordered.loc[ordered["capture"] == train_capture]
            capture_rows = capture_rows.sort_values("window_start", kind="stable")
            split_index = int(len(capture_rows) * TRAIN_FRACTION)
            fit_rows = capture_rows.iloc[:split_index]
            validation_rows = capture_rows.iloc[split_index:]
            test_rows = ordered.loc[ordered["capture"] == test_capture]

            y_fit = fit_rows["label"].astype("int64")
            y_validation = validation_rows["label"].astype("int64")
            y_test = test_rows["label"].astype("int64")
            if y_fit.nunique() != 2 or y_validation.nunique() != 2:
                raise ValueError(
                    "Chronological split for %s does not contain both classes"
                    % train_capture
                )

            x_fit = features.loc[fit_rows.index]
            x_validation = features.loc[validation_rows.index]
            x_test = features.loc[test_rows.index]

            for model_name in model_factories(random_state):
                model, scaler = fit_model(
                    model_name, x_fit, y_fit, random_state
                )
                validation_scores = score_model(model, scaler, x_validation)
                threshold, validation_balanced_accuracy = choose_threshold(
                    y_validation, validation_scores
                )
                test_scores = score_model(model, scaler, x_test)
                test_predictions = (test_scores >= threshold).astype("int64")
                fixed_predictions = (test_scores >= 0.5).astype("int64")
                tuned_metrics = calculate_metrics(
                    y_test, test_predictions, test_scores
                )
                fixed_metrics = calculate_metrics(
                    y_test, fixed_predictions, test_scores
                )

                results.append(
                    {
                        "feature_set": feature_set,
                        "model": model_name,
                        "train_capture": train_capture,
                        "test_capture": test_capture,
                        "fit_windows": len(fit_rows),
                        "validation_windows": len(validation_rows),
                        "test_windows": len(test_rows),
                        "validation_positive_share": float(y_validation.mean()),
                        "test_positive_share": float(y_test.mean()),
                        "threshold": threshold,
                        "validation_balanced_accuracy": validation_balanced_accuracy,
                        **{
                            "tuned_" + key: value
                            for key, value in tuned_metrics.items()
                        },
                        **{
                            "fixed_0_5_" + key: value
                            for key, value in fixed_metrics.items()
                        },
                    }
                )

                predictions.append(
                    make_prediction_rows(
                        feature_set,
                        model_name,
                        train_capture,
                        test_capture,
                        "validation",
                        validation_rows,
                        y_validation,
                        validation_scores,
                        threshold,
                    )
                )
                predictions.append(
                    make_prediction_rows(
                        feature_set,
                        model_name,
                        train_capture,
                        test_capture,
                        "test",
                        test_rows,
                        y_test,
                        test_scores,
                        threshold,
                    )
                )

    return pd.DataFrame(results), pd.concat(predictions, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Tune thresholds on the last 20% of each training capture, "
            "then evaluate on the other capture."
        )
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("derived/graph_windows.csv"),
    )
    parser.add_argument(
        "--results",
        type=Path,
        default=Path("derived/threshold_results.csv"),
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        default=Path("derived/threshold_predictions.csv"),
    )
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    if args.results.exists() or args.predictions.exists():
        parser.error("Choose output paths that do not already exist")
    data, captures = load_dataset(args.input)
    results, predictions = run_threshold_experiment(
        data, captures, args.random_state
    )
    args.results.parent.mkdir(parents=True, exist_ok=True)
    args.predictions.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.results, index=False)
    predictions.to_csv(args.predictions, index=False)
    columns = [
        "feature_set",
        "model",
        "train_capture",
        "test_capture",
        "threshold",
        "validation_balanced_accuracy",
        "tuned_balanced_accuracy",
        "fixed_0_5_balanced_accuracy",
        "tuned_average_precision",
        "fixed_0_5_average_precision",
    ]
    print(results[columns].to_string(index=False))
    print("Results: %s" % args.results)
    print("Predictions: %s" % args.predictions)


if __name__ == "__main__":
    main()

