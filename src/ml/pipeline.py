import numpy as np
from sklearn.compose import ColumnTransformer  # type: ignore[import-untyped]
from sklearn.impute import SimpleImputer  # type: ignore[import-untyped]
from sklearn.pipeline import Pipeline  # type: ignore[import-untyped]
from sklearn.preprocessing import (  # type: ignore[import-untyped]
    FunctionTransformer,
    OrdinalEncoder,
)

from src.customers.constants import CATEGORICAL_COLUMNS, FEATURE_COLUMNS


def _to_float(X: np.ndarray) -> np.ndarray:  # noqa: N803
    return X.astype(float)


def build_pipeline() -> Pipeline:
    """Build the ML preprocessing pipeline.

    Input: DataFrame with columns in FEATURE_COLUMNS order.
    Transformations (in FEATURE_COLUMNS order so output order matches input):
    - 4 categorical columns → OrdinalEncoder(handle_unknown="use_encoded_value")
    - avg_monthly_consumption_m3 → median imputation (plan §12: 91 nulls in dataset)
    - had_service_cut → cast to float (bool → 0.0/1.0)
    - All other numeric columns → passthrough
    """
    cat_set = set(CATEGORICAL_COLUMNS)
    transformers: list[tuple[str, object, list[str]]] = []

    for col in FEATURE_COLUMNS:
        if col in cat_set:
            transformers.append(
                (
                    f"cat_{col}",
                    OrdinalEncoder(
                        handle_unknown="use_encoded_value",
                        unknown_value=-1,
                        encoded_missing_value=-1,
                    ),
                    [col],
                )
            )
        elif col == "avg_monthly_consumption_m3":
            transformers.append(("impute_avg", SimpleImputer(strategy="median"), [col]))
        elif col == "had_service_cut":
            transformers.append(("bool_cut", FunctionTransformer(_to_float), [col]))
        else:
            transformers.append((f"pass_{col}", "passthrough", [col]))

    preprocessor = ColumnTransformer(
        transformers=transformers,
        remainder="drop",
        verbose_feature_names_out=False,
    )
    return Pipeline(steps=[("preprocessor", preprocessor)])
