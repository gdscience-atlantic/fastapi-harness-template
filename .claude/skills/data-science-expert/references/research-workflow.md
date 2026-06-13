# Research Workflow — Tracking, Reproducibility, Evaluation & Reporting

## 1. Experiment tracking

### MLflow (local or remote)

```python
import mlflow
import mlflow.sklearn  # or mlflow.pytorch

mlflow.set_experiment("experiment-name")

with mlflow.start_run(run_name="lgbm-v2-smote"):
    # Log everything before seeing results
    mlflow.log_params({
        "model": "LGBMClassifier",
        "n_estimators": 500,
        "learning_rate": 0.05,
        "data_version": "v2",
        "split_seed": 42,
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"]).decode().strip(),
    })

    # ... train model ...

    mlflow.log_metrics({
        "roc_auc": roc_auc,
        "pr_auc": pr_auc,
        "f1": f1,
        "train_roc_auc": train_roc_auc,
    })
    mlflow.log_artifact("confusion_matrix.png")
    mlflow.log_artifact("shap_summary.png")
    mlflow.sklearn.log_model(model, "model")
```

### Weights & Biases

```python
import wandb

wandb.init(
    project="project-name",
    name="lgbm-v2-smote",
    config={
        "model": "LGBMClassifier",
        "n_estimators": 500,
        "learning_rate": 0.05,
        "data_version": "v2",
    },
    tags=["baseline", "tabular"],
)

# During training loop
for epoch in range(epochs):
    wandb.log({"train_loss": train_loss, "val_loss": val_loss, "epoch": epoch})

# Final metrics
wandb.log({
    "roc_auc": roc_auc,
    "confusion_matrix": wandb.plot.confusion_matrix(
        probs=None, y_true=y_test, preds=y_pred, class_names=class_names
    ),
})
wandb.finish()
```

### What to always log

- All hyperparameters (including seed and data version)
- Train and val metrics per epoch / fold
- Training and inference time
- Dataset size (train/val/test counts)
- Git commit hash
- Artifacts: model, evaluation plots, predictions on val set

---

## 2. Reproducibility structure

### Project layout

```
project/
├── data/
│   ├── raw/          # original data, never modified
│   ├── processed/    # reproducible from scripts
│   └── splits/       # fixed train/val/test (saved with seeds)
├── notebooks/
│   ├── 01_eda.ipynb
│   ├── 02_baseline.ipynb
│   └── 03_experiments.ipynb
├── src/
│   ├── data.py       # loading and preprocessing
│   ├── features.py   # feature engineering
│   ├── models.py     # model definitions
│   ├── train.py      # training loop
│   └── evaluate.py   # metrics and evaluation
├── experiments/      # YAML experiment configs
├── artifacts/        # versioned models and plots
└── reports/          # final reports
```

### Saving fixed splits

```python
from sklearn.model_selection import train_test_split
import json

# Create splits once and save the indices
train_idx, test_idx = train_test_split(
    range(len(df)), test_size=0.2, random_state=42, stratify=df["target"]
)
train_idx, val_idx = train_test_split(
    train_idx, test_size=0.15, random_state=42, stratify=df.iloc[train_idx]["target"]
)

splits = {"train": list(train_idx), "val": list(val_idx), "test": list(test_idx)}
with open("data/splits/splits_v1_seed42.json", "w") as f:
    json.dump(splits, f)
```

### Data versioning rule

- Raw data in `data/raw/` with MD5 hash documented.
- If data changes, create a new version (`v1/`, `v2/`), never overwrite.
- Splits are files, not random calls — ensures the exact same split every run.

---

## 3. Rigorous evaluation

### Confidence intervals via bootstrapping

```python
import numpy as np
from sklearn.metrics import roc_auc_score

def bootstrap_metric(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    metric_fn,
    n_bootstrap: int = 1000,
    ci: float = 0.95,
    seed: int = 42,
) -> tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    n = len(y_true)
    scores = [
        metric_fn(y_true[idx := rng.integers(0, n, n)], y_pred[idx])
        for _ in range(n_bootstrap)
    ]
    alpha = (1 - ci) / 2
    lo, hi = np.percentile(scores, [alpha * 100, (1 - alpha) * 100])
    return float(np.mean(scores)), float(lo), float(hi)

mean, lo, hi = bootstrap_metric(y_test, y_pred_proba, roc_auc_score)
print(f"ROC-AUC: {mean:.4f} [{lo:.4f}, {hi:.4f}]")
```

### Statistical comparison of two models

```python
from statsmodels.stats.contingency_tables import mcnemar
from scipy.stats import wilcoxon

# McNemar test for classifiers (binary)
correct_a = (y_pred_a == y_test)
correct_b = (y_pred_b == y_test)
table = np.array([
    [(correct_a & correct_b).sum(), (correct_a & ~correct_b).sum()],
    [(~correct_a & correct_b).sum(), (~correct_a & ~correct_b).sum()],
])
result = mcnemar(table, exact=True)
print(f"McNemar p-value: {result.pvalue:.4f}")

# Wilcoxon signed-rank test for CV scores
stat, p = wilcoxon(scores_a, scores_b)
print(f"Wilcoxon p-value: {p:.4f}")
```

### Error analysis

```python
import pandas as pd

# Tabular: find the worst predictions
errors = pd.DataFrame({
    "y_true": y_test,
    "y_pred": y_pred,
    "y_proba": y_pred_proba,
    "error": np.abs(y_test - y_pred),
}).sort_values("error", ascending=False)

# Analyze by subgroup — detect systematic bias
for group in ["age_group", "region", "gender"]:
    if group in X_test.columns:
        group_metrics = (
            pd.concat([X_test[[group]], errors[["error"]]], axis=1)
            .groupby(group)["error"]
            .agg(["mean", "count"])
        )
        print(f"\nError by {group}:\n{group_metrics}")
```

Error analysis must answer: **in which subgroups does the model fail? Does it have systematic bias?**

---

## 4. Experiment report template

```markdown
## Experiment: [name]

**Date:** YYYY-MM-DD
**Git commit:** [hash]
**Data version:** [v1/v2/...]

### Hypothesis
[What you expected and why]

### Change from previous experiment
[One variable changed — what and why]

### Setup
- Dataset: [version, splits, sizes: train/val/test]
- Model: [architecture and key hyperparameters]
- Training: [epochs, time, hardware]

### Results

| Metric | This run | Previous baseline | Delta |
|--------|----------|------------------|-------|
| ROC-AUC | 0.87 [0.85, 0.89] | 0.84 | +0.03 |
| PR-AUC | 0.72 [0.69, 0.75] | 0.70 | +0.02 |

### Error analysis
[Where does the model fail? Which subgroups? Why?]

### Conclusion
[Does this confirm or refute the hypothesis?]

### Next step
[What does this result imply for the next experiment?]
```

---

## 5. Anti-patterns to avoid

| Anti-pattern | Why it's harmful | How to avoid |
|-------------|-----------------|-------------|
| Reporting point metrics without CI | Hides variance; can't judge significance | Always bootstrap or use CV std |
| Cherry-picking experiments | Publication bias; misleads future decisions | Log all runs; report all attempted approaches |
| HARKing (Hypothesizing After Results are Known) | Looks like confirmation but it's circular | Write hypothesis before running |
| Comparing models on different test sets | Results are incomparable | Lock test set at project start; never change |
| Tuning on test set | Overfits to test; inflated final metrics | Strict separation: tune on val only |
| Not documenting failed experiments | Lost knowledge; same mistakes repeated | Log all runs with reason for failure |
| Imputing before train/test split | Leakage from test stats into train | Split first, then fit imputer on train only |
| Using accuracy on imbalanced data | Misleading: 95% accuracy with 5% positives is trivial | Use PR-AUC, F1, MCC |
| No version control on data | Can't reproduce past experiments | Hash files, use versioned directories |

---

## 6. Model documentation checklist (before shipping)

- [ ] Training data: source, date range, known biases
- [ ] Model type and architecture summary
- [ ] Performance metrics with confidence intervals on held-out test set
- [ ] Subgroup performance (fairness analysis)
- [ ] Known failure modes and edge cases
- [ ] Recommended input data range / distribution
- [ ] Inference latency and resource requirements
- [ ] Monitoring plan: what signals indicate model drift
- [ ] Retraining trigger: when and how to retrain
