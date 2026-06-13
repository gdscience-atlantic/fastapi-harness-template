"""
Tests for T004: src/main.py and src/celery_app.py.

Coverage:
  - GET /health        — happy path, no auth required (async via httpx.AsyncClient)
  - AppError handler   — each subclass maps to the correct HTTP status + JSON body
  - Lifespan startup   — MODEL_STORAGE_DIR is created; init_db is called
  - Lifespan shutdown  — close_db is awaited
  - celery_app         — broker_url, result_backend, serializers, time limits

Design notes
------------
* httpx.AsyncClient + ASGITransport does NOT emit lifespan events in httpx 0.28;
  it calls the ASGI app directly at the request layer only.  Therefore:
  - /health and AppError handler tests use AsyncClient (pure route layer, no DB needed).
  - Lifespan tests use starlette.testclient.TestClient, which properly emits
    lifespan.startup / lifespan.shutdown ASGI events.
* Lifespan closures reference names from src.main.__dict__ (globals), so
  patch("src.main.init_db") / patch("src.main.close_db") intercepts them correctly.
* The src.config.get_settings() lru_cache must be cleared whenever MODEL_STORAGE_DIR
  is changed via monkeypatch/setenv so the fresh env-var is picked up.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.testclient import TestClient

# Suppress httpx-vs-starlette TestClient deprecation warning; the issue is
# upstream (starlette 1.x recommends httpx2 that is not yet in this project).
warnings.filterwarnings("ignore", category=DeprecationWarning, module="starlette")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _clear_settings_cache() -> None:
    """Invalidate the lru_cache on get_settings() so a fresh Settings() is built."""
    from src.config import get_settings

    get_settings.cache_clear()


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------


class TestHealth:
    """Route-level tests — no lifespan required, so AsyncClient is sufficient."""

    async def test_health_returns_200(self) -> None:
        """GET /health must respond 200."""
        from src.main import app

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health")

        assert response.status_code == 200

    async def test_health_body_is_status_ok(self) -> None:
        """GET /health body must be exactly {"status": "ok"}."""
        from src.main import app

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/health")

        assert response.json() == {"status": "ok"}

    async def test_health_no_authorization_header_needed(self) -> None:
        """GET /health must return 200 even without an Authorization header."""
        from src.main import app

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Deliberately send no Authorization header.
            response = await client.get("/health", headers={})

        assert response.status_code == 200


# ---------------------------------------------------------------------------
# Global AppError handler
# ---------------------------------------------------------------------------


class TestAppErrorHandler:
    """
    Exercises the global exception handler registered in src/main.py.

    We register ephemeral test-only routes that raise specific AppError
    subclasses and verify the handler converts them to the correct HTTP
    status code + JSON body.  Each ephemeral route is cleaned up after the
    parametrize iteration so routes do not bleed between test invocations.
    """

    @pytest.mark.parametrize(
        "exc_class_name, expected_status, expected_code",
        [
            ("NotFoundError", 404, "NOT_FOUND"),
            ("ConflictError", 409, "CONFLICT"),
            ("UnauthorizedError", 401, "UNAUTHORIZED"),
            ("ForbiddenError", 403, "FORBIDDEN"),
            ("ValidationError", 422, "VALIDATION_ERROR"),
            ("ModelNotAvailableError", 503, "MODEL_NOT_AVAILABLE"),
        ],
    )
    async def test_app_error_handler_status_and_body(
        self,
        exc_class_name: str,
        expected_status: int,
        expected_code: str,
    ) -> None:
        """Each AppError subclass must yield the right status_code and JSON body."""
        import src.exceptions as exc_module
        from fastapi import FastAPI
        from src.main import app

        exc_class = getattr(exc_module, exc_class_name)
        assert isinstance(app, FastAPI)

        test_path = f"/_test_app_error_{exc_class_name.lower()}"

        @app.get(test_path)
        async def _raise_exc() -> None:
            raise exc_class(message="test error message")

        try:
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                response = await client.get(test_path)
        finally:
            # Remove the ephemeral route to avoid cross-test contamination.
            app.routes[:] = [r for r in app.routes if getattr(r, "path", None) != test_path]

        assert response.status_code == expected_status, (
            f"{exc_class_name}: expected HTTP {expected_status}, got {response.status_code}"
        )
        body = response.json()
        assert "code" in body, "Response body must contain 'code'"
        assert "message" in body, "Response body must contain 'message'"
        assert body["code"] == expected_code, (
            f"{exc_class_name}: expected code {expected_code!r}, got {body['code']!r}"
        )
        assert body["message"] == "test error message", (
            f"Expected message 'test error message', got {body['message']!r}"
        )

    async def test_app_error_handler_does_not_intercept_plain_exceptions(self) -> None:
        """
        A plain RuntimeError must NOT be caught by the AppError handler.
        Starlette returns HTTP 500; the AppError handler must remain silent.

        ASGITransport raises the exception by default (raise_app_exceptions=True).
        We use raise_app_exceptions=False to receive the HTTP 500 response instead.
        """
        from fastapi import FastAPI
        from src.main import app

        assert isinstance(app, FastAPI)
        test_path = "/_test_plain_runtime_error"

        @app.get(test_path)
        async def _raise_runtime() -> None:
            raise RuntimeError("unexpected crash")

        try:
            async with AsyncClient(
                transport=ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
            ) as client:
                response = await client.get(test_path)
        finally:
            app.routes[:] = [r for r in app.routes if getattr(r, "path", None) != test_path]

        assert response.status_code == 500, (
            f"Expected HTTP 500 for unhandled RuntimeError, got {response.status_code}"
        )


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------


class TestLifespan:
    """
    Uses starlette.testclient.TestClient because it is the only httpx-based
    client that sends proper ASGI lifespan.startup / lifespan.shutdown events.

    All lifespan tests patch src.main.init_db, src.main.close_db, and
    src.main.create_engine via unittest.mock.patch.  Those names live in
    src.main.__dict__ which is also the __globals__ of the lifespan function,
    so the patches are correctly seen by the lifespan closure at runtime.
    """

    def test_model_storage_dir_is_created_on_startup(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Startup must create MODEL_STORAGE_DIR, including any intermediate parents."""
        storage_dir = tmp_path / "nested" / "models"
        monkeypatch.setenv("MODEL_STORAGE_DIR", str(storage_dir))
        _clear_settings_cache()

        from src.main import app

        assert not storage_dir.exists(), "Pre-condition: directory must not exist yet"

        with (
            patch("src.main.init_db"),
            patch("src.main.close_db", new_callable=AsyncMock),
            patch("src.main.create_engine", return_value=MagicMock()),
            TestClient(app) as client,
        ):
            client.get("/health")

        assert storage_dir.exists(), (
            f"MODEL_STORAGE_DIR '{storage_dir}' was not created during lifespan startup"
        )
        assert storage_dir.is_dir(), f"'{storage_dir}' exists but is not a directory"

    def test_init_db_called_once_on_startup(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """init_db must be called exactly once during lifespan startup."""
        monkeypatch.setenv("MODEL_STORAGE_DIR", str(tmp_path / "models"))
        _clear_settings_cache()

        from src.main import app

        mock_init = MagicMock()
        mock_engine = MagicMock()

        with (
            patch("src.main.init_db", mock_init),
            patch("src.main.close_db", new_callable=AsyncMock),
            patch("src.main.create_engine", return_value=mock_engine),
            TestClient(app) as client,
        ):
            client.get("/health")

        mock_init.assert_called_once_with(mock_engine)

    def test_close_db_called_once_on_shutdown(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """close_db must be awaited exactly once during lifespan shutdown."""
        monkeypatch.setenv("MODEL_STORAGE_DIR", str(tmp_path / "models"))
        _clear_settings_cache()

        from src.main import app

        mock_close = AsyncMock()

        with (
            patch("src.main.init_db"),
            patch("src.main.close_db", mock_close),
            patch("src.main.create_engine", return_value=MagicMock()),
            TestClient(app) as client,
        ):
            client.get("/health")
            # TestClient.__exit__ triggers lifespan.shutdown before returning.

        mock_close.assert_awaited_once()

    def test_health_available_after_lifespan_startup(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """After startup, GET /health must still respond 200 {"status": "ok"}."""
        monkeypatch.setenv("MODEL_STORAGE_DIR", str(tmp_path / "models"))
        _clear_settings_cache()

        from src.main import app

        with (
            patch("src.main.init_db"),
            patch("src.main.close_db", new_callable=AsyncMock),
            patch("src.main.create_engine", return_value=MagicMock()),
            TestClient(app) as client,
        ):
            response = client.get("/health")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Celery app
# ---------------------------------------------------------------------------


class TestCeleryApp:
    """Unit tests for src/celery_app.py — no broker connection required."""

    def test_broker_url_matches_redis_settings(self) -> None:
        """celery_app.conf.broker_url must equal get_settings().REDIS_URL."""
        from src.celery_app import celery_app
        from src.config import get_settings

        assert celery_app.conf.broker_url == get_settings().REDIS_URL

    def test_result_backend_matches_redis_settings(self) -> None:
        """celery_app.conf.result_backend must equal get_settings().REDIS_URL."""
        from src.celery_app import celery_app
        from src.config import get_settings

        assert celery_app.conf.result_backend == get_settings().REDIS_URL

    def test_task_serializer_is_json(self) -> None:
        """task_serializer must be 'json' per plan §11."""
        from src.celery_app import celery_app

        assert celery_app.conf.task_serializer == "json"

    def test_result_serializer_is_json(self) -> None:
        """result_serializer must be 'json' per plan §11."""
        from src.celery_app import celery_app

        assert celery_app.conf.result_serializer == "json"

    def test_accept_content_includes_json(self) -> None:
        """accept_content must include 'json'."""
        from src.celery_app import celery_app

        assert "json" in celery_app.conf.accept_content

    def test_soft_time_limit_is_300(self) -> None:
        """task_soft_time_limit must be 300 seconds per plan §11."""
        from src.celery_app import celery_app

        assert celery_app.conf.task_soft_time_limit == 300

    def test_hard_time_limit_is_360(self) -> None:
        """task_time_limit must be 360 seconds per plan §11."""
        from src.celery_app import celery_app

        assert celery_app.conf.task_time_limit == 360

    def test_app_name_is_worker(self) -> None:
        """The Celery app must be named 'worker'."""
        from src.celery_app import celery_app

        assert celery_app.main == "worker"

    def test_late_ack_enabled(self) -> None:
        """task_acks_late must be True to prevent message loss on worker crash."""
        from src.celery_app import celery_app

        assert celery_app.conf.task_acks_late is True

    def test_prefetch_multiplier_is_one(self) -> None:
        """worker_prefetch_multiplier must be 1 for fair per-worker scheduling."""
        from src.celery_app import celery_app

        assert celery_app.conf.worker_prefetch_multiplier == 1

    def test_broker_url_is_not_none(self) -> None:
        """broker_url must not be None — a missing REDIS_URL would break workers."""
        from src.celery_app import celery_app

        assert celery_app.conf.broker_url is not None

    def test_result_backend_is_not_none(self) -> None:
        """result_backend must not be None — results would be discarded otherwise."""
        from src.celery_app import celery_app

        assert celery_app.conf.result_backend is not None
