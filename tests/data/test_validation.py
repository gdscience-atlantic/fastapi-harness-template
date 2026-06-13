"""Unit tests for src/data/service.py validation logic (T014).

No DB required — upsert_profiles is patched.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pandas as pd
import pytest
from src.data.exceptions import EmptyFile, InvalidFile, MissingColumns
from src.data.service import _parse_bool, _validate_row, process_upload

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SAMPLE_CSV = PROJECT_ROOT / "data" / "gdc_customer_billing_sample.csv"

_ALL_COLS = [
    "customer_id",
    "stratum",
    "city",
    "contract_type",
    "months_as_customer",
    "avg_monthly_consumption_m3",
    "last_3_invoices_paid",
    "days_overdue_last_invoice",
    "total_debt_cop",
    "num_payment_agreements",
    "had_service_cut",
    "last_contact_channel",
    "pqr_last_6months",
    "consumption_trend",
    "defaulted_next_month",
]
_HEADER = ",".join(_ALL_COLS)


def _make_row(**kwargs: object) -> pd.Series:
    """Build a valid minimal pd.Series row; override any field via kwargs."""
    defaults: dict[str, object] = {
        "customer_id": "12345",
        "stratum": "3",
        "city": "barranquilla",
        "contract_type": "residential",
        "months_as_customer": "24",
        "avg_monthly_consumption_m3": "15.5",
        "last_3_invoices_paid": "2",
        "days_overdue_last_invoice": "0",
        "total_debt_cop": "50000.0",
        "num_payment_agreements": "1",
        "had_service_cut": "False",
        "last_contact_channel": "app",
        "pqr_last_6months": "0",
        "consumption_trend": "stable",
        "defaulted_next_month": "0",
    }
    defaults.update(kwargs)
    return pd.Series(defaults)


def _csv(*rows: str) -> bytes:
    return "\n".join([_HEADER, *rows]).encode()


# ---------------------------------------------------------------------------
# _parse_bool
# ---------------------------------------------------------------------------


class TestParseBool:
    @pytest.mark.parametrize(
        "val,expected",
        [
            ("1", True),
            ("true", True),
            ("True", True),
            ("TRUE", True),
            ("0", False),
            ("false", False),
            ("False", False),
            ("FALSE", False),
            ("1.0", True),
            ("0.0", False),
        ],
    )
    def test_valid_values(self, val: str, expected: bool) -> None:
        assert _parse_bool(val) is expected

    @pytest.mark.parametrize("val", ["yes", "no", "maybe", "2", "nan", ""])
    def test_invalid_returns_none(self, val: str) -> None:
        assert _parse_bool(val) is None


# ---------------------------------------------------------------------------
# _validate_row
# ---------------------------------------------------------------------------


class TestValidateRow:
    def test_valid_row_returns_record(self) -> None:
        record, error = _validate_row(_make_row(), row_num=2)
        assert error is None
        assert record is not None
        assert record["customer_id"] == "12345"

    def test_stratum_out_of_range_below(self) -> None:
        _, error = _validate_row(_make_row(stratum="0"), row_num=2)
        assert error is not None
        assert any("stratum" in e for e in error.errors)

    def test_stratum_out_of_range_above(self) -> None:
        _, error = _validate_row(_make_row(stratum="7"), row_num=2)
        assert error is not None
        assert any("stratum" in e for e in error.errors)

    def test_stratum_boundary_values_accepted(self) -> None:
        for val in ("1", "6"):
            _rec, error = _validate_row(_make_row(stratum=val), row_num=2)
            assert error is None, f"stratum={val} should be valid"

    def test_months_as_customer_negative_rejected(self) -> None:
        _, error = _validate_row(_make_row(months_as_customer="-1"), row_num=2)
        assert error is not None
        assert any("months_as_customer" in e for e in error.errors)

    def test_months_as_customer_zero_accepted(self) -> None:
        _rec, error = _validate_row(_make_row(months_as_customer="0"), row_num=2)
        assert error is None

    def test_last_3_invoices_paid_out_of_range(self) -> None:
        _, error = _validate_row(_make_row(last_3_invoices_paid="4"), row_num=2)
        assert error is not None

    def test_avg_monthly_null_accepted(self) -> None:
        """91 nulls in the sample CSV must not cause row rejection (plan §12)."""
        row = _make_row()
        row["avg_monthly_consumption_m3"] = float("nan")
        record, error = _validate_row(row, row_num=2)
        assert error is None
        assert record is not None
        assert record["avg_monthly_consumption_m3"] is None

    def test_negative_days_overdue_accepted(self) -> None:
        """Negative days_overdue must not cause row rejection (plan §12)."""
        record, error = _validate_row(_make_row(days_overdue_last_invoice="-5"), row_num=2)
        assert error is None
        assert record is not None
        assert record["days_overdue_last_invoice"] == -5

    def test_negative_total_debt_accepted(self) -> None:
        """Negative total_debt_cop must not cause row rejection (plan §12)."""
        record, error = _validate_row(_make_row(total_debt_cop="-1000.0"), row_num=2)
        assert error is None
        assert record is not None

    def test_defaulted_next_month_null_accepted(self) -> None:
        """Absent defaulted_next_month is nullable → accepted with None."""
        row = _make_row()
        row["defaulted_next_month"] = float("nan")
        record, error = _validate_row(row, row_num=2)
        assert error is None
        assert record is not None
        assert record["defaulted_next_month"] is None

    def test_row_number_in_error(self) -> None:
        _, error = _validate_row(_make_row(stratum="99"), row_num=42)
        assert error is not None
        assert error.row_number == 42


# ---------------------------------------------------------------------------
# process_upload — pure logic tests (upsert_profiles mocked)
# ---------------------------------------------------------------------------


class TestProcessUpload:
    @pytest.fixture
    def mock_upsert(self) -> AsyncMock:
        with patch("src.data.service.upsert_profiles", new_callable=AsyncMock) as m:
            m.return_value = 0
            yield m

    async def test_invalid_csv_raises(self, mock_upsert: AsyncMock) -> None:
        import pandas as pd

        db = AsyncMock()
        with (
            patch("src.data.service.pd.read_csv", side_effect=pd.errors.ParserError("boom")),
            pytest.raises(InvalidFile),
        ):
            await process_upload(db, b"some bytes", "bad.csv")

    async def test_missing_columns_raises(self, mock_upsert: AsyncMock) -> None:
        db = AsyncMock()
        with pytest.raises(MissingColumns) as exc_info:
            await process_upload(db, b"customer_id,stratum\n1,2\n", "missing.csv")
        assert exc_info.value.code == "MISSING_COLUMNS"

    async def test_empty_file_raises(self, mock_upsert: AsyncMock) -> None:
        db = AsyncMock()
        with pytest.raises(EmptyFile):
            await process_upload(db, _HEADER.encode(), "empty.csv")

    async def test_city_normalized_to_lowercase(self, mock_upsert: AsyncMock) -> None:
        """'BARRANQUILLA', 'barranquilla', 'Barranquilla' → 'barranquilla' before upsert."""
        db = AsyncMock()
        rows = [
            "12345,3,BARRANQUILLA,residential,24,15.5,2,0,50000.0,1,False,app,0,stable,0",
            "12346,3,barranquilla,residential,24,15.5,2,0,50000.0,1,False,app,0,stable,0",
            "12347,3,Barranquilla,residential,24,15.5,2,0,50000.0,1,False,app,0,stable,0",
        ]
        result = await process_upload(db, _csv(*rows), "test.csv")

        assert result.accepted == 3
        assert result.rejected == 0
        call_args = mock_upsert.call_args[0][1]
        for rec in call_args:
            assert rec["city"] == "barranquilla", f"city not normalized: {rec['city']!r}"

    async def test_consumption_trend_empty_becomes_unknown(self, mock_upsert: AsyncMock) -> None:
        """Empty consumption_trend → 'unknown' (plan §12)."""
        db = AsyncMock()
        row = "12345,3,barranquilla,residential,24,15.5,2,0,50000.0,1,False,app,0,,0"
        result = await process_upload(db, _csv(row), "test.csv")

        assert result.accepted == 1
        call_args = mock_upsert.call_args[0][1]
        assert call_args[0]["consumption_trend"] == "unknown"

    @pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")
    async def test_real_csv_accepted_count(self, mock_upsert: AsyncMock) -> None:
        """Real 1200-row CSV must have accepted >= 1100 (acceptance criterion T014)."""
        db = AsyncMock()
        result = await process_upload(db, SAMPLE_CSV.read_bytes(), SAMPLE_CSV.name)

        assert result.accepted >= 1100, (
            f"Expected >= 1100 accepted rows, got {result.accepted} "
            f"(rejected={result.rejected}, first errors={result.row_errors[:3]})"
        )

    @pytest.mark.skipif(not SAMPLE_CSV.exists(), reason="Sample CSV not available")
    async def test_real_csv_no_rejected_for_negatives(self, mock_upsert: AsyncMock) -> None:
        """No row should be rejected because of negative days_overdue or total_debt."""
        db = AsyncMock()
        result = await process_upload(db, SAMPLE_CSV.read_bytes(), SAMPLE_CSV.name)

        neg_errors = [
            e
            for e in result.row_errors
            if any("days_overdue" in err or "total_debt" in err for err in e.errors)
        ]
        assert neg_errors == [], f"Rows rejected for negative values: {neg_errors}"
