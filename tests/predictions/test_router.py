"""HTTP endpoint tests for predictions router (T022/T023)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient

_BASE_URL = "/api/v1/predictions"
_BATCHES_URL = f"{_BASE_URL}/batches"


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _mock_user(role: str = "admin", user_id: int = 1) -> MagicMock:
    u = MagicMock()
    u.id = user_id
    u.role = role
    u.is_active = True
    return u


async def _mock_db_gen() -> AsyncGenerator[AsyncMock]:
    yield AsyncMock()


def _make_batch(
    batch_id: int = 10,
    status: str = "pending",
    model_id: int | None = 1,
    total_items: int = 3,
    requested_by: int = 1,
) -> MagicMock:
    b = MagicMock()
    b.id = batch_id
    b.status = status
    b.model_id = model_id
    b.total_items = total_items
    b.requested_by = requested_by
    b.created_at = "2026-06-12T12:00:00"
    b.error_message = None
    return b


def _make_batch_item(
    customer_id: str = "C001",
    status: str = "scored",
    recommendation: str | None = "approve",
    probability: Decimal | None = Decimal("0.30000"),
) -> MagicMock:
    item = MagicMock()
    item.customer_id = customer_id
    item.status = status
    item.recommendation = recommendation
    item.default_probability = probability
    item.shap_contributions = [
        {"feature": "total_debt_cop", "value": 0.2, "direction": "increases_risk"},
        {"feature": "days_overdue_last_invoice", "value": 0.15, "direction": "increases_risk"},
        {"feature": "had_service_cut", "value": 0.1, "direction": "increases_risk"},
    ]
    item.predicted_at = "2026-06-12T12:05:00"
    return item


# ---------------------------------------------------------------------------
# POST /api/v1/predictions/batches
# ---------------------------------------------------------------------------


class TestCreateBatchEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                resp = await c.post(_BATCHES_URL, json={"customer_ids": ["C1"]})
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 401

    async def test_no_model_returns_409(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.exceptions import NoModelAvailable

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.router.predictions_service.create_batch",
                new_callable=AsyncMock,
                side_effect=NoModelAvailable(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.post(
                        _BATCHES_URL,
                        json={"customer_ids": ["C1"]},
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 409
        assert resp.json()["code"] == "NO_MODEL_AVAILABLE"

    async def test_empty_customer_ids_returns_400(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.exceptions import EmptyBatch

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.router.predictions_service.create_batch",
                new_callable=AsyncMock,
                side_effect=EmptyBatch(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.post(
                        _BATCHES_URL,
                        json={"customer_ids": []},
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 400
        assert resp.json()["code"] == "EMPTY_BATCH"

    async def test_valid_request_returns_202(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app

        batch = _make_batch(batch_id=5, status="pending", total_items=2)
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.router.predictions_service.create_batch",
                new_callable=AsyncMock,
                return_value=batch,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.post(
                        _BATCHES_URL,
                        json={"customer_ids": ["C1", "C2"]},
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 202
        body = resp.json()
        assert body["batch_id"] == 5
        assert body["status"] == "pending"
        assert body["total_items"] == 2


# ---------------------------------------------------------------------------
# GET /api/v1/predictions/batches/{batch_id}
# ---------------------------------------------------------------------------


class TestGetBatchStatusEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                resp = await c.get(f"{_BATCHES_URL}/1")
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 401

    async def test_nonexistent_batch_returns_404(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.exceptions import BatchNotFound

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.dependencies.predictions_service.get_batch_status",
                new_callable=AsyncMock,
                side_effect=BatchNotFound(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        f"{_BATCHES_URL}/999",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 404
        assert resp.json()["code"] == "BATCH_NOT_FOUND"

    async def test_analyst_foreign_batch_returns_403(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.exceptions import BatchNotOwned

        analyst = _mock_user(role="analyst", user_id=99)
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = lambda: analyst

        try:
            with patch(
                "src.predictions.dependencies.predictions_service.get_batch_status",
                new_callable=AsyncMock,
                side_effect=BatchNotOwned(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        f"{_BATCHES_URL}/10",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 403
        assert resp.json()["code"] == "BATCH_NOT_OWNED"

    async def test_existing_batch_returns_200(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app

        batch = _make_batch(batch_id=10, status="processing")
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with (
                patch(
                    "src.predictions.dependencies.predictions_service.get_batch_status",
                    new_callable=AsyncMock,
                    return_value=batch,
                ),
                patch(
                    "src.predictions.router._get_model_version",
                    new_callable=AsyncMock,
                    return_value=None,
                ),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        f"{_BATCHES_URL}/10",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 200
        body = resp.json()
        assert body["batch_id"] == 10
        assert body["status"] == "processing"
        assert body["total_items"] == 3


# ---------------------------------------------------------------------------
# GET /api/v1/predictions/batches/{batch_id}/results
# ---------------------------------------------------------------------------


class TestGetBatchResultsEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                resp = await c.get(f"{_BATCHES_URL}/1/results")
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 401

    async def test_pending_batch_returns_409(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.exceptions import BatchNotReady

        batch = _make_batch(batch_id=7, status="pending")
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with (
                patch(
                    "src.predictions.dependencies.predictions_service.get_batch_status",
                    new_callable=AsyncMock,
                    return_value=batch,
                ),
                patch(
                    "src.predictions.router.predictions_service.paginate_batch_items",
                    new_callable=AsyncMock,
                    side_effect=BatchNotReady(),
                ),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        f"{_BATCHES_URL}/7/results",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 409
        assert resp.json()["code"] == "BATCH_NOT_READY"

    async def test_completed_batch_returns_paginated_results(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.schemas import PaginatedResults

        batch = _make_batch(batch_id=8, status="completed", total_items=1)
        item_a = _make_batch_item(customer_id="C001", status="scored", recommendation="approve")
        item_b = _make_batch_item(
            customer_id="C002", status="no_history", recommendation=None, probability=None
        )
        item_b.shap_contributions = None

        paginated = PaginatedResults(items=[item_a, item_b], page=1, per_page=50, total=2)
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with (
                patch(
                    "src.predictions.dependencies.predictions_service.get_batch_status",
                    new_callable=AsyncMock,
                    return_value=batch,
                ),
                patch(
                    "src.predictions.router.predictions_service.paginate_batch_items",
                    new_callable=AsyncMock,
                    return_value=paginated,
                ),
                patch(
                    "src.predictions.router._get_model_version",
                    new_callable=AsyncMock,
                    return_value="20260612_120000",
                ),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        f"{_BATCHES_URL}/8/results",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert body["page"] == 1
        items = body["items"]
        scored = next(i for i in items if i["customer_id"] == "C001")
        assert scored["status"] == "scored"
        assert scored["recommendation"] == "approve"
        assert scored["model_version"] == "20260612_120000"
        assert len(scored["top_contributions"]) == 3
        no_hist = next(i for i in items if i["customer_id"] == "C002")
        assert no_hist["status"] == "no_history"
        assert no_hist["recommendation"] is None
        assert no_hist["model_version"] is None

    async def test_per_page_max_200_enforced(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.schemas import PaginatedResults

        batch = _make_batch(batch_id=9, status="completed")
        paginated = PaginatedResults(items=[], page=1, per_page=200, total=0)
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with (
                patch(
                    "src.predictions.dependencies.predictions_service.get_batch_status",
                    new_callable=AsyncMock,
                    return_value=batch,
                ),
                patch(
                    "src.predictions.router.predictions_service.paginate_batch_items",
                    new_callable=AsyncMock,
                    return_value=paginated,
                ),
                patch(
                    "src.predictions.router._get_model_version",
                    new_callable=AsyncMock,
                    return_value=None,
                ),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    # per_page=300 should be rejected (422) since le=200
                    resp = await c.get(
                        f"{_BATCHES_URL}/9/results?per_page=300",
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /api/v1/predictions/batches
# ---------------------------------------------------------------------------


class TestListBatchesEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                resp = await c.get(_BATCHES_URL)
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 401

    async def test_admin_gets_paginated_list(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.schemas import PaginatedResults

        # model_id=None skips the bulk model-version lookup (sync .all() vs AsyncMock friction)
        batch_a = _make_batch(batch_id=1, status="completed", requested_by=1, model_id=None)
        batch_b = _make_batch(batch_id=2, status="pending", requested_by=2, model_id=None)
        paginated = PaginatedResults(items=[batch_a, batch_b], page=1, per_page=50, total=2)

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.router.predictions_service.list_batches",
                new_callable=AsyncMock,
                return_value=paginated,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        _BATCHES_URL,
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 2
        assert len(body["items"]) == 2

    async def test_empty_list_returns_200(self) -> None:
        from src.auth.dependencies import require_analyst_or_admin
        from src.database import get_db
        from src.main import app
        from src.predictions.schemas import PaginatedResults

        paginated = PaginatedResults(items=[], page=1, per_page=50, total=0)
        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_analyst_or_admin] = _mock_user

        try:
            with patch(
                "src.predictions.router.predictions_service.list_batches",
                new_callable=AsyncMock,
                return_value=paginated,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    resp = await c.get(
                        _BATCHES_URL,
                        headers={"Authorization": "Bearer fake"},
                    )
        finally:
            app.dependency_overrides.pop(require_analyst_or_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 0
        assert body["items"] == []
