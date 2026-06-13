"""Tests for src/ml/pipeline.py and src/ml/storage.py (T015)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest
from sklearn.pipeline import Pipeline
from src.customers.constants import CATEGORICAL_COLUMNS, FEATURE_COLUMNS
from src.ml.pipeline import build_pipeline

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLE_CSV = PROJECT_ROOT / "data" / "gdc_customer_billing_sample.csv"


def _load_sample() -> pd.DataFrame:
    df = pd.read_csv(SAMPLE_CSV)
    df["city"] = df["city"].str.strip().str.lower()
    df["consumption_trend"] = (
        df["consumption_trend"].fillna("unknown").str.strip().replace("", "unknown")
    )
    return df[FEATURE_COLUMNS]


# ---------------------------------------------------------------------------
# build_pipeline
# ---------------------------------------------------------------------------


class TestBuildPipeline:
    def test_returns_sklearn_pipeline(self) -> None:
        assert isinstance(build_pipeline(), Pipeline)

    def test_pipeline_has_preprocessor_step(self) -> None:
        pipe = build_pipeline()
        assert "preprocessor" in pipe.named_steps

    def test_all_feature_columns_covered(self) -> None:
        """ColumnTransformer must handle every column in FEATURE_COLUMNS."""
        from sklearn.compose import ColumnTransformer

        pipe = build_pipeline()
        ct: ColumnTransformer = pipe.named_steps["preprocessor"]
        covered: set[str] = set()
        for _, _, cols in ct.transformers:
            covered.update(cols)
        assert covered == set(FEATURE_COLUMNS), (
            f"Missing columns: {set(FEATURE_COLUMNS) - covered}; "
            f"Extra: {covered - set(FEATURE_COLUMNS)}"
        )

    def test_categorical_columns_use_ordinal_encoder(self) -> None:
        from sklearn.preprocessing import OrdinalEncoder

        pipe = build_pipeline()
        ct = pipe.named_steps["preprocessor"]
        cat_encoders = {
            cols[0]: transformer
            for _, transformer, cols in ct.transformers
            if cols[0] in CATEGORICAL_COLUMNS
        }
        for col, enc in cat_encoders.items():
            assert isinstance(enc, OrdinalEncoder), f"{col} must use OrdinalEncoder"
            assert enc.handle_unknown == "use_encoded_value", (
                f"{col}: handle_unknown must be 'use_encoded_value'"
            )

    def test_avg_monthly_uses_imputer(self) -> None:
        from sklearn.impute import SimpleImputer

        pipe = build_pipeline()
        ct = pipe.named_steps["preprocessor"]
        for _, transformer, cols in ct.transformers:
            if "avg_monthly_consumption_m3" in cols:
                assert isinstance(transformer, SimpleImputer)
                assert transformer.strategy == "median"
                return
        pytest.fail("avg_monthly_consumption_m3 must have a SimpleImputer")

    @pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")
    def test_fit_transform_real_csv_no_nan(self) -> None:
        """Acceptance criterion T015: fit_transform on 1200-row CSV produces no NaN."""
        x_data = _load_sample()
        pipe = build_pipeline()
        result = pipe.fit_transform(x_data)

        assert result.shape[0] == 1200, f"Expected 1200 rows, got {result.shape[0]}"
        assert result.shape[1] == len(FEATURE_COLUMNS), (
            f"Expected {len(FEATURE_COLUMNS)} cols, got {result.shape[1]}"
        )
        nan_count = np.isnan(result.astype(float)).sum()
        assert nan_count == 0, f"Expected 0 NaN values, got {nan_count}"

    @pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")
    def test_transform_handles_unknown_category(self) -> None:
        """OrdinalEncoder must not raise for unseen city/category in inference."""
        x_train = _load_sample()
        pipe = build_pipeline()
        pipe.fit(x_train)

        # Build a single-row DataFrame with unknown city
        row = x_train.iloc[[0]].copy()
        row["city"] = "ciudad_desconocida_xyz"
        row["consumption_trend"] = "categoria_nueva"

        result = pipe.transform(row)
        assert result.shape == (1, len(FEATURE_COLUMNS))
        assert not np.isnan(result.astype(float)).any()

    @pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")
    def test_transform_handles_null_avg_monthly(self) -> None:
        """Null avg_monthly_consumption_m3 must be imputed (not produce NaN)."""
        x_train = _load_sample()
        pipe = build_pipeline()
        pipe.fit(x_train)

        row = x_train.iloc[[0]].copy()
        row["avg_monthly_consumption_m3"] = np.nan

        result = pipe.transform(row)
        assert not np.isnan(result.astype(float)).any()


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------


class TestStorage:
    def test_save_and_load_roundtrip(self, tmp_path: Path) -> None:
        from src.ml.storage import load_artifact, save_artifact

        obj = {"key": "value", "num": 42}
        with patch("src.ml.storage.get_settings") as mock_settings:
            mock_settings.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            saved_path = save_artifact(obj, "v1")

        assert saved_path.exists()
        assert saved_path.suffix == ".joblib"
        assert saved_path.name == "v1.joblib"

        loaded = load_artifact(saved_path)
        assert loaded == obj

    def test_save_creates_parent_dirs(self, tmp_path: Path) -> None:
        from src.ml.storage import save_artifact

        nested = tmp_path / "deep" / "nested"
        with patch("src.ml.storage.get_settings") as mock_settings:
            mock_settings.return_value.MODEL_STORAGE_DIR = str(nested)
            path = save_artifact({"x": 1}, "v2")

        assert path.exists()

    def test_load_artifact_from_path_str(self, tmp_path: Path) -> None:
        from src.ml.storage import load_artifact, save_artifact

        obj = [1, 2, 3]
        with patch("src.ml.storage.get_settings") as mock_settings:
            mock_settings.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            saved_path = save_artifact(obj, "v3")

        # Pass as string, not Path
        loaded = load_artifact(str(saved_path))
        assert loaded == obj
