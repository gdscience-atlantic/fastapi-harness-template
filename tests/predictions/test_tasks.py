"""Tests for T021: score_batch Celery task helpers and async core."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from src.customers.constants import FEATURE_COLUMNS
from src.predictions.tasks import _profiles_to_features_df, _top_shap

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_profile(**overrides: object) -> MagicMock:
    defaults: dict[str, object] = {
        "customer_id": "C001",
        "stratum": 3,
        "city": "bogota",
        "contract_type": "regular",
        "months_as_customer": 12,
        "avg_monthly_consumption_m3": Decimal("15.5"),
        "last_3_invoices_paid": 2,
        "days_overdue_last_invoice": 0,
        "total_debt_cop": Decimal("50000"),
        "num_payment_agreements": 1,
        "had_service_cut": False,
        "last_contact_channel": "app",
        "pqr_last_6months": 0,
        "consumption_trend": "stable",
    }
    defaults.update(overrides)
    return MagicMock(**defaults)


def _shap_row(values: list[float]) -> list[dict]:
    return [
        {
            "feature": FEATURE_COLUMNS[i],
            "value": v,
            "direction": "increases" if v >= 0 else "decreases",
        }
        for i, v in enumerate(values)
    ]


# ---------------------------------------------------------------------------
# TestProfilesToFeaturesDF
# ---------------------------------------------------------------------------


class TestProfilesToFeaturesDF:
    def test_returns_dataframe(self) -> None:
        df = _profiles_to_features_df([_make_profile()])
        assert isinstance(df, pd.DataFrame)

    def test_columns_are_exactly_feature_columns(self) -> None:
        df = _profiles_to_features_df([_make_profile()])
        assert list(df.columns) == FEATURE_COLUMNS

    def test_no_target_column(self) -> None:
        df = _profiles_to_features_df([_make_profile()])
        assert "defaulted_next_month" not in df.columns

    def test_shape_matches_profiles(self) -> None:
        profiles = [_make_profile(customer_id=f"C{i:03d}") for i in range(4)]
        df = _profiles_to_features_df(profiles)
        assert df.shape == (4, len(FEATURE_COLUMNS))

    def test_decimal_avg_monthly_converted_to_float(self) -> None:
        df = _profiles_to_features_df([_make_profile(avg_monthly_consumption_m3=Decimal("22.75"))])
        assert isinstance(df["avg_monthly_consumption_m3"].iloc[0], float)
        assert df["avg_monthly_consumption_m3"].iloc[0] == pytest.approx(22.75)

    def test_null_avg_monthly_becomes_none_or_nan(self) -> None:
        df = _profiles_to_features_df([_make_profile(avg_monthly_consumption_m3=None)])
        assert pd.isna(df["avg_monthly_consumption_m3"].iloc[0])

    def test_decimal_total_debt_converted_to_float(self) -> None:
        df = _profiles_to_features_df([_make_profile(total_debt_cop=Decimal("99999.99"))])
        assert df["total_debt_cop"].iloc[0] == pytest.approx(99999.99)

    def test_empty_profiles_returns_empty_dataframe(self) -> None:
        df = _profiles_to_features_df([])
        assert df.empty
        assert list(df.columns) == FEATURE_COLUMNS


# ---------------------------------------------------------------------------
# TestTopShap
# ---------------------------------------------------------------------------


class TestTopShap:
    def test_returns_top_5_by_absolute_value(self) -> None:
        values = [0.1, -0.9, 0.3, -0.7, 0.5, -0.2, 0.8, 0.4, -0.6, 0.05, 0.15, 0.25, 0.35]
        # pad to len(FEATURE_COLUMNS)
        padded = values + [0.0] * (len(FEATURE_COLUMNS) - len(values))
        row = _shap_row(padded)
        result = _top_shap(row)
        assert len(result) == 5
        returned_values = [abs(c["value"]) for c in result]
        assert returned_values == sorted(returned_values, reverse=True)

    def test_direction_positive_maps_to_increases_risk(self) -> None:
        row = _shap_row([0.5] + [0.0] * (len(FEATURE_COLUMNS) - 1))
        result = _top_shap(row, n=1)
        assert result[0]["direction"] == "increases_risk"

    def test_direction_zero_maps_to_increases_risk(self) -> None:
        row = _shap_row([0.0] * len(FEATURE_COLUMNS))
        result = _top_shap(row, n=1)
        assert result[0]["direction"] == "increases_risk"

    def test_direction_negative_maps_to_decreases_risk(self) -> None:
        row = _shap_row([-0.3] + [0.0] * (len(FEATURE_COLUMNS) - 1))
        result = _top_shap(row, n=1)
        assert result[0]["direction"] == "decreases_risk"

    def test_fewer_than_n_items_returns_all(self) -> None:
        row = _shap_row([0.1, 0.2])
        result = _top_shap(row, n=5)
        assert len(result) == 2

    def test_sorts_by_magnitude_not_raw_value(self) -> None:
        row = _shap_row([-0.9, 0.5] + [0.0] * (len(FEATURE_COLUMNS) - 2))
        result = _top_shap(row, n=2)
        assert abs(result[0]["value"]) >= abs(result[1]["value"])
        assert result[0]["value"] == pytest.approx(-0.9)

    def test_output_keys(self) -> None:
        row = _shap_row([0.1] * len(FEATURE_COLUMNS))
        result = _top_shap(row, n=3)
        for item in result:
            assert set(item.keys()) == {"feature", "value", "direction"}


# ---------------------------------------------------------------------------
# TestAsyncScoreBatch
# ---------------------------------------------------------------------------


def _make_batch(batch_id: int = 1, status: str = "pending") -> MagicMock:
    b = MagicMock()
    b.id = batch_id
    b.status = status
    b.model_id = None
    b.error_message = None
    return b


def _make_item(customer_id: str, item_id: int = 1) -> MagicMock:
    item = MagicMock()
    item.id = item_id
    item.customer_id = customer_id
    item.status = "no_history"
    item.recommendation = None
    item.default_probability = None
    item.shap_contributions = None
    item.predicted_at = None
    return item


def _make_active_model(model_id: int = 42) -> MagicMock:
    m = MagicMock()
    m.id = model_id
    m.artifact_path = "/models/v1.joblib"
    return m


def _build_db_side_effects(
    batch: MagicMock | None,
    items: list[MagicMock],
    profiles: list[MagicMock],
) -> list:
    """Build ordered side_effect list for db.execute calls in _async_score_batch."""
    batch_scalars = MagicMock()
    batch_scalars.scalar_one_or_none.return_value = batch

    items_scalars = MagicMock()
    items_scalars.scalars.return_value.all.return_value = items

    profiles_scalars = MagicMock()
    profiles_scalars.scalars.return_value.all.return_value = profiles

    return [batch_scalars, items_scalars, profiles_scalars]


class TestAsyncScoreBatch:
    async def _run(self, batch_id: int) -> None:
        from src.predictions.tasks import _async_score_batch

        await _async_score_batch(batch_id)

    def _patch(self) -> dict:
        # Engine must be AsyncMock so `await engine.dispose()` works.
        return {
            "engine": patch("src.predictions.tasks.create_async_engine", return_value=AsyncMock()),
            "factory": patch("src.predictions.tasks.async_sessionmaker"),
            "get_active": patch("src.predictions.tasks.get_active_model"),
            "load": patch("src.predictions.tasks.ml_storage.load_artifact"),
            "predict": patch("src.predictions.tasks.ml_predictor.predict_batch"),
            "shap": patch("src.predictions.tasks.ml_predictor.compute_shap"),
        }

    @pytest.mark.asyncio
    async def test_batch_not_found_returns_early(self) -> None:
        db = AsyncMock()
        db.execute.return_value = MagicMock(scalar_one_or_none=MagicMock(return_value=None))

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"],
            patches["predict"],
            patches["shap"],
        ):
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            await self._run(batch_id=99)

        mock_active.assert_not_called()
        db.commit.assert_not_called()

    @pytest.mark.asyncio
    async def test_no_active_model_marks_batch_failed(self) -> None:
        batch = _make_batch(batch_id=1)
        db = AsyncMock()
        batch_result = MagicMock()
        batch_result.scalar_one_or_none.return_value = batch
        db.execute.return_value = batch_result

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"],
            patches["predict"],
            patches["shap"],
        ):
            mock_active.return_value = None
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            with pytest.raises(RuntimeError, match="No active model"):
                await self._run(batch_id=1)

        assert batch.status == "failed"
        assert batch.error_message is not None

    @pytest.mark.asyncio
    async def test_all_customers_without_profiles_get_no_history(self) -> None:
        batch = _make_batch(batch_id=2)
        item_a = _make_item("C001", 10)
        item_b = _make_item("C002", 11)
        active = _make_active_model()
        fake_model = MagicMock()

        db = AsyncMock()
        db.execute.side_effect = _build_db_side_effects(
            batch=batch,
            items=[item_a, item_b],
            profiles=[],  # no profiles found
        )

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"] as mock_load,
            patches["predict"] as mock_predict,
            patches["shap"] as mock_shap,
        ):
            mock_active.return_value = active
            mock_load.return_value = fake_model
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            await self._run(batch_id=2)

        mock_predict.assert_not_called()
        mock_shap.assert_not_called()
        assert item_a.status == "no_history"
        assert item_b.status == "no_history"
        assert item_a.recommendation is None
        assert item_b.default_probability is None
        assert batch.status == "completed"
        assert batch.model_id == active.id

    @pytest.mark.asyncio
    async def test_customers_with_profiles_are_scored(self) -> None:
        batch = _make_batch(batch_id=3)
        item_scored = _make_item("CUST_A", 20)
        item_no_hist = _make_item("CUST_MISSING", 21)

        profile_a = _make_profile(customer_id="CUST_A")
        active = _make_active_model()
        fake_model = MagicMock()

        db = AsyncMock()
        db.execute.side_effect = _build_db_side_effects(
            batch=batch,
            items=[item_scored, item_no_hist],
            profiles=[profile_a],
        )

        n_features = len(FEATURE_COLUMNS)
        shap_vals = [0.1 * (i + 1) for i in range(n_features)]
        shap_contribs = _shap_row(shap_vals)

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"] as mock_load,
            patches["predict"] as mock_predict,
            patches["shap"] as mock_shap,
        ):
            mock_active.return_value = active
            mock_load.return_value = fake_model
            mock_predict.return_value = (np.array([0.3]), np.array([0]))
            mock_shap.return_value = [shap_contribs]
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            await self._run(batch_id=3)

        assert item_scored.status == "scored"
        assert item_scored.recommendation == "approve"  # prob=0.3 < 0.5
        assert item_scored.default_probability == Decimal(str(round(0.3, 5)))
        assert item_scored.shap_contributions is not None
        assert len(item_scored.shap_contributions) == 5  # top-5

        assert item_no_hist.status == "no_history"
        assert item_no_hist.recommendation is None

    @pytest.mark.asyncio
    async def test_high_probability_produces_reject(self) -> None:
        batch = _make_batch(batch_id=4)
        item = _make_item("CUST_HIGH", 30)
        profile = _make_profile(customer_id="CUST_HIGH")
        active = _make_active_model()

        db = AsyncMock()
        db.execute.side_effect = _build_db_side_effects(
            batch=batch, items=[item], profiles=[profile]
        )

        n_features = len(FEATURE_COLUMNS)
        shap_contribs = _shap_row([0.05] * n_features)

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"] as mock_load,
            patches["predict"] as mock_predict,
            patches["shap"] as mock_shap,
        ):
            mock_active.return_value = active
            mock_load.return_value = MagicMock()
            mock_predict.return_value = (np.array([0.75]), np.array([1]))
            mock_shap.return_value = [shap_contribs]
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            await self._run(batch_id=4)

        assert item.recommendation == "reject"

    @pytest.mark.asyncio
    async def test_shap_direction_mapped_to_risk_labels(self) -> None:
        batch = _make_batch(batch_id=5)
        item = _make_item("CUST_DIR", 40)
        profile = _make_profile(customer_id="CUST_DIR")
        active = _make_active_model()

        db = AsyncMock()
        db.execute.side_effect = _build_db_side_effects(
            batch=batch, items=[item], profiles=[profile]
        )

        n_features = len(FEATURE_COLUMNS)
        # Alternate positive and negative so both directions appear
        values = [0.1 if i % 2 == 0 else -0.1 for i in range(n_features)]
        shap_contribs = _shap_row(values)

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"],
            patches["predict"] as mock_predict,
            patches["shap"] as mock_shap,
        ):
            mock_active.return_value = active
            mock_predict.return_value = (np.array([0.2]), np.array([0]))
            mock_shap.return_value = [shap_contribs]
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            await self._run(batch_id=5)

        stored = item.shap_contributions
        assert stored is not None
        directions = {c["direction"] for c in stored}
        assert directions == {"increases_risk", "decreases_risk"}

    @pytest.mark.asyncio
    async def test_exception_during_scoring_marks_batch_failed(self) -> None:
        batch = _make_batch(batch_id=6)
        batch_result = MagicMock(scalar_one_or_none=MagicMock(return_value=batch))
        active = _make_active_model()

        db = AsyncMock()
        db.execute.return_value = batch_result

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"] as mock_load,
            patches["predict"],
            patches["shap"],
        ):
            mock_active.return_value = active
            mock_load.side_effect = RuntimeError("disk error")
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            with pytest.raises(RuntimeError, match="disk error"):
                await self._run(batch_id=6)

        assert batch.status == "failed"
        assert "disk error" in batch.error_message

    @pytest.mark.asyncio
    async def test_error_message_is_truncated_to_1024_chars(self) -> None:
        batch = _make_batch(batch_id=7)
        batch_result = MagicMock(scalar_one_or_none=MagicMock(return_value=batch))
        active = _make_active_model()

        db = AsyncMock()
        db.execute.return_value = batch_result

        long_message = "x" * 2000

        patches = self._patch()
        with (
            patches["engine"],
            patches["factory"] as mock_factory,
            patches["get_active"] as mock_active,
            patches["load"] as mock_load,
            patches["predict"],
            patches["shap"],
        ):
            mock_active.return_value = active
            mock_load.side_effect = RuntimeError(long_message)
            session_cm = AsyncMock()
            session_cm.__aenter__.return_value = db
            mock_factory.return_value.return_value = session_cm

            with pytest.raises(RuntimeError):
                await self._run(batch_id=7)

        assert len(batch.error_message) <= 1024
