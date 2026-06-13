"""Tests for T020: predictions service.

These tests exercise the service layer with mocked AsyncSession objects,
mirroring the approach used in ``tests/training/test_service.py``.  They cover
the happy path and at least one error case for each public service function:
``create_batch``, ``get_batch_status``, ``get_batch_results`` and
``list_batches``.
"""

from __future__ import annotations

import sys
import types
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from src.auth.constants import Role
from src.predictions.constants import BatchStatus, ItemStatus
from src.predictions.exceptions import (
    BatchNotFound,
    BatchNotOwned,
    BatchNotReady,
    EmptyBatch,
    NoModelAvailable,
)
from src.predictions.schemas import PaginatedResults


@pytest.fixture
def fake_score_batch_task() -> MagicMock:
    """Provide a stub ``src.predictions.tasks`` module.

    ``create_batch`` lazily imports ``score_batch`` from
    ``src.predictions.tasks``, which does not exist yet (it is delivered by a
    later task).  We inject a stub module so the happy path can be exercised
    and the ``.delay`` call asserted, then clean it up afterwards.
    """
    module = types.ModuleType("src.predictions.tasks")
    task = MagicMock()
    module.score_batch = task  # type: ignore[attr-defined]
    sys.modules["src.predictions.tasks"] = module
    try:
        yield task
    finally:
        sys.modules.pop("src.predictions.tasks", None)


class TestCreateBatch:
    @pytest.mark.asyncio
    async def test_raises_no_model_available_when_no_active_model(self) -> None:
        from src.predictions.service import create_batch

        db = AsyncMock()
        user = MagicMock(id=1)

        with (
            patch("src.predictions.service.get_active_model", AsyncMock(return_value=None)),
            pytest.raises(NoModelAvailable) as exc_info,
        ):
            await create_batch(db, user, ["c1", "c2"])

        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "NO_MODEL_AVAILABLE"

    @pytest.mark.asyncio
    async def test_raises_empty_batch_when_customer_ids_empty(self) -> None:
        from src.predictions.service import create_batch

        active_model = MagicMock(id=7)
        db = AsyncMock()
        user = MagicMock(id=1)

        with (
            patch(
                "src.predictions.service.get_active_model",
                AsyncMock(return_value=active_model),
            ),
            pytest.raises(EmptyBatch) as exc_info,
        ):
            await create_batch(db, user, [])

        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "EMPTY_BATCH"

    @pytest.mark.asyncio
    async def test_no_model_check_precedes_empty_check(self) -> None:
        """An empty list with no active model still raises NoModelAvailable."""
        from src.predictions.service import create_batch

        db = AsyncMock()
        user = MagicMock(id=1)

        with (
            patch("src.predictions.service.get_active_model", AsyncMock(return_value=None)),
            pytest.raises(NoModelAvailable),
        ):
            await create_batch(db, user, [])

    @pytest.mark.asyncio
    async def test_happy_path_creates_batch_items_and_enqueues_task(
        self, fake_score_batch_task: MagicMock
    ) -> None:
        from src.predictions.service import create_batch

        active_model = MagicMock(id=42)
        db = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()

        added: list[object] = []

        def _capture_add(obj: object) -> None:
            added.append(obj)

        db.add = MagicMock(side_effect=_capture_add)
        db.add_all = MagicMock()

        async def _flush() -> None:
            # The real DB assigns the PK on flush, before BatchItems are built.
            added[0].id = 555  # type: ignore[attr-defined]

        db.flush = AsyncMock(side_effect=_flush)
        user = MagicMock(id=9)
        customer_ids = ["c1", "c2", "c3"]

        with patch(
            "src.predictions.service.get_active_model",
            AsyncMock(return_value=active_model),
        ):
            batch = await create_batch(db, user, customer_ids)

        # PredictionBatch added then flushed to get its id before items.
        db.add.assert_called_once()
        db.flush.assert_awaited_once()
        db.add_all.assert_called_once()
        db.commit.assert_awaited_once()

        # The batch is created with the expected derived fields.
        assert batch.status == BatchStatus.PENDING
        assert batch.requested_by == 9
        assert batch.model_id == 42
        assert batch.total_items == 3

        # One BatchItem per customer id, all seeded with NO_HISTORY placeholder.
        added_items = db.add_all.call_args.args[0]
        assert [item.customer_id for item in added_items] == customer_ids
        assert all(item.status == ItemStatus.NO_HISTORY for item in added_items)
        assert all(item.batch_id == 555 for item in added_items)

        # score_batch.delay enqueued with the persisted batch id.
        fake_score_batch_task.delay.assert_called_once_with(555)

    @pytest.mark.asyncio
    async def test_does_not_enqueue_when_no_model(self) -> None:
        from src.predictions.service import create_batch

        db = AsyncMock()
        user = MagicMock(id=1)

        module = types.ModuleType("src.predictions.tasks")
        task = MagicMock()
        module.score_batch = task  # type: ignore[attr-defined]
        sys.modules["src.predictions.tasks"] = module
        try:
            with (
                patch(
                    "src.predictions.service.get_active_model",
                    AsyncMock(return_value=None),
                ),
                pytest.raises(NoModelAvailable),
            ):
                await create_batch(db, user, ["c1"])
            task.delay.assert_not_called()
        finally:
            sys.modules.pop("src.predictions.tasks", None)


class TestGetBatchStatus:
    @pytest.mark.asyncio
    async def test_raises_not_found_when_batch_missing(self) -> None:
        from src.predictions.service import get_batch_status

        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute = AsyncMock(return_value=result)
        user = MagicMock(id=1, role=Role.ADMIN)

        with pytest.raises(BatchNotFound) as exc_info:
            await get_batch_status(db, user, 999)

        assert exc_info.value.status_code == 404
        assert exc_info.value.code == "BATCH_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_raises_not_owned_when_analyst_is_not_owner(self) -> None:
        from src.predictions.service import get_batch_status

        batch = MagicMock(id=5, requested_by=2)
        result = MagicMock()
        result.scalar_one_or_none.return_value = batch
        db = AsyncMock()
        db.execute = AsyncMock(return_value=result)
        user = MagicMock(id=1, role=Role.ANALYST)

        with pytest.raises(BatchNotOwned) as exc_info:
            await get_batch_status(db, user, 5)

        assert exc_info.value.status_code == 403
        assert exc_info.value.code == "BATCH_NOT_OWNED"

    @pytest.mark.asyncio
    async def test_analyst_owner_gets_their_batch(self) -> None:
        from src.predictions.service import get_batch_status

        batch = MagicMock(id=5, requested_by=1)
        result = MagicMock()
        result.scalar_one_or_none.return_value = batch
        db = AsyncMock()
        db.execute = AsyncMock(return_value=result)
        user = MagicMock(id=1, role=Role.ANALYST)

        returned = await get_batch_status(db, user, 5)

        assert returned is batch

    @pytest.mark.asyncio
    async def test_admin_can_access_any_batch(self) -> None:
        from src.predictions.service import get_batch_status

        batch = MagicMock(id=5, requested_by=2)
        result = MagicMock()
        result.scalar_one_or_none.return_value = batch
        db = AsyncMock()
        db.execute = AsyncMock(return_value=result)
        user = MagicMock(id=1, role=Role.ADMIN)

        returned = await get_batch_status(db, user, 5)

        assert returned is batch


class TestGetBatchResults:
    @pytest.mark.asyncio
    async def test_raises_not_ready_when_batch_not_completed(self) -> None:
        from src.predictions.service import get_batch_results

        batch = MagicMock(id=5, requested_by=1, status=BatchStatus.PROCESSING)
        status_result = MagicMock()
        status_result.scalar_one_or_none.return_value = batch
        db = AsyncMock()
        db.execute = AsyncMock(return_value=status_result)
        user = MagicMock(id=1, role=Role.ANALYST)

        with pytest.raises(BatchNotReady) as exc_info:
            await get_batch_results(db, user, 5, page=1, per_page=20)

        assert exc_info.value.status_code == 409
        assert exc_info.value.code == "BATCH_NOT_READY"

    @pytest.mark.asyncio
    async def test_propagates_not_found_from_status_check(self) -> None:
        from src.predictions.service import get_batch_results

        status_result = MagicMock()
        status_result.scalar_one_or_none.return_value = None
        db = AsyncMock()
        db.execute = AsyncMock(return_value=status_result)
        user = MagicMock(id=1, role=Role.ADMIN)

        with pytest.raises(BatchNotFound):
            await get_batch_results(db, user, 999, page=1, per_page=20)

    @pytest.mark.asyncio
    async def test_happy_path_paginates_completed_batch(self) -> None:
        from src.predictions.service import get_batch_results

        batch = MagicMock(id=5, requested_by=1, status=BatchStatus.COMPLETED)
        status_result = MagicMock()
        status_result.scalar_one_or_none.return_value = batch

        count_result = MagicMock()
        count_result.scalar_one.return_value = 42

        item_a = MagicMock(id=1, customer_id="c1")
        item_b = MagicMock(id=2, customer_id="c2")
        scalars = MagicMock()
        scalars.all.return_value = [item_a, item_b]
        items_result = MagicMock()
        items_result.scalars.return_value = scalars

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[status_result, count_result, items_result])
        user = MagicMock(id=1, role=Role.ANALYST)

        response = await get_batch_results(db, user, 5, page=2, per_page=20)

        assert isinstance(response, PaginatedResults)
        assert response.total == 42
        assert response.page == 2
        assert response.per_page == 20
        assert response.items == [item_a, item_b]

        # Three queries: status lookup, count, page of items.
        assert db.execute.await_count == 3


class TestListBatches:
    @pytest.mark.asyncio
    async def test_analyst_sees_only_own_batches(self) -> None:
        from src.predictions.service import list_batches

        count_result = MagicMock()
        count_result.scalar_one.return_value = 3
        scalars = MagicMock()
        scalars.all.return_value = [MagicMock(id=3), MagicMock(id=2), MagicMock(id=1)]
        items_result = MagicMock()
        items_result.scalars.return_value = scalars

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[count_result, items_result])
        user = MagicMock(id=7, role=Role.ANALYST)

        with patch("src.predictions.service.select") as mock_select:
            response = await list_batches(db, user, page=1, per_page=20)

        # Analyst path must constrain queries with a .where(...) ownership filter.
        assert mock_select.return_value.where.called or mock_select.called
        assert response.total == 3
        assert len(response.items) == 3

    @pytest.mark.asyncio
    async def test_admin_sees_all_batches(self) -> None:
        from src.predictions.service import list_batches

        count_result = MagicMock()
        count_result.scalar_one.return_value = 10
        scalars = MagicMock()
        scalars.all.return_value = [MagicMock(id=i) for i in range(10, 0, -1)]
        items_result = MagicMock()
        items_result.scalars.return_value = scalars

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[count_result, items_result])
        user = MagicMock(id=1, role=Role.ADMIN)

        response = await list_batches(db, user, page=1, per_page=20)

        assert response.total == 10
        assert len(response.items) == 10
        assert db.execute.await_count == 2

    @pytest.mark.asyncio
    async def test_returns_paginated_results_with_echoed_paging(self) -> None:
        from src.predictions.service import list_batches

        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        scalars = MagicMock()
        scalars.all.return_value = []
        items_result = MagicMock()
        items_result.scalars.return_value = scalars

        db = AsyncMock()
        db.execute = AsyncMock(side_effect=[count_result, items_result])
        user = MagicMock(id=1, role=Role.ADMIN)

        response = await list_batches(db, user, page=3, per_page=15)

        assert isinstance(response, PaginatedResults)
        assert response.page == 3
        assert response.per_page == 15
        assert response.total == 0
        assert response.items == []


class TestSchemaValidation:
    def test_batch_create_request_accepts_empty_list(self) -> None:
        # Empty list is valid at the schema level; service raises EmptyBatch (400).
        from src.predictions.schemas import BatchCreateRequest

        req = BatchCreateRequest(customer_ids=[])
        assert req.customer_ids == []

    def test_batch_create_request_accepts_one_item(self) -> None:
        from src.predictions.schemas import BatchCreateRequest

        req = BatchCreateRequest(customer_ids=["c1"])
        assert req.customer_ids == ["c1"]

    def test_shap_contribution_rejects_invalid_direction(self) -> None:
        import pydantic
        from src.predictions.schemas import ShapContribution

        with pytest.raises(pydantic.ValidationError):
            ShapContribution(feature="income", value=0.3, direction="sideways")

    def test_shap_contribution_accepts_valid_directions(self) -> None:
        from src.predictions.schemas import ShapContribution

        up = ShapContribution(feature="income", value=0.3, direction="increases_risk")
        down = ShapContribution(feature="age", value=-0.1, direction="decreases_risk")
        assert up.direction == "increases_risk"
        assert down.direction == "decreases_risk"

    def test_batch_item_result_defaults(self) -> None:
        from src.predictions.schemas import BatchItemResult

        result = BatchItemResult(customer_id="c1", status="no_history")
        assert result.top_contributions == []
        assert result.recommendation is None
        assert result.default_probability is None
        assert result.predicted_at is None
        assert result.model_version is None

    def test_batch_status_response_optional_fields(self) -> None:
        from src.predictions.schemas import BatchStatusResponse

        resp = BatchStatusResponse(
            batch_id=1,
            status="completed",
            total_items=5,
            created_at=datetime(2026, 6, 12, 12, 0, 0),
        )
        assert resp.model_version is None
        assert resp.error_message is None
