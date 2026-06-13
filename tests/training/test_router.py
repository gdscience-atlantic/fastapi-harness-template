"""HTTP endpoint tests for training router (T018/T019)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

from httpx import ASGITransport, AsyncClient

_JOBS_URL = "/api/v1/training/jobs"


def _mock_admin() -> MagicMock:
    u = MagicMock()
    u.id = 1
    u.role = "admin"
    u.is_active = True
    return u


async def _mock_db_gen() -> AsyncGenerator[AsyncMock]:
    yield AsyncMock()


def _make_mock_job(job_id: int = 7, status: str = "pending") -> MagicMock:
    job = MagicMock()
    job.id = job_id
    job.status = status
    job.celery_task_id = "abc-uuid"
    return job


# ---------------------------------------------------------------------------
# POST /api/v1/training/jobs
# ---------------------------------------------------------------------------


class TestCreateTrainingJobEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(_JOBS_URL)
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 401

    async def test_analyst_returns_403(self) -> None:
        from src.auth.dependencies import require_admin
        from src.auth.exceptions import InsufficientRole
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = lambda: (_ for _ in ()).throw(InsufficientRole())
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.post(_JOBS_URL, headers={"Authorization": "Bearer fake-analyst"})
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 403

    async def test_no_data_returns_409(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app
        from src.training.exceptions import NoDataToTrain

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = _mock_admin

        try:
            with patch(
                "src.training.router.training_service.create_training_job",
                new_callable=AsyncMock,
                side_effect=NoDataToTrain(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.post(_JOBS_URL)
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 409
        assert response.json()["code"] == "NO_DATA_TO_TRAIN"

    async def test_with_data_returns_202(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = _mock_admin

        try:
            with patch(
                "src.training.router.training_service.create_training_job",
                new_callable=AsyncMock,
                return_value=_make_mock_job(job_id=7, status="pending"),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.post(_JOBS_URL)
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 202
        body = response.json()
        assert body["job_id"] == 7
        assert body["status"] == "pending"


# ---------------------------------------------------------------------------
# GET /api/v1/training/jobs/{job_id}
# ---------------------------------------------------------------------------


class TestGetTrainingJobEndpoint:
    async def test_no_token_returns_401(self) -> None:
        from src.database import get_db
        from src.main import app

        app.dependency_overrides[get_db] = _mock_db_gen
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
                response = await c.get(f"{_JOBS_URL}/1")
        finally:
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 401

    async def test_existing_job_returns_200(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app
        from src.training.schemas import TrainingJobStatusResponse

        status_response = TrainingJobStatusResponse(
            job_id=5,
            status="processing",
        )

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = _mock_admin

        try:
            with patch(
                "src.training.router.training_service.get_job_status",
                new_callable=AsyncMock,
                return_value=status_response,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.get(f"{_JOBS_URL}/5")
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 200
        body = response.json()
        assert body["job_id"] == 5
        assert body["status"] == "processing"

    async def test_missing_job_returns_404(self) -> None:
        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app
        from src.training.exceptions import TrainingJobNotFound

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = _mock_admin

        try:
            with patch(
                "src.training.router.training_service.get_job_status",
                new_callable=AsyncMock,
                side_effect=TrainingJobNotFound(),
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.get(f"{_JOBS_URL}/999")
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 404
        assert response.json()["code"] == "TRAINING_JOB_NOT_FOUND"

    async def test_completed_job_includes_model_version(self) -> None:
        from datetime import datetime

        from src.auth.dependencies import require_admin
        from src.database import get_db
        from src.main import app
        from src.training.schemas import TrainingJobStatusResponse

        status_response = TrainingJobStatusResponse(
            job_id=3,
            status="completed",
            trained_model_version="20260612_120000",
            trained_at=datetime(2026, 6, 12, 12, 0, 0),
        )

        app.dependency_overrides[get_db] = _mock_db_gen
        app.dependency_overrides[require_admin] = _mock_admin

        try:
            with patch(
                "src.training.router.training_service.get_job_status",
                new_callable=AsyncMock,
                return_value=status_response,
            ):
                async with AsyncClient(
                    transport=ASGITransport(app=app), base_url="http://test"
                ) as c:
                    response = await c.get(f"{_JOBS_URL}/3")
        finally:
            app.dependency_overrides.pop(require_admin, None)
            app.dependency_overrides.pop(get_db, None)

        assert response.status_code == 200
        body = response.json()
        assert body["trained_model_version"] == "20260612_120000"
        assert body["trained_at"] is not None
