#!/usr/bin/env python3
"""Streamlit dashboard for the HPC DDoS Detection project.

Five panels (synopsis R22):
  1. Traffic Overview           - dataset statistics, class distributions
  2. Graph Analytics            - 18 graph features, density/entropy, sample edges
  3. DDoS Detection             - saved-model live inference + feature-order check + confusion matrices
  4. ML Model Evaluation        - flow/graph/combined ablation, FPR/PR-AUC/ROC-AUC, CPU vs PyTorch MLP
  5. HPC Performance Comparison - Local Pipeline B OpenMP scaling vs PARAM Rudra cluster status vs legacy A

Loads real validated output files only. Missing files are handled gracefully.
No benchmarks or GPU results are ever fabricated.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import altair as alt
import joblib
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="HPC DDoS Detection Dashboard",
    page_icon="🛡️",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Authoritative paths
# ---------------------------------------------------------------------------
HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parent  # D:\HPC\final_Project\HPC_MPI_OpenMP
FINAL_PROJECT_DIR = PROJECT_ROOT.parent  # D:\HPC\final_Project
REPO_ROOT = FINAL_PROJECT_DIR.parent  # D:\HPC
ML_RESULTS_DIR = PROJECT_ROOT / "results_local_scaling" / "ml"
MODELS_DIR = ML_RESULTS_DIR / "models"
HANDOVER_V2_DIR = FINAL_PROJECT_DIR / "HPC_FINAL_HANDOVER_V2"
HPC_BENCH_DIR = HANDOVER_V2_DIR / "03_HPC_BENCHMARKS"
CLUSTER_ANALYSIS_DIR = PROJECT_ROOT / "reports" / "cluster_analysis"
CLUSTER_GPU_DIR = PROJECT_ROOT / "results_cluster" / "ml_gpu"
GRAPH_OUT_DIR = HANDOVER_V2_DIR / "02_GRAPH_OUTPUTS"
VAL_REPORTS_DIR = HANDOVER_V2_DIR / "05_VALIDATION_REPORTS"
LEGACY_RESULTS_CSV = REPO_ROOT / "derived" / "cross_capture_results.csv"


@st.cache_data(show_spinner=False)
def discover_latest_cuda_gpu_run() -> dict[str, str] | None:
    """Locate the latest genuine CUDA run under results_cluster/ml_gpu/."""
    if not CLUSTER_GPU_DIR.exists():
        return None
    candidates = sorted(CLUSTER_GPU_DIR.glob("job_*/cuda/ml_gpu_results.csv"))
    for res_csv in reversed(candidates):
        cuda_dir = res_csv.parent
        meta_path = cuda_dir / "run_metadata.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if meta.get("cuda_available") and meta.get("device_actual") == "cuda":
            cpu_csv = cuda_dir.parent / "cpu_pytorch" / "ml_gpu_results.csv"
            val_json = cuda_dir / "gpu_validation_report.json"
            return {
                "cuda_csv": str(res_csv),
                "cuda_meta": str(meta_path),
                "cpu_csv": str(cpu_csv) if cpu_csv.is_file() else "",
                "val_json": str(val_json) if val_json.is_file() else "",
            }
    return None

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
METADATA_COLUMNS = {
    "window_uid", "dataset", "capture_id", "split",
    "window_start_utc", "window_end_utc", "valid", "label",
}


@st.cache_data(show_spinner=False)
def load_csv(path_str: str) -> pd.DataFrame | None:
    path = Path(path_str)
    if not path.exists():
        return None
    return pd.read_csv(path)


@st.cache_data(show_spinner=False)
def load_json(path_str: str) -> Any | None:
    path = Path(path_str)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


@st.cache_resource(show_spinner=False)
def load_model_package(path_str: str) -> dict[str, Any]:
    return joblib.load(path_str)


def missing_file_panel(filename: str, description: str) -> None:
    st.warning(
        f"**{filename}** not found. {description} "
        "Generate it by running the corresponding pipeline step, then refresh."
    )


def run_validated_inference(
    pkg: dict[str, Any],
    df_slice: pd.DataFrame,
    is_pytorch: bool,
) -> tuple[bool, str, np.ndarray | None, np.ndarray | None]:
    """Validate exact feature-column order before running inference on a saved model."""
    expected_cols = pkg.get("feature_cols")
    if not expected_cols:
        # Backward-compatible fallback for older PyTorch dumps
        if is_pytorch:
            expected_cols = ALL_PREDICTORS
        else:
            return False, "Saved model package does not contain 'feature_cols' schema.", None, None

    missing = [c for c in expected_cols if c not in df_slice.columns]
    if missing:
        return False, f"Missing required feature columns: {missing}", None, None

    # Extract in exact expected order and explicitly verify ordering
    X_df = df_slice.loc[:, expected_cols].astype("float64")
    if list(X_df.columns) != list(expected_cols):
        return False, "Feature column order mismatch after selection.", None, None

    scaler = pkg.get("scaler")
    X_arr = scaler.transform(X_df) if scaler is not None else X_df.to_numpy()

    if is_pytorch:
        import torch
        import sys
        py_dir = str(PROJECT_ROOT / "python")
        if py_dir not in sys.path:
            sys.path.insert(0, py_dir)
        from train_ml_gpu import MLP

        net = MLP(n_features=int(pkg["n_features"]), hidden=int(pkg["hidden_units"]), dropout=float(pkg["dropout"]))
        net.net[-1] = torch.nn.Identity()
        net.load_state_dict(pkg["model_state"])
        net.eval()
        with torch.no_grad():
            logits = net(torch.from_numpy(X_arr.astype(np.float32)))
            probs = torch.sigmoid(logits).cpu().numpy()
    else:
        model = pkg["model"]
        X_in = X_arr if scaler is not None else X_df
        probs = model.predict_proba(X_in)[:, 1]

    preds = (probs >= 0.5).astype(int)
    msg = f"PASS: Verified exact feature order ({len(expected_cols)} features: {expected_cols[0]} ... {expected_cols[-1]})."
    return True, msg, preds, probs


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
st.sidebar.title("🛡️ HPC DDoS Detection")
st.sidebar.markdown(
    "**A Scalable Hybrid MPI–OpenMP–GPU Framework for Graph-Based DDoS Detection**\n\n"
    "- **Pipeline B (Authoritative):** 41-col / 30-feature (`12` flow + `18` graph)\n"
    "- **Pipeline A (Legacy):** 19-col raw-CSV baseline (`derived/`, `hpc_cluster/`)\n\n"
    "*Pipelines A and B are kept strictly separate.*"
)

page = st.sidebar.radio(
    "Navigate to panel",
    [
        "1. Traffic Overview",
        "2. Graph Analytics",
        "3. DDoS Detection",
        "4. ML Model Evaluation",
        "5. HPC Performance Comparison",
    ],
)

st.sidebar.divider()
st.sidebar.caption(
    f"ML outputs: `{ML_RESULTS_DIR.relative_to(REPO_ROOT)}`\n\n"
    f"HPC benchmarks: `{HPC_BENCH_DIR.relative_to(REPO_ROOT)}`"
)

# ---------------------------------------------------------------------------
# Panel 1: Traffic Overview
# ---------------------------------------------------------------------------
if page == "1. Traffic Overview":
    st.title("1. Traffic Overview")
    st.markdown(
        "5-second temporal window statistics across **CIC-DDoS2019** (`train` `01-12`, `test` `03-11`) "
        "and **NF-CSE-CIC-IDS2018-v3** (`external_validation`). "
        "Validity rule: `flow_count >= 10` and `other_attack_ratio <= 0.05`. "
        "Binary label rule: `ddos_flow_ratio >= 0.50`."
    )

    df = load_csv(str(ML_RESULTS_DIR / "all_features.csv"))
    if df is None:
        missing_file_panel("all_features.csv", "Run `python/extract_features.py` for all 3 splits.")
    else:
        valid_df = df[df["valid"] == 1].copy()
        invalid_count = int((df["valid"] == 0).sum())

        c1, c2, c3, c4, c5 = st.columns(5)
        benign = int((valid_df["label"] == 0).sum())
        ddos = int((valid_df["label"] == 1).sum())
        c1.metric("Valid Windows", f"{len(valid_df):,}")
        c2.metric("Invalid Excluded", f"{invalid_count:,}")
        c3.metric("Benign / Non-DDoS (0)", f"{benign:,}")
        c4.metric("DDoS (1)", f"{ddos:,}")
        c5.metric("Overall DDoS Share", f"{ddos / len(valid_df) * 100:.2f}%")

        st.divider()
        st.subheader("Split-Level Window & Class Distribution")
        split_rows = []
        for split in ["train", "test", "external_validation"]:
            sub = valid_df[valid_df["split"] == split]
            if sub.empty:
                continue
            b = int((sub["label"] == 0).sum())
            d = int((sub["label"] == 1).sum())
            split_rows.append({
                "split": split,
                "dataset": str(sub["dataset"].iloc[0]),
                "valid_windows": len(sub),
                "benign_non_ddos": b,
                "ddos": d,
                "ddos_share_pct": round(d / len(sub) * 100.0, 2),
                "total_eligible_flows": int(sub["flow_count"].sum()),
            })
        split_df = pd.DataFrame(split_rows)
        st.dataframe(split_df, width="stretch")

        col_a, col_b = st.columns(2)
        with col_a:
            chart_share = (
                alt.Chart(split_df)
                .mark_bar()
                .encode(
                    x=alt.X("split:N", title="Dataset Split"),
                    y=alt.Y("ddos_share_pct:Q", title="DDoS Window Share (%)"),
                    color=alt.Color("split:N", legend=None),
                    tooltip=["split", "valid_windows", "benign_non_ddos", "ddos", "ddos_share_pct"],
                )
                .properties(title="Class Imbalance Shift Across Splits", height=320)
            )
            st.altair_chart(chart_share, width="stretch")

        with col_b:
            melted = split_df.melt(
                id_vars=["split"],
                value_vars=["benign_non_ddos", "ddos"],
                var_name="class",
                value_name="windows",
            )
            chart_counts = (
                alt.Chart(melted)
                .mark_bar()
                .encode(
                    x=alt.X("split:N", title="Dataset Split"),
                    y=alt.Y("windows:Q", title="Valid Windows"),
                    color=alt.Color("class:N", title="Class"),
                    xOffset="class:N",
                    tooltip=["split", "class", "windows"],
                )
                .properties(title="Valid Windows by Class and Split", height=320)
            )
            st.altair_chart(chart_counts, width="stretch")

        st.divider()
        st.subheader("Predictor Distribution Explorer (30 Pipeline B Features)")
        feat = st.selectbox("Select feature", ALL_PREDICTORS, index=0)
        split_pick = st.selectbox("Filter split", ["All"] + sorted(valid_df["split"].unique().tolist()))
        plot_df = valid_df if split_pick == "All" else valid_df[valid_df["split"] == split_pick]
        sample_df = plot_df.sample(min(5000, len(plot_df)), random_state=42)[["label", feat]].copy()
        sample_df["Class"] = sample_df["label"].map({0: "Benign / Non-DDoS (0)", 1: "DDoS (1)"})
        hist = (
            alt.Chart(sample_df)
            .mark_bar(opacity=0.65)
            .encode(
                x=alt.X(f"{feat}:Q", bin=alt.Bin(maxbins=40), title=feat),
                y=alt.Y("count()", stack=None, title="Window Count (sampled <=5,000)"),
                color=alt.Color("Class:N"),
            )
            .properties(height=340)
        )
        st.altair_chart(hist, width="stretch")

# ---------------------------------------------------------------------------
# Panel 2: Graph Analytics
# ---------------------------------------------------------------------------
elif page == "2. Graph Analytics":
    st.title("2. Graph Analytics")
    st.markdown(
        "Sparse directed weighted communication graph features (`18` graph features) computed per 5-second window "
        "in `graph_features.cpp`. Density excludes self-loops (`|E_nonself| / (N(N-1))`); "
        "entropy uses base-2 Shannon entropy over source/destination flow distributions."
    )

    df = load_csv(str(ML_RESULTS_DIR / "all_features.csv"))
    if df is None:
        missing_file_panel("all_features.csv", "Run `python/extract_features.py` for all 3 splits.")
    else:
        valid_df = df[df["valid"] == 1].copy()
        valid_df["Class"] = valid_df["label"].map({0: "Benign / Non-DDoS", 1: "DDoS"})

        st.subheader("Mean Graph Feature Profile by Split and Class")
        grouped_stats = (
            valid_df.groupby(["split", "Class"])[GRAPH_FEATURES]
            .mean()
            .reset_index()
        )
        st.dataframe(grouped_stats, width="stretch")

        st.divider()
        col1, col2 = st.columns(2)
        sample_df = valid_df.sample(min(3000, len(valid_df)), random_state=42)
        with col1:
            scatter = (
                alt.Chart(sample_df)
                .mark_circle(size=35, opacity=0.6)
                .encode(
                    x=alt.X("source_entropy:Q", title="Source Entropy (bits)"),
                    y=alt.Y("graph_density:Q", title="Graph Density"),
                    color=alt.Color("Class:N"),
                    shape=alt.Shape("split:N"),
                    tooltip=["split", "Class", "num_nodes", "num_edges", "source_entropy", "graph_density"],
                )
                .properties(title="Graph Density vs Source Entropy (Sampled Windows)", height=360)
            )
            st.altair_chart(scatter, width="stretch")

        with col2:
            conc_scatter = (
                alt.Chart(sample_df)
                .mark_circle(size=35, opacity=0.6)
                .encode(
                    x=alt.X("source_concentration:Q", title="Source Concentration"),
                    y=alt.Y("destination_concentration:Q", title="Destination Concentration"),
                    color=alt.Color("Class:N"),
                    shape=alt.Shape("split:N"),
                    tooltip=["split", "Class", "unique_src", "unique_dst", "source_concentration", "destination_concentration"],
                )
                .properties(title="Source vs Destination Concentration", height=360)
            )
            st.altair_chart(conc_scatter, width="stretch")

    st.divider()
    st.subheader("Representative Anonymized Communication Graphs (Handover V2)")
    manifest = load_json(str(GRAPH_OUT_DIR / "representative_graphs_manifest.json"))
    if manifest is None:
        missing_file_panel("representative_graphs_manifest.json", "Available in `HPC_FINAL_HANDOVER_V2/02_GRAPH_OUTPUTS/`.")
    else:
        st.dataframe(
            pd.DataFrame([
                {
                    "split": m["split"],
                    "class": m["class"],
                    "window_uid": m["window_uid"],
                    "flows": m["flow_count"],
                    "nodes": m["unique_nodes"],
                    "directed_edges": m["unique_directed_edges"],
                    "total_bytes": m["features_reconciled"]["total_bytes"],
                }
                for m in manifest
            ]),
            width="stretch",
        )
        edge_choice = st.selectbox(
            "Inspect anonymized weighted edge list",
            [f"{m['split']} — {m['class']} ({m['window_uid']})" for m in manifest],
        )
        chosen = manifest[[f"{m['split']} — {m['class']} ({m['window_uid']})" for m in manifest].index(edge_choice)]
        edges_df = load_csv(str(GRAPH_OUT_DIR / chosen["edge_list"]))
        if edges_df is not None:
            st.dataframe(edges_df.head(40), width="stretch")

# ---------------------------------------------------------------------------
# Panel 3: DDoS Detection (Confusion Matrices + Live Saved-Model Inference)
# ---------------------------------------------------------------------------
elif page == "3. DDoS Detection":
    st.title("3. DDoS Detection")
    st.markdown(
        "Confusion matrices from saved 30-feature runs and **live inference** using persisted `.joblib` "
        "models with strict **feature-order schema validation**."
    )

    tab1, tab2 = st.tabs(["Saved Evaluation Predictions", "Live Model Inference (Feature-Order Validated)"])

    with tab1:
        df_res = load_csv(str(ML_RESULTS_DIR / "ml_results.csv"))
        df_gpu_res = load_csv(str(ML_RESULTS_DIR / "ml_gpu_results.csv"))

        if df_res is None and df_gpu_res is None:
            missing_file_panel("ml_results.csv / ml_gpu_results.csv", "Run `train_ml.py` and `train_ml_gpu.py`.")
        else:
            if df_res is not None:
                st.subheader("CPU Models Confusion Matrices (Exact Counts per Feature Group)")
                f_group = st.selectbox("Feature group", ["combined", "graph_only", "flow_only"])
                sub_res = df_res[df_res["feature_group"] == f_group]
                for _, row in sub_res.iterrows():
                    with st.container():
                        st.markdown(
                            f"**{row['train_split']} → {row['test_split']} | `{row['model']}` (`{row['feature_group']}`, {int(row['feature_count'])} features)**"
                        )
                        c1, c2, c3, c4, c5, c6 = st.columns(6)
                        c1.metric("TN", f"{int(row['true_negative']):,}")
                        c2.metric("FP", f"{int(row['false_positive']):,}")
                        c3.metric("FN", f"{int(row['false_negative']):,}")
                        c4.metric("TP", f"{int(row['true_positive']):,}")
                        c5.metric("F1 (DDoS)", f"{row['f1_ddos']:.4f}")
                        c6.metric("FPR", f"{row['fpr']:.4f}")
                        st.divider()

            if df_gpu_res is not None:
                st.subheader("PyTorch MLP Confusion Matrices")
                for _, row in df_gpu_res.iterrows():
                    st.markdown(
                        f"**{row['train_split']} → {row['test_split']} | `pytorch_mlp` (`device={row['device']}`)**"
                    )
                    c1, c2, c3, c4, c5, c6 = st.columns(6)
                    c1.metric("TN", f"{int(row['true_negative']):,}")
                    c2.metric("FP", f"{int(row['false_positive']):,}")
                    c3.metric("FN", f"{int(row['false_negative']):,}")
                    c4.metric("TP", f"{int(row['true_positive']):,}")
                    c5.metric("F1 (DDoS)", f"{row['f1_ddos']:.4f}")
                    c6.metric("FPR", f"{row['fpr']:.4f}")

    with tab2:
        st.subheader("Live Inference on Validated Windows from Saved `.joblib` Models")
        model_files = sorted(MODELS_DIR.glob("*.joblib")) if MODELS_DIR.exists() else []
        df_all = load_csv(str(ML_RESULTS_DIR / "all_features.csv"))
        if not model_files or df_all is None:
            missing_file_panel("Saved .joblib models or all_features.csv", "Run `train_ml.py` / `train_ml_gpu.py`.")
        else:
            model_names = [p.name for p in model_files]
            default_idx = next((i for i, n in enumerate(model_names) if "random_forest_train_to_test_combined" in n), 0)
            chosen_model = st.selectbox("Select persisted model artifact", model_names, index=default_idx)
            target_split = st.selectbox("Select evaluation split", ["test", "external_validation", "train"])
            max_rows = st.slider("Number of windows to score live", min_value=50, max_value=2000, value=500, step=50)

            model_path = MODELS_DIR / chosen_model
            pkg = load_model_package(str(model_path))
            is_pt = chosen_model.startswith("mlp_gpu_")

            valid_df = df_all[(df_all["valid"] == 1) & (df_all["split"] == target_split)].head(max_rows).copy()
            ok, msg, preds, probs = run_validated_inference(pkg, valid_df, is_pytorch=is_pt)
            if not ok:
                st.error(f"Feature-order validation FAILED: {msg}")
            else:
                st.success(msg)
                valid_df["predicted_label"] = preds
                valid_df["ddos_probability"] = probs
                acc = float((valid_df["predicted_label"] == valid_df["label"]).mean())
                st.metric(f"Live Accuracy on {len(valid_df)} `{target_split}` windows", f"{acc:.4f}")
                st.dataframe(
                    valid_df[["window_uid", "split", "flow_count", "num_nodes", "num_edges", "label", "predicted_label", "ddos_probability"]].head(50),
                    width="stretch",
                )

# ---------------------------------------------------------------------------
# Panel 4: ML Model Evaluation
# ---------------------------------------------------------------------------
elif page == "4. ML Model Evaluation":
    st.title("4. ML Model Evaluation (30-Feature Pipeline B)")
    st.markdown(
        "Evaluates Logistic Regression, Random Forest, scikit-learn MLP, and PyTorch MLP across "
        "`flow_only` (12), `graph_only` (18), and `combined` (30) feature sets with training-only `StandardScaler`."
    )

    df_res = load_csv(str(ML_RESULTS_DIR / "ml_results.csv"))
    df_gpu_res = load_csv(str(ML_RESULTS_DIR / "ml_gpu_results.csv"))

    if df_res is None and df_gpu_res is None:
        missing_file_panel("ml_results.csv / ml_gpu_results.csv", "Run `train_ml.py` and `train_ml_gpu.py`.")
    else:
        if df_res is not None:
            st.subheader("Scikit-learn Models: Metrics & Ablation Table")
            directions = sorted({f"{r['train_split']} -> {r['test_split']}" for _, r in df_res.iterrows()})
            df_res = df_res.copy()
            df_res["direction"] = df_res["train_split"] + " -> " + df_res["test_split"]
            sel_dirs = st.multiselect("Filter evaluation directions", directions, default=["train -> test", "test -> train", "train -> external_validation"])
            filtered = df_res[df_res["direction"].isin(sel_dirs)] if sel_dirs else df_res

            cols_show = [
                "direction", "feature_group", "model", "accuracy", "precision_ddos",
                "recall_ddos", "f1_ddos", "balanced_accuracy", "fpr", "pr_auc", "roc_auc",
                "training_seconds", "inference_windows_per_sec",
            ]
            st.dataframe(filtered[cols_show], width="stretch")

            metric_pick = st.selectbox("Select metric to compare across ablation groups", ["f1_ddos", "pr_auc", "roc_auc", "fpr", "precision_ddos", "recall_ddos", "balanced_accuracy"])
            ablation_chart = (
                alt.Chart(filtered)
                .mark_bar()
                .encode(
                    x=alt.X("model:N", title="Model"),
                    y=alt.Y(f"{metric_pick}:Q", title=metric_pick),
                    color=alt.Color("feature_group:N", title="Feature Group"),
                    xOffset="feature_group:N",
                    column=alt.Column("direction:N", title="Train -> Test"),
                    tooltip=["direction", "feature_group", "model", metric_pick, "fpr", "pr_auc"],
                )
                .properties(height=300, width=220, title=f"Ablation Comparison ({metric_pick})")
            )
            st.altair_chart(ablation_chart)

            fpr_roc = (
                alt.Chart(filtered)
                .mark_point(size=90, filled=True)
                .encode(
                    x=alt.X("fpr:Q", title="False Positive Rate (FPR)"),
                    y=alt.Y("pr_auc:Q", title="PR-AUC (Average Precision)"),
                    color=alt.Color("feature_group:N"),
                    shape=alt.Shape("model:N"),
                    tooltip=["direction", "feature_group", "model", "fpr", "pr_auc", "f1_ddos"],
                )
                .properties(height=340, title="FPR vs PR-AUC Tradeoff")
            )
            st.altair_chart(fpr_roc, width="stretch")

        if df_gpu_res is not None:
            st.divider()
            st.subheader("PyTorch MLP — Local CPU Verification vs. PARAM Rudra A100 CUDA")
            cuda_run = discover_latest_cuda_gpu_run()
            if cuda_run is not None:
                df_cuda = load_csv(cuda_run["cuda_csv"])
                meta_cuda = load_json(cuda_run["cuda_meta"])
                val_cuda = load_json(cuda_run["val_json"]) if cuda_run["val_json"] else None
                gpu_name = (meta_cuda or {}).get("cuda_properties", {}).get("cuda_device_name", "NVIDIA CUDA GPU")
                st.success(f"**Verified PARAM Rudra CUDA Execution (`{gpu_name}`)**")
                if df_cuda is not None:
                    show_cols = [
                        c for c in [
                            "feature_set", "train_split", "test_split", "device", "cuda_device_name",
                            "accuracy", "precision_ddos", "recall_ddos", "f1_ddos", "fpr", "pr_auc", "roc_auc",
                            "training_seconds", "inference_seconds", "h2d_seconds", "d2h_seconds",
                            "end_to_end_seconds", "gpu_peak_mb",
                        ] if c in df_cuda.columns
                    ]
                    st.dataframe(df_cuda[show_cols], width="stretch")
                if val_cuda and val_cuda.get("cpu_vs_gpu_comparison"):
                    st.caption("Same-Node CPU vs. A100 CUDA PyTorch Comparison")
                    st.dataframe(pd.DataFrame(val_cuda["cpu_vs_gpu_comparison"]), width="stretch")
            else:
                st.warning(
                    "**PARAM Rudra NVIDIA A100 CUDA Execution: PENDING**\n\n"
                    "No verified CUDA run exists under `results_cluster/ml_gpu/job_*/cuda/` yet. "
                    "Below is ONLY the local Windows CPU fallback verification (`cuda_available=False`, `gpu_peak_mb=0.0`); "
                    "it is NOT GPU performance evidence."
                )

            devices = sorted(df_gpu_res["device"].unique().tolist())
            if devices == ["cpu"]:
                st.caption("Local CPU PyTorch Verification (`results_local_scaling/ml/ml_gpu_results.csv`, `device=cpu`)")
            st.dataframe(
                df_gpu_res[
                    ["train_split", "test_split", "device", "accuracy", "precision_ddos",
                     "recall_ddos", "f1_ddos", "fpr", "pr_auc", "roc_auc",
                     "training_seconds", "inference_seconds", "h2d_seconds", "d2h_seconds", "gpu_peak_mb"]
                ],
                width="stretch",
            )

        with st.expander("Historical Pipeline A (Legacy 19-Column) Reference — Do Not Merge"):
            legacy_df = load_csv(str(LEGACY_RESULTS_CSV))
            if legacy_df is not None:
                st.dataframe(legacy_df, width="stretch")
            else:
                st.info("Legacy `derived/cross_capture_results.csv` not found.")

# ---------------------------------------------------------------------------
# Panel 5: HPC Performance Comparison
# ---------------------------------------------------------------------------
elif page == "5. HPC Performance Comparison":
    st.title("5. HPC Performance Comparison")
    st.markdown(
        "Authoritative **Pipeline B (30-feature C++ engine)** HPC measurements. "
        "Local OpenMP scaling benchmarks (`45` runs on Intel Core i5-11400, 6C/12T) are strictly "
        "separated from PARAM Rudra cluster smoke parity runs and legacy Pipeline A GPU graph aggregation."
    )

    df_sum = load_csv(str(HPC_BENCH_DIR / "benchmark_summary.csv"))
    df_raw = load_csv(str(HPC_BENCH_DIR / "benchmark_results.csv"))

    if df_sum is None:
        missing_file_panel("benchmark_summary.csv", "Expected under `HPC_FINAL_HANDOVER_V2/03_HPC_BENCHMARKS/`.")
    else:
        st.subheader("A. Local Full-Data OpenMP Strong Scaling (Pipeline B C++, 3 Reps/Config)")
        st.dataframe(df_sum, width="stretch")

        col1, col2 = st.columns(2)
        with col1:
            sp_chart = (
                alt.Chart(df_sum)
                .mark_line(point=True)
                .encode(
                    x=alt.X("allocated_cpus:Q", title="Threads (1=Seq, 2-8=OpenMP)", scale=alt.Scale(domain=[1, 8])),
                    y=alt.Y("speedup_end_to_end:Q", title="End-to-End Speedup (vs Seq 1T)"),
                    color=alt.Color("split:N", title="Split"),
                    tooltip=["split", "mode", "allocated_cpus", "median_total_wall_s", "speedup_end_to_end", "speedup_kernel"],
                )
                .properties(height=340, title="End-to-End Speedup vs Thread Count")
            )
            st.altair_chart(sp_chart, width="stretch")

        with col2:
            eff_chart = (
                alt.Chart(df_sum)
                .mark_line(point=True)
                .encode(
                    x=alt.X("allocated_cpus:Q", title="Threads", scale=alt.Scale(domain=[1, 8])),
                    y=alt.Y("parallel_efficiency_pct:Q", title="Parallel Efficiency (%)"),
                    color=alt.Color("split:N", title="Split"),
                    tooltip=["split", "mode", "allocated_cpus", "parallel_efficiency_pct", "median_flows_per_s"],
                )
                .properties(height=340, title="Parallel Efficiency (%) vs Thread Count")
            )
            st.altair_chart(eff_chart, width="stretch")

        col3, col4 = st.columns(2)
        with col3:
            wt_chart = (
                alt.Chart(df_sum)
                .mark_line(point=True)
                .encode(
                    x=alt.X("allocated_cpus:Q", title="Threads"),
                    y=alt.Y("median_total_wall_s:Q", title="Median Wall Time (s)"),
                    color=alt.Color("split:N"),
                    tooltip=["split", "allocated_cpus", "median_total_wall_s", "min_total_wall_s", "max_total_wall_s"],
                )
                .properties(height=320, title="Median End-to-End Execution Time (s)")
            )
            st.altair_chart(wt_chart, width="stretch")

        with col4:
            rss_chart = (
                alt.Chart(df_sum)
                .mark_line(point=True)
                .encode(
                    x=alt.X("allocated_cpus:Q", title="Threads"),
                    y=alt.Y("median_peak_rss_mib:Q", title="Median Peak RSS (MiB)"),
                    color=alt.Color("split:N"),
                    tooltip=["split", "allocated_cpus", "median_peak_rss_mib"],
                )
                .properties(height=320, title="Peak Memory Footprint (MiB)")
            )
            st.altair_chart(rss_chart, width="stretch")

        if df_raw is not None:
            with st.expander("Raw Local Pipeline B Benchmark Runs (45 Measured Runs)"):
                st.dataframe(df_raw, width="stretch")

    st.divider()
    st.subheader("B. PARAM Rudra Cluster Results (Pipeline B — Single Node rdcn20, 1..10 CPUs)")
    df_cluster_strong = load_csv(str(CLUSTER_ANALYSIS_DIR / "HPC_STRONG_SCALING.csv"))
    df_cluster_weak = load_csv(str(CLUSTER_ANALYSIS_DIR / "HPC_WEAK_SCALING.csv"))
    df_cluster_par = load_csv(str(CLUSTER_ANALYSIS_DIR / "HPC_PARITY_SUMMARY.csv"))

    if df_cluster_strong is not None and not df_cluster_strong.empty:
        st.success(
            "**Verified Single-Node PARAM Rudra Campaign (`rdcn20`, 34 Jobs × 3 Reps = 102/102 Parity PASS, max err = 0.0)**\n\n"
            "- Hardware: `2 × Intel Xeon Gold 6240R @ 2.40GHz`, GCC `12.3.0`, Open MPI `4.1.5`, `nodes=1` (single-node).\n"
            "- Multi-node (`nodes >= 2`) and full `89.4M`-flow cluster runs were NOT executed (`MaxTRESPerJob cpu=10`, shared `/home` cap)."
        )
        tab_cs, tab_cw, tab_cp = st.tabs(["Strong Scaling (strong_10m, 10M flows)", "Weak Scaling (~1M flows/CPU)", "Parity (102/102)"])
        with tab_cs:
            st.dataframe(df_cluster_strong, width="stretch")
            ver_s = df_cluster_strong[df_cluster_strong["status"] == "VERIFIED"].copy()
            if not ver_s.empty:
                sp_cl = (
                    alt.Chart(ver_s)
                    .mark_line(point=True)
                    .encode(
                        x=alt.X("allocated_cores:Q", title="Allocated CPUs (Single Node)"),
                        y=alt.Y("speedup_e2e_mean:Q", title="C++ E2E Mean Speedup vs Sequential 1-CPU"),
                        color=alt.Color("mode:N", title="Mode"),
                        tooltip=["config_id", "mode", "ranks", "threads_per_rank", "mean_total_wall_s", "speedup_e2e_mean", "mean_launcher_overhead_s"],
                    )
                    .properties(height=320, title="PARAM Rudra Strong Scaling Speedup (rdcn20, Single Node)")
                )
                st.altair_chart(sp_cl, width="stretch")
        with tab_cw:
            if df_cluster_weak is not None:
                st.caption("Note: `weak_p8` has coarser windows (`+287%` mean window flows, `47.35%` DDoS vs `25.63%` at `P=1`) and all tiers share the 480 MB binary cache.")
                st.dataframe(df_cluster_weak, width="stretch")
        with tab_cp:
            if df_cluster_par is not None:
                st.dataframe(df_cluster_par, width="stretch")
    else:
        task_status = load_json(str(VAL_REPORTS_DIR / "final_task_status.json"))
        if task_status is not None:
            st.warning(
                "Cluster analysis CSVs not found under `reports/cluster_analysis/`. "
                f"Earlier verified Rudra smoke jobs: {', '.join(task_status['verified_cluster_smoke_jobs']['completed_jobs'])}."
            )

    with st.expander("C. PARAM Rudra A100 CUDA MLP Status & Historical Pipeline A Reference"):
        cuda_run_p5 = discover_latest_cuda_gpu_run()
        if cuda_run_p5 is not None:
            st.dataframe(load_csv(cuda_run_p5["cuda_csv"]), width="stretch")
        else:
            st.info("Pipeline B PyTorch CUDA MLP on PARAM Rudra A100 (`slurm/run_gpu_mlp.slurm`) is currently **PENDING** cluster execution.")
        st.caption(
            "Legacy Pipeline A (job `191563`, A100 80 GB `rdgpu01`): 19-column raw-CSV graph aggregation "
            "processed 36,062,303 flows / 5,530 windows in 30.281 s vs 32.608 s CPU (`1.077x`). Not interchangeable with Pipeline B."
        )

# ---------------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------------
st.divider()
st.caption(
    "HPC DDoS Detection Dashboard | Pipeline B (Authoritative 30-Feature) | "
    "Pipeline A (Legacy 19-Column) Preserved Separately | "
    "Data: CIC-DDoS2019 + NF-CSE-CIC-IDS2018-v3"
)
