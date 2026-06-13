"""Unit tests for src/customers/service.py (T014).

DB interactions are mocked — no real PostgreSQL required.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch


class TestUpsertProfiles:
    async def test_empty_list_returns_zero_without_db_call(self) -> None:
        from src.customers.service import upsert_profiles

        db = AsyncMock()
        result = await upsert_profiles(db, [])

        assert result == 0
        db.execute.assert_not_called()

    async def test_upsert_executes_and_commits(self) -> None:
        from src.customers.service import upsert_profiles

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.rowcount = 2
        db.execute.return_value = mock_result

        records = [
            {
                "customer_id": "A001",
                "stratum": 3,
                "city": "barranquilla",
                "contract_type": "residential",
                "months_as_customer": 24,
                "avg_monthly_consumption_m3": None,
                "last_3_invoices_paid": 2,
                "days_overdue_last_invoice": 0,
                "total_debt_cop": "50000.00",
                "num_payment_agreements": 1,
                "had_service_cut": False,
                "last_contact_channel": "app",
                "pqr_last_6months": 0,
                "consumption_trend": "stable",
                "defaulted_next_month": None,
            },
            {
                "customer_id": "A002",
                "stratum": 2,
                "city": "soledad",
                "contract_type": "residential",
                "months_as_customer": 12,
                "avg_monthly_consumption_m3": None,
                "last_3_invoices_paid": 1,
                "days_overdue_last_invoice": -5,
                "total_debt_cop": "0.00",
                "num_payment_agreements": 0,
                "had_service_cut": False,
                "last_contact_channel": "call_center",
                "pqr_last_6months": 0,
                "consumption_trend": "unknown",
                "defaulted_next_month": None,
            },
        ]

        with patch("src.customers.service.insert") as mock_insert:
            stmt = MagicMock()
            stmt.excluded = []
            stmt.on_conflict_do_update.return_value = stmt
            mock_insert.return_value = stmt

            result = await upsert_profiles(db, records)

        db.execute.assert_called_once()
        db.commit.assert_called_once()
        assert result == 2

    async def test_upsert_same_customer_id_twice_no_error_ca4(self) -> None:
        """CA4: loading the same customer_id twice must not raise (ON CONFLICT DO UPDATE)."""
        from src.customers.service import upsert_profiles

        record = {
            "customer_id": "DUPLICATE",
            "stratum": 3,
            "city": "barranquilla",
            "contract_type": "residential",
            "months_as_customer": 24,
            "avg_monthly_consumption_m3": None,
            "last_3_invoices_paid": 2,
            "days_overdue_last_invoice": 0,
            "total_debt_cop": "0.00",
            "num_payment_agreements": 0,
            "had_service_cut": False,
            "last_contact_channel": "app",
            "pqr_last_6months": 0,
            "consumption_trend": "stable",
            "defaulted_next_month": None,
        }

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        db.execute.return_value = mock_result

        with patch("src.customers.service.insert") as mock_insert:
            # Build the full mock chain: insert().values().excluded / .on_conflict_do_update()
            inner_stmt = MagicMock()
            inner_stmt.excluded = []
            inner_stmt.on_conflict_do_update.return_value = inner_stmt
            mock_insert.return_value.values.return_value = inner_stmt

            # First call — must not raise
            await upsert_profiles(db, [record])
            # Second call with same customer_id — must not raise (upsert handles conflict)
            await upsert_profiles(db, [record])

        # Both calls issued a DB execute+commit
        assert db.execute.call_count == 2
        assert db.commit.call_count == 2
        # on_conflict_do_update was called on each insert (proving ON CONFLICT semantics)
        assert inner_stmt.on_conflict_do_update.call_count == 2


class TestGetProfilesByIds:
    async def test_empty_ids_returns_empty_dict(self) -> None:
        from src.customers.service import get_profiles_by_ids

        db = AsyncMock()
        result = await get_profiles_by_ids(db, [])

        assert result == {}
        db.execute.assert_not_called()

    async def test_returns_dict_keyed_by_customer_id(self) -> None:
        from src.customers.models import CustomerProfile
        from src.customers.service import get_profiles_by_ids

        mock_profile = MagicMock(spec=CustomerProfile)
        mock_profile.customer_id = "A001"

        db = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalars.return_value = [mock_profile]
        db.execute.return_value = mock_result

        result = await get_profiles_by_ids(db, ["A001"])

        assert "A001" in result
        assert result["A001"] is mock_profile
