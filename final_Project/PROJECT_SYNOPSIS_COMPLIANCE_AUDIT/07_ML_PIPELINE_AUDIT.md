# 07 — ML Pipeline Audit

**Verdict:** All three required models and the full three-way ablation are implemented and measured — **entirely on the legacy 19-column pipeline**. No model has been trained on the validated 30-feature dataset. The metrics are honest and the negative findings are reported, but they describe a different feature set than the HPC pipeline produces.

---

## 1. What exists

| Artifact | Models | Feature sets | Directions | Rows |
|---|---|---|---|---|
| `derived/cross_capture_results.csv` | LR, RF, MLP | combined (19 cols) | both | 6 |
| `derived/ablation_results.csv` | LR, RF, MLP | flow-only, graph-only, combined | both | 18 |
| `derived/threshold_results.csv` | — | — | — | tuned thresholds |
| `derived/threshold_stability_summary.csv` | 3 models × 6 configs | 3 folds each | — | 18 rows |

Implementation: `evaluate_models.py`, `evaluate_ablation.py`, `tune_thresholds.py`, `threshold_stability.py`. MLP is `sklearn.neural_network.MLPClassifier` — CPU, not GPU.

**Critical qualifier:** all of these consume `derived/graph_windows.csv`, which has **19 columns** (3 metadata/target + 16 graph features). The current HPC pipeline produces **41 columns** (11 metadata/label + 12 flow + 18 graph = 30 predictors). These are different feature definitions from different code paths. No ML result in the repository describes the 30-feature data.

---

## 2. Cross-capture results

Trained on one capture day, tested on the other. Threshold fixed at 0.5.

### 2.1 Train `01-12` → Test `03-11`

5,482 train windows (92.21% DDoS) → 4,873 test windows (72.62% DDoS). 1,334 benign test windows.

| Model | Acc | Bal. Acc | Prec | Rec | F1 | Spec | **FPR** | ROC-AUC | PR-AUC | MCC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Logistic Regression | 0.7107 | 0.7532 | 0.9196 | 0.6592 | 0.7679 | 0.8471 | 0.1529 | 0.7997 | 0.9235 | 0.4519 |
| Random Forest | 0.7568 | 0.7114 | 0.8470 | 0.8118 | **0.8290** | 0.6109 | 0.3891 | 0.8251 | 0.9345 | 0.4098 |
| MLP | 0.7166 | 0.7652 | 0.9319 | 0.6578 | 0.7712 | 0.8726 | 0.1274 | 0.8137 | 0.9319 | 0.4731 |

### 2.2 Train `03-11` → Test `01-12`

4,873 → 5,482 windows. 427 benign test windows.

| Model | Acc | Bal. Acc | Prec | Rec | F1 | Spec | **FPR** | ROC-AUC | PR-AUC | MCC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Logistic Regression | 0.8229 | 0.8096 | 0.9793 | 0.8253 | 0.8958 | 0.7939 | 0.2061 | 0.9035 | 0.9906 | 0.3987 |
| Random Forest | **0.9009** | 0.8048 | 0.9724 | 0.9187 | **0.9448** | 0.6909 | 0.3091 | 0.9149 | 0.9918 | 0.4877 |
| MLP | 0.8533 | 0.8411 | 0.9832 | 0.8556 | 0.9150 | 0.8267 | 0.1733 | 0.9184 | **0.9924** | 0.4593 |

**FPR values in bold-minus are computed by this audit** from the recorded confusion matrices (`FP / (FP + TN)`) because the pipeline does not emit an FPR column (see §6.1).

### 2.3 Reading the numbers correctly

Three things a careless reader will get wrong:

1. **Random Forest wins on F1 and accuracy; it loses badly on FPR.** On `01-12 → 03-11`, RF has the best F1 (0.8290) but the worst false-positive rate (0.3891) — it flags 39% of benign windows as DDoS. MLP has a *better* FPR (0.1274) at a 5.8-point F1 cost. For a detector, that trade is not obviously bad, and the repository does not make the argument either way.
2. **Every model gets worse in the `01-12 → 03-11` direction.** Cross-capture generalisation degrades by 10–19 accuracy points versus the reverse. This is the honest and expected result of capture-day separation with differing attack mixes (`TFTP`/`DrDoS_DNS` only on `01-12`; `Portmap` only on `03-11`).
3. **AUC is high while accuracy is modest.** PR-AUC ≥ 0.92 everywhere with accuracy ≈ 0.71–0.76 in the hard direction. The models rank well and threshold poorly — which is exactly why the threshold-tuning work exists and exactly why its mostly-negative results matter (§5).

---

## 3. Ablation — the project's most interesting finding

### 3.1 `01-12 → 03-11`

| Feature set | Model | Acc | F1 | **FPR** | PR-AUC |
|---|---|---:|---:|---:|---:|
| flow_only (12) | LR | 0.5095 | 0.5705 | 0.3283 | 0.8274 |
| flow_only (12) | RF | 0.7330 | 0.8180 | 0.5142 | 0.9132 |
| flow_only (12) | MLP | 0.6039 | 0.6510 | 0.1432 | 0.9036 |
| graph_only (18) | LR | 0.6756 | 0.7300 | 0.1342 | 0.9284 |
| graph_only (18) | RF | 0.7558 | **0.8295** | 0.4093 | 0.9214 |
| graph_only (18) | MLP | 0.7256 | 0.7823 | 0.1499 | 0.9386 |
| combined | LR | 0.7107 | 0.7679 | 0.1529 | 0.9235 |
| combined | RF | 0.7568 | 0.8290 | 0.3891 | 0.9345 |
| combined | MLP | 0.7166 | 0.7712 | 0.1274 | 0.9319 |

### 3.2 The finding, stated precisely

**Graph features help the linear model enormously and the tree model barely at all.**

| Comparison | LR | RF | MLP |
|---|---:|---:|---:|
| flow_only → graph_only, F1 | **+0.1595** | +0.0115 | +0.1313 |
| flow_only → combined, F1 | **+0.1974** | +0.0110 | +0.1202 |
| flow_only → combined, FPR | **−0.1754** | −0.1251 | −0.0158 |

For Logistic Regression, adding graph features takes F1 from 0.5705 to 0.7679 and halves the false-positive rate. That is a large, unambiguous win and it directly supports the project's central thesis: flow-only detection misses host-communication structure.

For Random Forest, adding graph features changes F1 by **+0.001**. The reason is straightforward and worth stating: tree ensembles with fine-grained flow statistics (mean/std/max of packets, bytes, duration) can already reconstruct much of the graph structure implicitly, so explicit graph features are largely redundant. Combined RF is not worse than graph-only RF (0.8290 vs 0.8295 — within noise), it is just not better.

**This is a genuinely useful, non-obvious, correctly-reported result.** It also undercuts a naive framing of the project ("graph features improve detection") by showing the improvement is model-dependent. The project reports it as measured rather than force-fitting it to the thesis.

### 3.3 Reverse direction confirms the pattern

`03-11 → 01-12`, combined vs flow-only, RF: F1 0.9448 vs 0.9182 (+0.027) — still small. LR: 0.8958 vs 0.7816 (+0.114) — still large. The model-dependence holds in both directions.

---

## 4. Threshold tuning — a negative result, reported

`threshold_stability.py` runs 3-fold chronological tuning per configuration.

| Feature set | Model | Train | Threshold mean | Threshold std | BalAcc fixed | BalAcc tuned | **Δ** |
|---|---|---|---:|---:|---:|---:|---:|
| combined | LR | 01-12 | 0.4635 | 0.3251 | 0.7473 | 0.7204 | **−0.0270** |
| combined | LR | 03-11 | 0.2715 | 0.0869 | 0.8090 | 0.7616 | **−0.0474** |
| combined | MLP | 01-12 | 0.4878 | 0.1348 | 0.7602 | 0.7582 | −0.0020 |
| combined | MLP | 03-11 | 0.2862 | 0.0954 | 0.8131 | 0.8167 | +0.0036 |
| combined | RF | 01-12 | 0.8119 | 0.0446 | 0.6707 | 0.7565 | **+0.0858** |
| combined | RF | 03-11 | 0.5493 | 0.0189 | 0.7732 | 0.7863 | +0.0131 |

**Tuned thresholds beat 0.5 in only 2 of 6 combined configurations, and lose by up to 4.7 points in the others.** Threshold standard deviation reaches 0.325 for LR — the "optimal" threshold is unstable across folds, which is why transferring it to the test set hurts.

This is a negative result about a technique the project itself implemented, published alongside the positive results. It is the clearest evidence of research integrity in the repository, and it should be kept in any submission rather than quietly dropped.

---

## 5. Methodological checks performed well

| Check | Status | Evidence |
|---|---|---|
| Capture-aware split, no same-day leakage | ✅ | `01-12` train / `03-11` test, distinct capture IDs |
| Leakage column stripping | ✅ | `leakage_columns_present: []` per split |
| Class-weighted / imbalance-aware metrics | ✅ | balanced accuracy, PR-AUC, MCC, specificity all reported |
| Fixed threshold for primary comparison | ✅ | threshold 0.5 in both result tables |
| Both directions evaluated | ✅ | 01-12→03-11 and 03-11→01-12 |
| Reproducible iterations recorded | ✅ | `iterations` column (`[69]`, `292`, `497`, ...) |

The `iterations` column is a small but telling detail: recording the LR solver's iteration count means someone can detect convergence problems later without re-running.

---

## 6. Defects

### 6.1 FPR not emitted (P2)

The synopsis explicitly requires FPR. The pipeline stores `false_positive` and `true_negative`, so FPR is exactly recoverable — this audit recovered all 24 values (§2, §3) — but no results table contains it. **Fix:** add one computed column to both result writers. Ten minutes of work.

### 6.2 No PR-AUC under that name (P2, cosmetic)

The column is `average_precision`, which *is* PR-AUC for binary classification. A reader searching for "PR-AUC" will not find it. **Fix:** rename or add an alias column.

### 6.3 Wrong feature set (P1)

The models run on 19 legacy columns, not the 30 validated predictors. Given the HPC pipeline already produces `train_features.csv` / `test_features.csv`, retargeting `evaluate_models.py` is a data-path change, not a modelling change. **This is the highest-value ML action available and it costs roughly half a day.**

### 6.4 No model persists (P2)

No `.pkl`, `.joblib`, `.onnx`, `.pt`, or `.h5` anywhere in the tree. Models are trained and discarded per run. Consequence: a dashboard has nothing to load for a prediction panel, and no third party can reproduce a prediction without retraining. This directly blocks requirement R42.

### 6.5 No calibration (P3)

PR-AUC is high but probabilities are not calibrated, which is why the optimal threshold wanders between 0.27 and 0.81. `CalibratedClassifierCV` would likely stabilise threshold transfer and would strengthen the threshold analysis rather than merely reporting its failure.

---

## 7. Summary

| Dimension | Assessment |
|---|---|
| Model coverage vs synopsis | **Complete** — LR, RF, MLP all present |
| Ablation coverage vs synopsis | **Complete** — 3 feature sets × 3 models × 2 directions |
| Metric coverage | **Strong** — 11 metrics incl. PR-AUC, MCC, balanced accuracy; FPR derivable but unstored |
| Feature-set alignment with HPC pipeline | **None** — legacy 19-col only |
| Result honesty | **High** — negative findings retained (RF ablation ≈ 0, threshold tuning mostly negative) |
| Reproducibility | **Partial** — no saved models, no feature-set match |
| GPU involvement | **None** |
