# ML Patterns — EDA, Pipelines, Validation & Tuning

## 1. EDA checklist

Run this before any modeling decision:

```python
import pandas as pd
import numpy as np
import seaborn as sns
import matplotlib.pyplot as plt

def eda_report(df: pd.DataFrame) -> None:
    print("Shape:", df.shape)
    print("\nDtypes:\n", df.dtypes.value_counts())

    null_pct = df.isnull().mean().sort_values(ascending=False)
    print("\nNull rates (>0):\n", null_pct[null_pct > 0])

    print(f"\nDuplicates: {df.duplicated().sum()}")
    print("\nDescribe:\n", df.describe(include="all"))
```

EDA rules:
- **Never impute before understanding why nulls exist** — the null pattern is information.
- Visualize distributions, not just mean/std: histograms + boxplots.
- In classification, always plot class imbalance first.
- Correlation ≠ causation: document which relationships are causal vs. associative.

### Skewness and outliers

```python
# Detect skewed features
skewed = df.select_dtypes("number").apply(lambda x: x.skew()).abs()
print(skewed[skewed > 1].sort_values(ascending=False))

# IQR-based outlier bounds
def outlier_bounds(series: pd.Series) -> tuple[float, float]:
    q1, q3 = series.quantile([0.25, 0.75])
    iqr = q3 - q1
    return q1 - 1.5 * iqr, q3 + 1.5 * iqr
```

---

## 2. Leakage detection

| Type | Example | How to detect |
|------|---------|---------------|
| Temporal | Using future data to predict the past | Use `TimeSeriesSplit`, sort by date before split |
| Target | Feature derived from the target | Review each column's definition |
| Proxy | Feature that identifies test rows | Perfect accuracy → immediate suspicion |

**Rule:** a preprocessor must be fit **only on train** and applied to val/test. Never `fit_transform` on the full dataset.

---

## 3. Reproducible sklearn pipeline

```python
from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.impute import SimpleImputer

numeric_transformer = Pipeline([
    ("imputer", SimpleImputer(strategy="median")),
    ("scaler", StandardScaler()),
])

categorical_transformer = Pipeline([
    ("imputer", SimpleImputer(strategy="most_frequent")),
    ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
])

preprocessor = ColumnTransformer([
    ("num", numeric_transformer, numeric_features),
    ("cat", categorical_transformer, categorical_features),
])

full_pipeline = Pipeline([
    ("preprocessor", preprocessor),
    ("model", LGBMClassifier(random_state=42)),
])
```

---

## 4. Cross-validation strategy

```python
from sklearn.model_selection import StratifiedKFold, cross_validate

cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)

results = cross_validate(
    model, X_train, y_train,
    cv=cv,
    scoring=["roc_auc", "f1_weighted", "average_precision"],
    return_train_score=True,
)

# Always report mean ± std, never just the mean
for metric, scores in results.items():
    print(f"{metric}: {scores.mean():.4f} ± {scores.std():.4f}")
```

For time series: **always** `TimeSeriesSplit`, never random `KFold`.

---

## 5. Hyperparameter tuning with Optuna

```python
import optuna
from sklearn.model_selection import cross_val_score
from lightgbm import LGBMClassifier

def objective(trial: optuna.Trial) -> float:
    params = {
        "n_estimators": trial.suggest_int("n_estimators", 100, 1000),
        "learning_rate": trial.suggest_float("learning_rate", 1e-3, 0.3, log=True),
        "max_depth": trial.suggest_int("max_depth", 3, 10),
        "num_leaves": trial.suggest_int("num_leaves", 20, 300),
        "subsample": trial.suggest_float("subsample", 0.6, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.6, 1.0),
        "min_child_samples": trial.suggest_int("min_child_samples", 5, 100),
        "random_state": 42,
    }
    model = LGBMClassifier(**params)
    scores = cross_val_score(model, X_train, y_train, cv=cv, scoring="roc_auc", n_jobs=-1)
    return scores.mean()

study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=42))
study.optimize(objective, n_trials=100, show_progress_bar=True)

best_params = study.best_params
print(f"Best ROC-AUC: {study.best_value:.4f}")
```

**Rule:** tuning uses val set, never test. Save best params as a versioned artifact.

---

## 6. Feature importance

```python
import shap

explainer = shap.TreeExplainer(model)
shap_values = explainer.shap_values(X_val)

# Summary plot
shap.summary_plot(shap_values, X_val, feature_names=feature_names)

# Permutation importance (model-agnostic)
from sklearn.inspection import permutation_importance
result = permutation_importance(model, X_val, y_val, n_repeats=10, random_state=42)
```

Use permutation importance over feature_importances_ for a less biased estimate.

---

## 7. Handling class imbalance

```python
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline as ImbPipeline

# SMOTE only on train, never on val/test
pipeline = ImbPipeline([
    ("preprocessor", preprocessor),
    ("sampler", SMOTE(random_state=42)),  # applied only during fit
    ("model", LGBMClassifier(random_state=42)),
])

# Alternative: class weights (simpler, often as effective)
model = LGBMClassifier(class_weight="balanced", random_state=42)
```

Prefer `class_weight="balanced"` over SMOTE as a first attempt — simpler and avoids synthetic sample artifacts.
