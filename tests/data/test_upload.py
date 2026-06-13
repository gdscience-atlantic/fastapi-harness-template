"""HTTP endpoint tests for POST /data/uploads and GET /data/status (T014).

Auth-level tests (401, 403) use dependency overrides — no real DB required.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient
from src.data.schemas import DataStatusResponse, UploadSummaryResponse

_VALID_CSV_HEADER = (
    "customer_id,stratum,city,contract_type,months_as_customer,"
    "avg_monthly_consumption_m3,last_3_invoices_paid,days_overdue_last_invoice,"
    "total_debt_cop,num_payment_agreements,had_service_cut,last_contact_channel,"
    "pqr_last_6months,consumption_trend,defaulted_next_month"
)
_VALID_CSV_ROW = "12345,3,barranquilla,residential,24,15.5,2,0,50000.0,1,False,app,0,stable,0"
_VALID_CSV = f"{_VALID_CSV_HEADER}\n{_VALID_CSV_ROW}".encode()

_UPLOAD_URL = "/api/v1/data/uploads"
_STATUS_URL = "/api/v1/data/status"


def _mock_admin() -> MagicMock:
    u = MagicMock()
    u.id = 1
    u.email = "admin@test.com"
    u.role = "admin"
    u.is_active = True
    return u


def _mock_analyst() -> MagicMock:
    u = MagicMock()
    u.id = 2
    u.email = "analyst@test.com"
    u.role = "analyst"
    u.is_active = True
    return u


async def _mock_db_gen() -> AsyncGenerator[AsyncMock]:
    yield AsyncMock()


# ---------------------------------------------------------------------------
# POST /data/uploads
# ---------------------------------------------------------------------------


class TestUploadEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(
                    _UPLOAD_URL, files={"file": ("f.csv", _VALID_CSV, "text/csv")}
                )
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 401

    async def test_analyst_token_returns_403(self) -> None:
        from src.auth.dependencies import require_admin
        from src.auth.exceptions import InsufficientRole
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: (_ for _ in ()).throw(InsufficientRole())
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(
                    _UPLOAD_URL,
                    files={"file": ("f.csv", _VALID_CSV, "text/csv")},
                    headers={"Authorization": "Bearer fake-analyst-token"},
                )
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 403

    async def test_valid_admin_csv_returns_200(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app

        admin = _mock_admin()
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: admin

        mock_result = UploadSummaryResponse(accepted=1, rejected=0, row_errors=[])
        with patch(
            "src.data.router.data_service.process_upload", new_callable=AsyncMock
        ) as mock_proc:
            mock_proc.return_value = mock_result
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(
                    _UPLOAD_URL,
                    files={"file": ("f.csv", _VALID_CSV, "text/csv")},
                )

        app.dependency_overrides.pop(require_admin, None)
        app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 200
        body = response.json()
        assert body["accepted"] == 1
        assert body["rejected"] == 0

    async def test_invalid_file_returns_400(self) -> None:
        import pandas as pd
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: _mock_admin()
        try:
            with patch("src.data.service.pd.read_csv", side_effect=pd.errors.ParserError("boom")):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.post(
                        _UPLOAD_URL,
                        files={"file": ("bad.csv", b"some bytes", "text/csv")},
                    )
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_FILE"

    async def test_missing_columns_returns_400(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: _mock_admin()
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(
                    _UPLOAD_URL,
                    files={"file": ("missing.csv", b"only_col\nvalue\n", "text/csv")},
                )
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 400
        assert response.json()["code"] == "MISSING_COLUMNS"


# ---------------------------------------------------------------------------
# GET /data/status
# ---------------------------------------------------------------------------


class TestStatusEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.get(_STATUS_URL)
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 401

    async def test_valid_admin_returns_200(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: _mock_admin()

        mock_status = DataStatusResponse(total_profiles=42, last_upload_at=None)
        with patch(
            "src.data.router.data_service.get_data_status", new_callable=AsyncMock
        ) as mock_s:
            mock_s.return_value = mock_status
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.get(_STATUS_URL)

        app.dependency_overrides.pop(require_admin, None)
        app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 200
        body = response.json()
        assert body["total_profiles"] == 42
        assert body["last_upload_at"] is None
