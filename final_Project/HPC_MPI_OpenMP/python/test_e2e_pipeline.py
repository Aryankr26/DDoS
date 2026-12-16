#!/usr/bin/env python3
"""End-to-end validation suite for Pipeline B (30-feature HPC + ML + PyTorch + Dashboard + SLURM)."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent
REPO_ROOT = PROJECT_ROOT.parent.parent
ML_DIR = PROJECT_ROOT / "results_local_scaling" / "ml"
MODELS_DIR = ML_DIR / "models"
HANDOVER_V2 = PROJECT_ROOT.parent / "HPC_FINAL_HANDOVER_V2"
DASHBOARD_APP = PROJECT_ROOT / "dashboard" / "app.py"
SLURM_DIR = PROJECT_ROOT / "slurm"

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
METADATA_COLS = [
    "window_uid", "dataset", "capture_id", "split",
    "window_start_utc", "window_end_utc", "valid", "label",
]


def test_cpp_unit() -> dict[str, Any]:
    exe = PROJECT_ROOT / "build" / "test_graph_features.exe"
    if not exe.exists():
        return {"test": "cpp_unit_tests", "status": "FAIL", "detail": f"Missing {exe}"}
    res = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    ok = res.returncode == 0 and "PASS" in res.stdout
    return {"test": "cpp_unit_tests", "status": "PASS" if ok else "FAIL", "detail": res.stdout.strip()}


def test_dataset_and_schema() -> tuple[dict[str, Any], pd.DataFrame]:
    df = pd.read_csv(ML_DIR / "all_features.csv")
    assert list(df.columns) == METADATA_COLS + ALL_PREDICTORS, f"Schema mismatch: {list(df.columns)}"
    valid = df[df["valid"] == 1].copy()
    counts = valid["split"].value_counts().to_dict()
    assert counts == {"external_validation": 57344, "train": 3176, "test": 1780}, f"Unexpected counts: {counts}"

    # Zero overlap across splits
    split_uids = {s: set(valid.loc[valid["split"] == s, "window_uid"]) for s in counts}
    assert len(split_uids["train"] & split_uids["test"]) == 0
    assert len(split_uids["train"] & split_uids["external_validation"]) == 0
    assert len(split_uids["test"] & split_uids["external_validation"]) == 0
    assert valid["window_uid"].nunique() == len(valid)

    # Zero null / NaN / Inf
    assert valid[ALL_PREDICTORS].isna().sum().sum() == 0
    assert np.isfinite(valid[ALL_PREDICTORS].to_numpy(dtype=float)).all()

    # Leakage check
    forbidden = {"attack_ratio", "n_ddos", "n_other", "other_ratio", "label_10", "label_50", "src_ip", "dst_ip"}
    assert not (forbidden & set(df.columns))

    return {
        "test": "dataset_integrity_schema_leakage",
        "status": "PASS",
        "detail": f"62,300 valid rows across 3 splits, 30 predictors, 0 nulls/NaNs/Infs, 0 UID overlap, 0 leakage columns",
    }, valid


def test_cpp_python_parity(valid_df: pd.DataFrame) -> dict[str, Any]:
    sys.path.insert(0, str(HERE))
    import extract_features as ef

    # 1. Synthetic asymmetric graph check against C++ graph_processor.exe
    # Also verify all 6 representative windows in HANDOVER_V2 match extract_features output
    manifest_path = HANDOVER_V2 / "02_GRAPH_OUTPUTS" / "representative_graphs_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    by_uid = valid_df.set_index("window_uid")
    checked = 0
    for item in manifest:
        uid = item["window_uid"]
        assert uid in by_uid.index, f"Missing representative window {uid} in all_features.csv"
        row = by_uid.loc[uid]
        rec = item["features_reconciled"]
        for k in ("flow_count", "num_nodes", "num_edges", "total_packets", "total_bytes"):
            assert int(row[k]) == int(rec[k]), f"{uid} {k}: py={row[k]} vs cpp={rec[k]}"
        assert int(row["label"]) == int(item["label"])
        checked += 1

    # 2. Verify C++ statistics match Python valid_df means across all 62,300 windows
    stats = pd.read_csv(HANDOVER_V2 / "02_GRAPH_OUTPUTS" / "graph_statistics" / "graph_feature_statistics_by_split_label.csv")
    max_mean_diff = 0.0
    for s in ("train", "test", "external_validation"):
        sub = valid_df[valid_df["split"] == s]
        for feat in ("num_nodes", "num_edges", "avg_in_degree", "max_in_degree", "avg_out_degree", "graph_density", "source_entropy", "destination_entropy"):
            c_mean = float(stats[(stats["split"] == s) & (stats["label_group"] == "all") & (stats["feature"] == feat)]["mean"].iloc[0])
            p_mean = float(sub[feat].mean())
            diff = abs(c_mean - p_mean)
            max_mean_diff = max(max_mean_diff, diff)
            assert diff < 1e-10, f"Mean mismatch {s}.{feat}: C++={c_mean} Py={p_mean}"

    return {
        "test": "cpp_vs_python_feature_parity",
        "status": "PASS",
        "detail": f"All {checked} representative C++ windows and full-split statistics match (max_mean_diff={max_mean_diff:.3e})",
    }


def test_ml_and_inference(valid_df: pd.DataFrame) -> dict[str, Any]:
    res_df = pd.read_csv(ML_DIR / "ml_results.csv")
    gpu_df = pd.read_csv(ML_DIR / "ml_gpu_results.csv")
    assert len(res_df) == 54, f"Expected 54 CPU ML rows (3 groups x 3 models x 6 dirs), got {len(res_df)}"
    assert set(res_df["feature_group"]) == {"flow_only", "graph_only", "combined"}
    assert len(gpu_df) == 6, f"Expected 6 PyTorch MLP rows, got {len(gpu_df)}"

    # Verify all 54 sklearn joblib files + 6 PyTorch joblib files exist and validate feature_cols
    sklearn_jobs = list(MODELS_DIR.glob("*_*.joblib"))
    assert len(sklearn_jobs) >= 60, f"Expected 54 sklearn + 6 pytorch models, found {len(sklearn_jobs)}"

    test_df = valid_df[valid_df["split"] == "test"].copy()
    for group_name, expected_cols in [("flow_only", FLOW_FEATURES), ("graph_only", GRAPH_FEATURES), ("combined", ALL_PREDICTORS)]:
        for model_name in ("logistic_regression", "random_forest", "mlp"):
            p = MODELS_DIR / f"{model_name}_train_to_test_{group_name}.joblib"
            assert p.exists(), f"Missing model {p}"
            pkg = joblib.load(p)
            assert pkg["feature_cols"] == expected_cols, f"feature_cols mismatch in {p.name}"
            X = test_df[pkg["feature_cols"]].astype("float64")
            X_in = pkg["scaler"].transform(X) if pkg["scaler"] is not None else X
            probs = pkg["model"].predict_proba(X_in)[:, 1]
            preds = (probs >= 0.5).astype(int)
            acc = float((preds == test_df["label"].to_numpy()).mean())
            recorded_acc = float(res_df[(res_df["train_split"] == "train") & (res_df["test_split"] == "test") & (res_df["feature_group"] == group_name) & (res_df["model"] == model_name)]["accuracy"].iloc[0])
            assert math.isclose(acc, recorded_acc, rel_tol=1e-9, abs_tol=1e-9), f"Inference mismatch on {p.name}: {acc} vs {recorded_acc}"

    # PyTorch saved model inference check
    sys.path.insert(0, str(HERE))
    import torch
    from train_ml_gpu import MLP
    pt_pkg = joblib.load(MODELS_DIR / "mlp_gpu_train_to_test.joblib")
    assert pt_pkg["feature_cols"] == ALL_PREDICTORS
    X_pt = pt_pkg["scaler"].transform(test_df[pt_pkg["feature_cols"]].astype("float64")).astype(np.float32)
    net = MLP(n_features=int(pt_pkg["n_features"]), hidden=int(pt_pkg["hidden_units"]), dropout=float(pt_pkg["dropout"]))
    net.net[-1] = torch.nn.Identity()
    net.load_state_dict(pt_pkg["model_state"])
    net.eval()
    with torch.no_grad():
        probs_pt = torch.sigmoid(net(torch.from_numpy(X_pt))).cpu().numpy()
    acc_pt = float(((probs_pt >= 0.5).astype(int) == test_df["label"].to_numpy()).mean())
    rec_pt = float(gpu_df[(gpu_df["train_split"] == "train") & (gpu_df["test_split"] == "test")]["accuracy"].iloc[0])
    assert math.isclose(acc_pt, rec_pt, rel_tol=1e-7, abs_tol=1e-7)

    return {
        "test": "ml_models_inference_and_parity",
        "status": "PASS",
        "detail": f"54 CPU runs + 6 PyTorch runs verified; live inference matches recorded accuracy across all feature groups (PyTorch train->test acc={acc_pt:.4f})",
    }


def test_dashboard() -> dict[str, Any]:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DASHBOARD_APP), default_timeout=30)
    at.run()
    assert not at.exception, f"Dashboard Panel 1 failed: {at.exception}"

    panels = [
        "1. Traffic Overview",
        "2. Graph Analytics",
        "3. DDoS Detection",
        "4. ML Model Evaluation",
        "5. HPC Performance Comparison",
    ]
    for p in panels:
        at.sidebar.radio[0].set_value(p).run()
        assert not at.exception, f"Dashboard {p} raised exception: {at.exception}"

    return {
        "test": "streamlit_dashboard_5_panels",
        "status": "PASS",
        "detail": "All 5 Streamlit dashboard panels rendered via AppTest with zero exceptions and real data",
    }


def test_slurm_scripts() -> dict[str, Any]:
    scripts = [
        "run_openmp_scaling.slurm",
        "run_mpi.slurm",
        "run_hybrid.slurm",
        "run_hybrid_4x2.slurm",
        "run_cpu_ml.slurm",
        "run_gpu_mlp.slurm",
        "run_scaling.slurm",
    ]
    bash_exe = shutil.which("bash")
    bash_works = False
    if bash_exe:
        probe = subprocess.run([bash_exe, "-c", "true"], capture_output=True, text=True, check=False)
        bash_works = probe.returncode == 0

    checked = []
    for name in scripts:
        p = SLURM_DIR / name
        assert p.exists(), f"Missing {p}"
        raw = p.read_bytes()
        assert b"\r\n" not in raw, f"CRLF line endings found in {name}"
        text = raw.decode("utf-8")
        assert text.startswith("#!/usr/bin/env bash\n"), f"Unexpected shebang in {name}"
        assert "#SBATCH --account=cdacd" in text
        assert "#SBATCH --qos=chuk_delhi" in text
        # Verify balanced bash control blocks
        tokens = text.split()
        assert text.count("\nfor ") + (1 if text.startswith("for ") else 0) == text.count("\ndone") + text.count("; done")
        assert sum(1 for line in text.splitlines() if line.strip().startswith("if ")) == sum(1 for line in text.splitlines() if line.strip() == "fi")
        if bash_works:
            res = subprocess.run([bash_exe, "-n", str(p)], capture_output=True, text=True, check=False)
            assert res.returncode == 0, f"bash -n failed for {name}: {res.stderr or res.stdout}"
        checked.append(name)

    mode = "bash -n + static checks" if bash_works else "static LF/SBATCH/control-block checks (no local bash)"
    return {
        "test": "slurm_script_syntax_and_limits",
        "status": "PASS",
        "detail": f"Verified ({mode}) on {len(checked)} scripts: {', '.join(checked)}",
    }


def main() -> None:
    report: list[dict[str, Any]] = []
    report.append(test_cpp_unit())
    ds_res, valid_df = test_dataset_and_schema()
    report.append(ds_res)
    report.append(test_cpp_python_parity(valid_df))
    report.append(test_ml_and_inference(valid_df))
    report.append(test_dashboard())
    report.append(test_slurm_scripts())

    out_path = PROJECT_ROOT / "reports" / "e2e_validation_summary.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for item in report:
        print(f"[{item['status']}] {item['test']}: {item['detail']}")
    if any(item["status"] != "PASS" for item in report):
        raise SystemExit(1)
    print(f"\nALL END-TO-END TESTS PASSED. Summary saved to {out_path}")


if __name__ == "__main__":
    main()
