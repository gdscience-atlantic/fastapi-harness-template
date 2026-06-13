"""
Shared fixtures for the test suite.

Settings are now resolved lazily via ``get_settings()`` (``@lru_cache``) in
``src/config.py``, and the DB engine/sessionmaker are created in the lifespan
(``init_db()``) rather than at import time.  Importing ``src.config`` or
``src.database`` therefore no longer requires any environment configuration.

We still inject stub env vars here so that any test which actually *calls*
``Settings()`` / ``get_settings()`` (e.g. defaults checks) finds the required
``DATABASE_URL`` and ``JWT_SECRET`` without touching a real database.  The
``pytest_configure`` hook runs before collection so the stubs are in place
for the whole session.
"""

import os

import pytest

# ---------------------------------------------------------------------------
# Minimal environment stubs required by src/config.py Settings()
# (must be set before any src.* import happens in the test session)
# ---------------------------------------------------------------------------
_REQUIRED_ENV: dict[str, str] = {
    "DATABASE_URL": "postgresql+asyncpg://app:test@localhost:5432/testdb",
    "JWT_SECRET": "super-secret-test-key-not-real",
}


def pytest_configure(config: pytest.Config) -> None:
    """Inject env-var stubs as early as possible (before collection)."""
    for key, value in _REQUIRED_ENV.items():
        os.environ.setdefault(key, value)
