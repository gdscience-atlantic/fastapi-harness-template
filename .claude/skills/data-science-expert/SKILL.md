---
name: data-science-expert
description: "Expert-level data science, machine learning, and investigative deep learning patterns. Use proactively whenever the task involves data analysis, statistical modeling, ML pipelines, neural network training, experiment design, model evaluation, or research reporting. This is the canonical reference for any data-heavy or ML work in the project."
---

# Data Science, ML & Deep Learning Expert Skill

Expert patterns for rigorous, reproducible data science: from raw data exploration to publishable results. The north star is always **reproducibility, traceability, and scientific honesty**.

---

## Core principles (non-negotiable)

1. **Hypothesis first.** Define the question and success criterion *before* looking at results.
2. **Strict data splits.** Train/val/test are defined once at the start; test is never touched until final evaluation.
3. **Baseline before complexity.** Establish a simple baseline (mean predictor, logistic regression, dummy model) first. Every improvement is measured against it.
4. **Fix all seeds.** `random_state`, `torch.manual_seed`, `np.random.seed` everywhere. No exceptions.
5. **Business metric over model metric.** Accuracy is often irrelevant — define the metric that matters to the actual problem before modeling.
6. **Document failures.** Failed experiments are as valuable as successful ones.

---

## Investigative workflow

```
1. Define question / hypothesis
        ↓
2. EDA — understand data before modeling
        ↓
3. Reproducible preprocessing & feature engineering
        ↓
4. Baseline (simple model, clear metrics)
        ↓
5. Incremental experimentation (one factor at a time)
        ↓
6. Rigorous evaluation (hold-out, bootstrapping, confidence intervals)
        ↓
7. Error analysis (where does the model fail? why?)
        ↓
8. Conclusions and reproducible documentation
```

Never jump from step 2 to step 5. Error analysis (step 7) is as important as the final metric.

---

## Quick reference — model selection

| Scenario | Models to try | Order |
|----------|--------------|-------|
| Tabular, enough data | XGBoost, LightGBM, CatBoost | LightGBM → XGBoost → ensemble |
| Tabular, scarce data | Logistic/Ridge/Lasso, SVM | Strong regularization |
| Interpretability required | Logistic Regression, Decision Tree, EBM | Avoid black boxes |
| Imbalanced classes | With `class_weight`, SMOTE only in train | Never SMOTE val/test |
| Vision | ResNet, EfficientNet, ViT | Use `timm` pretrained |
| Text / NLP | BERT, RoBERTa, fine-tuned LLM | HuggingFace Transformers |
| Time series | TFT, PatchTST, N-BEATS | `pytorch-forecasting` |
| Graphs | GCN, GAT, GraphSAGE | PyTorch Geometric |

---

## Quick reference — metrics by problem type

| Problem | Primary metrics | Notes |
|---------|----------------|-------|
| Binary classification (balanced) | ROC-AUC, F1, Accuracy | |
| Binary classification (imbalanced) | PR-AUC, F1, MCC | Imbalance > 5:1 |
| Multiclass | F1-macro, F1-weighted, Cohen's Kappa | Depends on class importance |
| Regression | RMSE, MAE, R², MAPE | RMSE penalizes outliers |
| Ranking | NDCG, MAP, MRR | Recommendation systems |
| Generation | BLEU, ROUGE, BERTScore | Always add human eval |

Always report metrics with **confidence intervals**, not just point estimates.

---

## Ecosystem tools

| Category | Tool | When to use |
|----------|------|-------------|
| Data manipulation | pandas, polars | pandas <10M rows; polars beyond |
| Visualization | matplotlib, seaborn, plotly | seaborn for stats; plotly for interactive |
| Classical ML | scikit-learn, LightGBM, XGBoost | |
| DL framework | PyTorch (preferred), TensorFlow | PyTorch for research |
| NLP / LLMs | HuggingFace Transformers, PEFT | Fine-tuning and evaluation |
| Vision | torchvision, timm, albumentations | timm for pretrained backbones |
| Hyperparameter opt. | Optuna, Ray Tune | Optuna for single-machine |
| Experiment tracking | MLflow (local), W&B (team) | |
| Interpretability | SHAP, LIME, Captum | SHAP for tabular; Captum for DL |

---

## References (read when you need depth)

- [`references/ml-patterns.md`](references/ml-patterns.md) — EDA checklist, sklearn pipelines, leakage detection, cross-validation, hyperparameter tuning with Optuna.
- [`references/deep-learning.md`](references/deep-learning.md) — PyTorch training loop, LR scheduling, debugging symptoms, HuggingFace fine-tuning, DL architecture guide.
- [`references/research-workflow.md`](references/research-workflow.md) — Experiment tracking (MLflow, W&B), reproducibility structure, evaluation with confidence intervals, reporting template, anti-patterns.
