#!/usr/bin/env python3
"""Unit and regression tests for train_ml_gpu.py, validate_gpu_results.py, and run_gpu_mlp.slurm."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch

from train_ml_gpu import ALL_PREDICTORS, load_features, resolve_device
from validate_gpu_results import validate_directory


ROOT = Path(__file__).resolve().parents[1]
HANDOVER_DATA = ROOT.parent / "HPC_FINAL_HANDOVER_V2" / "01_ML_READY_DATA"
TRAIN_GPU_PY = ROOT / "python" / "train_ml_gpu.py"
SLURM_GPU = ROOT / "slurm" / "run_gpu_mlp.slurm"
CHECK_SH = ROOT / "scripts" / "check_gpu_env.sh"


def test_cuda_fail_fast_when_unavailable() -> None:
    if torch.cuda.is_available():
        print("[SKIP] test_cuda_fail_fast_when_unavailable (CUDA is available on this host)")
        return
    try:
        resolve_device("cuda")
        raise AssertionError("Expected RuntimeError when --device cuda requested without CUDA")
    except RuntimeError as exc:
        assert "CUDA execution explicitly requested" in str(exc)


def test_nonfinite_rejection() -> None:
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "bad.csv"
        row = {c: 1.0 for c in ALL_PREDICTORS}
        row.update({"window_uid": "u1", "split": "train", "valid": 1, "label": 0})
        row["graph_density"] = np.inf
        pd.DataFrame([row]).to_csv(p, index=False)
        try:
            load_features(p)
            raise AssertionError("Expected ValueError on Inf predictor")
        except ValueError as exc:
            assert "Non-finite" in str(exc)


def test_end_to_end_cpu_train_and_validator_guards() -> None:
    def pick_balanced(path: Path, n_per_class: int = 60) -> pd.DataFrame:
        df = pd.read_csv(path)
        return pd.concat(
            [df[df["label"] == 0].head(n_per_class), df[df["label"] == 1].head(n_per_class)],
            ignore_index=True,
        )

    tr_df = pick_balanced(HANDOVER_DATA / "train_features.csv")
    te_df = pick_balanced(HANDOVER_DATA / "test_features.csv")
    ext_df = pick_balanced(HANDOVER_DATA / "external_features.csv")
    sample_df = pd.concat([tr_df, te_df, ext_df], ignore_index=True)

    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        feat_gz = td_path / "sample.csv.gz"
        sample_df.to_csv(feat_gz, index=False, compression="gzip")
        out_dir = td_path / "cpu_run"

        subprocess.run(
            [
                "python", str(TRAIN_GPU_PY),
                "--features-csv", str(feat_gz),
                "--results-dir", str(out_dir),
                "--device", "cpu",
                "--feature-groups", "combined", "graph_only",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        rep = validate_directory(out_dir, require_cuda=False)
        assert rep["status"] == "PASS"
        assert rep["runs_validated"] == 12  # 2 groups x 6 split directions
        assert rep["device_actual"] == "cpu"

        # 1. Verify --require-cuda rejects a CPU run cleanly
        try:
            validate_directory(out_dir, require_cuda=True)
            raise AssertionError("Validator must reject CPU results when require_cuda=True")
        except AssertionError as exc:
            assert "Expected real CUDA run" in str(exc)

        # 2. Verify tampered checkpoint feature_cols order is caught
        ckpt = next((out_dir / "models").glob("*combined.joblib"))
        pkg = joblib.load(ckpt)
        pkg["feature_cols"] = list(reversed(pkg["feature_cols"]))
        joblib.dump(pkg, ckpt)
        try:
            validate_directory(out_dir, require_cuda=False)
            raise AssertionError("Validator must catch reversed feature_cols order")
        except AssertionError as exc:
            assert "feature_cols mismatch" in str(exc)


def test_slurm_and_probe_static_contracts() -> None:
    for script in (SLURM_GPU, CHECK_SH):
        raw = script.read_bytes()
        assert b"\r\n" not in raw, f"CRLF found in {script.name}"
    txt = SLURM_GPU.read_text(encoding="utf-8")
    for req in (
        "#SBATCH --account=cdacd",
        "#SBATCH --qos=chuk_delhi",
        "#SBATCH --partition=gpu",
        "#SBATCH --gres=gpu:1",
        "--device cuda",
        "--require-cuda",
    ):
        assert req in txt, f"Missing '{req}' in {SLURM_GPU.name}"
    m = re.search(r"--cpus-per-task=(\d+)", txt)
    assert m and int(m.group(1)) <= 10


def main() -> None:
    test_cuda_fail_fast_when_unavailable()
    print("[PASS] cuda_fail_fast_when_unavailable")
    test_nonfinite_rejection()
    print("[PASS] nonfinite_rejection")
    test_end_to_end_cpu_train_and_validator_guards()
    print("[PASS] e2e_pytorch_train_and_validator_guards (12 runs + require_cuda & feature-order checks)")
    test_slurm_and_probe_static_contracts()
    print("[PASS] slurm_and_probe_static_contracts")


if __name__ == "__main__":
    main()
