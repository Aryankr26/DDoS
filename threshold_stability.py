import argparse
from pathlib import Path

import pandas as pd

from evaluate_ablation import FEATURE_GROUPS
from evaluate_models import calculate_metrics, load_dataset, make_features
from tune_thresholds import (
    choose_threshold,
    fit_model,
    make_prediction_rows,
    score_model,
)


FOLD_COUNT = 3
BLOCK_SIZE_FRACTION = 0.2


def run_stability_experiment(data, captures, random_state):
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
            test_rows = ordered.loc[ordered["capture"] == test_capture]
            block_size = int(len(capture_rows) * BLOCK_SIZE_FRACTION)
            initial_fit_size = len(capture_rows) - FOLD_COUNT * block_size

            for fold_index in range(FOLD_COUNT):
                fit_end = initial_fit_size + fold_index * block_size
                validation_end = (
                    len(capture_rows)
                    if fold_index == FOLD_COUNT - 1
                    else fit_end + block_size
                )
                fit_rows = capture_rows.iloc[:fit_end]
                validation_rows = capture_rows.iloc[fit_end:validation_end]
                y_fit = fit_rows["label"].astype("int64")
                y_validation = validation_rows["label"].astype("int64")
                y_test = test_rows["label"].astype("int64")
                if y_fit.nunique() != 2 or y_validation.nunique() != 2:
                    raise ValueError(
                        "Fold %d for capture %s does not contain both classes"
                        % (fold_index + 1, train_capture)
                    )

                x_fit = features.loc[fit_rows.index]
                x_validation = features.loc[validation_rows.index]
                x_test = features.loc[test_rows.index]
                for model_name in ("logistic_regression", "random_forest", "mlp"):
                    model, scaler = fit_model(
                        model_name, x_fit, y_fit, random_state
                    )
                    validation_scores = score_model(
                        model, scaler, x_validation
                    )
                    threshold, validation_balanced_accuracy = choose_threshold(
                        y_validation, validation_scores
                    )
                    test_scores = score_model(model, scaler, x_test)
                    tuned_predictions = (test_scores >= threshold).astype("int64")
                    fixed_predictions = (test_scores >= 0.5).astype("int64")
                    tuned_metrics = calculate_metrics(
                        y_test, tuned_predictions, test_scores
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
                            "validation_block": fold_index + 1,
                            "fit_windows": len(fit_rows),
                            "validation_windows": len(validation_rows),
                            "validation_start": validation_rows[
                                "window_start"
                            ].iloc[0],
                            "validation_end": validation_rows[
                                "window_start"
                            ].iloc[-1],
                            "validation_benign_windows": int(
                                (y_validation == 0).sum()
                            ),
                            "validation_ddos_windows": int(
                                (y_validation == 1).sum()
                            ),
                            "test_windows": len(test_rows),
                            "threshold": threshold,
                            "validation_balanced_accuracy": (
                                validation_balanced_accuracy
                            ),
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

                    validation_prediction_rows = make_prediction_rows(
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
                    validation_prediction_rows["validation_block"] = (
                        fold_index + 1
                    )
                    predictions.append(validation_prediction_rows)

                    test_prediction_rows = make_prediction_rows(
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
                    test_prediction_rows["validation_block"] = fold_index + 1
                    predictions.append(test_prediction_rows)

    results = pd.DataFrame(results)
    grouped = results.groupby(
        ["feature_set", "model", "train_capture"], as_index=False
    )
    summary = grouped.agg(
        folds=("validation_block", "count"),
        threshold_mean=("threshold", "mean"),
        threshold_std=("threshold", "std"),
        threshold_min=("threshold", "min"),
        threshold_max=("threshold", "max"),
        validation_balanced_accuracy_mean=(
            "validation_balanced_accuracy",
            "mean",
        ),
        test_balanced_accuracy_tuned_mean=("tuned_balanced_accuracy", "mean"),
        test_balanced_accuracy_fixed_mean=(
            "fixed_0_5_balanced_accuracy",
            "mean",
        ),
    )
    summary["test_balanced_accuracy_delta_mean"] = (
        summary["test_balanced_accuracy_tuned_mean"]
        - summary["test_balanced_accuracy_fixed_mean"]
    )
    return results, summary, pd.concat(predictions, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Measure threshold stability across expanding chronological "
            "validation blocks."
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
        default=Path("derived/threshold_stability_results.csv"),
    )
    parser.add_argument(
        "--summary",
        type=Path,
        default=Path("derived/threshold_stability_summary.csv"),
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        default=Path("derived/threshold_stability_predictions.csv"),
    )
    parser.add_argument("--random-state", type=int, default=42)
    args = parser.parse_args()

    output_paths = (args.results, args.summary, args.predictions)
    if any(path.exists() for path in output_paths):
        parser.error("Choose output paths that do not already exist")
    data, captures = load_dataset(args.input)
    results, summary, predictions = run_stability_experiment(
        data, captures, args.random_state
    )
    for path in output_paths:
        path.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.results, index=False)
    summary.to_csv(args.summary, index=False)
    predictions.to_csv(args.predictions, index=False)
    print(summary.to_string(index=False))
    print("Fold results: %s" % args.results)
    print("Summary: %s" % args.summary)
    print("Predictions: %s" % args.predictions)


if __name__ == "__main__":
    main()

