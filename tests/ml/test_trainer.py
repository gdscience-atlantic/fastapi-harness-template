"""Tests for T016: trainer, predictor, and registry."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from lightgbm import LGBMClassifier
from sklearn.pipeline import Pipeline
from src.customers.constants import FEATURE_COLUMNS
from src.ml.pipeline import build_pipeline

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLE_CSV = PROJECT_ROOT / "data" / "gdc_customer_billing_sample.csv"
SKIP_NO_CSV = pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")


def _load_training_df() -> pd.DataFrame:
    df = pd.read_csv(SAMPLE_CSV, dtype=str)
    df["city"] = df["city"].str.strip().str.lower()
    df["consumption_trend"] = (
        df["consumption_trend"].fillna("unknown").str.strip().replace("", "unknown")
    )
    for col in [
        "stratum",
        "months_as_customer",
        "avg_monthly_consumption_m3",
        "last_3_invoices_paid",
        "days_overdue_last_invoice",
        "total_debt_cop",
        "num_payment_agreements",
        "had_service_cut",
        "pqr_last_6months",
        "defaulted_next_month",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["defaulted_next_month"])


def _make_mock_db() -> AsyncMock:
    db = AsyncMock()
    db.execute = AsyncMock(return_value=MagicMock())
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    return db


def _build_small_model(rows_df: pd.DataFrame) -> Pipeline:
    x_data = rows_df[FEATURE_COLUMNS]
    y = rows_df["defaulted_next_month"].astype(int)
    preprocessor = build_pipeline().named_steps["preprocessor"]
    model = Pipeline(
        [
            ("preprocessor", preprocessor),
            (
                "classifier",
                LGBMClassifier(class_weight="balanced", random_state=42, n_estimators=10),
            ),
        ]
    )
    model.fit(x_data, y)
    return model


# ---------------------------------------------------------------------------
# trainer.train
# ---------------------------------------------------------------------------


class TestTrain:
    @SKIP_NO_CSV
    @pytest.mark.asyncio
    async def test_returns_pipeline_and_metrics_dict(self, tmp_path: Path) -> None:
        from src.ml.trainer import train

        rows_df = _load_training_df()
        db = _make_mock_db()

        with patch("src.ml.storage.get_settings") as mock_cfg:
            mock_cfg.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            pipeline, metrics = await train(db, rows_df)

        assert isinstance(pipeline, Pipeline)
        assert "pr_auc" in metrics and "roc_auc" in metrics

    @SKIP_NO_CSV
    @pytest.mark.asyncio
    async def test_metrics_in_valid_range(self, tmp_path: Path) -> None:
        from src.ml.trainer import train

        rows_df = _load_training_df()
        db = _make_mock_db()

        with patch("src.ml.storage.get_settings") as mock_cfg:
            mock_cfg.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            _, metrics = await train(db, rows_df)

        assert 0.0 <= metrics["pr_auc"] <= 1.0
        assert 0.0 <= metrics["roc_auc"] <= 1.0

    @SKIP_NO_CSV
    @pytest.mark.asyncio
    async def test_saves_joblib_artifact(self, tmp_path: Path) -> None:
        from src.ml.trainer import train

        rows_df = _load_training_df()
        db = _make_mock_db()

        with patch("src.ml.storage.get_settings") as mock_cfg:
            mock_cfg.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            await train(db, rows_df)

        assert len(list(tmp_path.glob("*.joblib"))) == 1  # noqa: ASYNC240

    @SKIP_NO_CSV
    @pytest.mark.asyncio
    async def test_archives_previous_and_creates_active(self, tmp_path: Path) -> None:
        from src.ml.trainer import train

        rows_df = _load_training_df()
        db = _make_mock_db()

        with patch("src.ml.storage.get_settings") as mock_cfg:
            mock_cfg.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            await train(db, rows_df)

        db.execute.assert_called_once()
        db.add.assert_called_once()
        db.commit.assert_called_once()
        db.refresh.assert_called_once()

    @SKIP_NO_CSV
    @pytest.mark.asyncio
    async def test_returned_pipeline_can_predict(self, tmp_path: Path) -> None:
        from src.ml.trainer import train

        rows_df = _load_training_df()
        db = _make_mock_db()

        with patch("src.ml.storage.get_settings") as mock_cfg:
            mock_cfg.return_value.MODEL_STORAGE_DIR = str(tmp_path)
            pipeline, _ = await train(db, rows_df)

        sample = rows_df[FEATURE_COLUMNS].head(5)
        probas = pipeline.predict_proba(sample)[:, 1]
        assert probas.shape == (5,)
        assert ((probas >= 0) & (probas <= 1)).all()


# ---------------------------------------------------------------------------
# predictor.predict_batch
# ---------------------------------------------------------------------------


class TestPredictBatch:
    @SKIP_NO_CSV
    def test_returns_correct_shapes(self) -> None:
        from src.ml.predictor import predict_batch

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(10)

        probas, preds = predict_batch(model, sample)

        assert probas.shape == (10,)
        assert preds.shape == (10,)

    @SKIP_NO_CSV
    def test_probabilities_in_0_1_range(self) -> None:
        from src.ml.predictor import predict_batch

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(20)

        probas, _ = predict_batch(model, sample)

        assert ((probas >= 0) & (probas <= 1)).all()

    @SKIP_NO_CSV
    def test_predictions_are_binary(self) -> None:
        from src.ml.predictor import predict_batch

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(20)

        _, preds = predict_batch(model, sample)

        assert set(np.unique(preds)).issubset({0, 1})


# ---------------------------------------------------------------------------
# predictor.compute_shap
# ---------------------------------------------------------------------------


class TestComputeShap:
    @SKIP_NO_CSV
    def test_returns_one_list_per_row(self) -> None:
        from src.ml.predictor import compute_shap

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(5)

        result = compute_shap(model, sample)

        assert len(result) == 5

    @SKIP_NO_CSV
    def test_each_row_has_one_contrib_per_feature(self) -> None:
        from src.ml.predictor import compute_shap

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(3)

        result = compute_shap(model, sample)

        for row_contribs in result:
            assert len(row_contribs) == len(FEATURE_COLUMNS)

    @SKIP_NO_CSV
    def test_contribution_dicts_have_required_keys(self) -> None:
        from src.ml.predictor import compute_shap

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(2)

        result = compute_shap(model, sample)

        for row_contribs in result:
            for contrib in row_contribs:
                assert set(contrib.keys()) == {"feature", "value", "direction"}
                assert contrib["direction"] in {"increases", "decreases"}
                assert isinstance(contrib["value"], float)

    @SKIP_NO_CSV
    def test_feature_names_match_feature_columns(self) -> None:
        from src.ml.predictor import compute_shap

        rows_df = _load_training_df()
        model = _build_small_model(rows_df)
        sample = rows_df[FEATURE_COLUMNS].head(1)

        result = compute_shap(model, sample)

        actual_features = [c["feature"] for c in result[0]]
        assert actual_features == FEATURE_COLUMNS


# ---------------------------------------------------------------------------
# registry.get_active_model
# ---------------------------------------------------------------------------


class TestGetActiveModel:
    @pytest.mark.asyncio
    async def test_returns_model_when_active_exists(self) -> None:
        from src.ml.registry import get_active_model

        mock_model = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_model
        db = AsyncMock()
        db.execute = AsyncMock(return_value=mock_result)

        result = await get_active_model(db)

        assert result is mock_model

    @pytest.mark.asyncio
    async def test_returns_none_when_no_active_model(self) -> None:
        from src.ml.registry import get_active_model

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute = AsyncMock(return_value=mock_result)

        result = await get_active_model(db)

        assert result is None
