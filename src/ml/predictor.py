from typing import Any

import numpy as np
import pandas as pd
import shap  # type: ignore[import-untyped]

from src.customers.constants import FEATURE_COLUMNS


def predict_batch(
    model_obj: Any,
    features_df: pd.DataFrame,
) -> tuple[np.ndarray, np.ndarray]:
    probabilities: np.ndarray = model_obj.predict_proba(features_df)[:, 1]
    predictions: np.ndarray = model_obj.predict(features_df)
    return probabilities, predictions


def compute_shap(
    model_obj: Any,
    features_df: pd.DataFrame,
) -> list[list[dict[str, Any]]]:
    preprocessor = model_obj.named_steps["preprocessor"]
    classifier = model_obj.named_steps["classifier"]

    x_transformed = preprocessor.transform(features_df)
    explainer = shap.TreeExplainer(classifier)
    shap_values = explainer.shap_values(x_transformed)

    # Binary classification: shap_values is an ndarray or list[ndarray] (positive class at [1]).
    shap_array: np.ndarray = shap_values[1] if isinstance(shap_values, list) else shap_values

    result: list[list[dict[str, Any]]] = []
    for row_vals in shap_array:
        contributions = [
            {
                "feature": feat,
                "value": float(val),
                "direction": "increases" if val >= 0 else "decreases",
            }
            for feat, val in zip(FEATURE_COLUMNS, row_vals, strict=True)
        ]
        result.append(contributions)

    return result
