"""Tests for T017: _profiles_to_df helper in training tasks."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pandas as pd
import pytest
from src.customers.constants import FEATURE_COLUMNS
from src.training.tasks import _profiles_to_df


def _make_profile(**overrides: object) -> MagicMock:
    defaults: dict[str, object] = {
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
        "defaulted_next_month": False,
    }
    defaults.update(overrides)
    return MagicMock(**defaults)


class TestProfilesToDf:
    def test_returns_dataframe(self) -> None:
        df = _profiles_to_df([_make_profile()])
        assert isinstance(df, pd.DataFrame)

    def test_shape_matches_profiles(self) -> None:
        profiles = [_make_profile() for _ in range(5)]
        df = _profiles_to_df(profiles)
        assert df.shape == (5, len(FEATURE_COLUMNS) + 1)

    def test_columns_are_feature_columns_plus_target(self) -> None:
        df = _profiles_to_df([_make_profile()])
        assert list(df.columns) == [*FEATURE_COLUMNS, "defaulted_next_month"]

    def test_decimal_avg_monthly_converted_to_float(self) -> None:
        df = _profiles_to_df([_make_profile(avg_monthly_consumption_m3=Decimal("22.75"))])
        assert isinstance(df["avg_monthly_consumption_m3"].iloc[0], float)
        assert df["avg_monthly_consumption_m3"].iloc[0] == pytest.approx(22.75)

    def test_null_avg_monthly_becomes_nan(self) -> None:
        df = _profiles_to_df([_make_profile(avg_monthly_consumption_m3=None)])
        assert pd.isna(df["avg_monthly_consumption_m3"].iloc[0])

    def test_decimal_total_debt_converted_to_float(self) -> None:
        df = _profiles_to_df([_make_profile(total_debt_cop=Decimal("123456.78"))])
        assert isinstance(df["total_debt_cop"].iloc[0], float)
        assert df["total_debt_cop"].iloc[0] == pytest.approx(123456.78)

    def test_bool_label_true_becomes_1(self) -> None:
        df = _profiles_to_df([_make_profile(defaulted_next_month=True)])
        assert df["defaulted_next_month"].iloc[0] == 1

    def test_bool_label_false_becomes_0(self) -> None:
        df = _profiles_to_df([_make_profile(defaulted_next_month=False)])
        assert df["defaulted_next_month"].iloc[0] == 0

    def test_empty_profiles_returns_empty_df(self) -> None:
        df = _profiles_to_df([])
        assert df.empty
        assert list(df.columns) == [*FEATURE_COLUMNS, "defaulted_next_month"]
