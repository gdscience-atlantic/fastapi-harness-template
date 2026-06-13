"""
Tests for T002 (infrastructure files) and T003 (base Python modules).

Coverage:
  - T002: .env.example contains all 9 required variables (shell-level check)
  - T003: src/config.py   — Settings fields, required fields, defaults
  - T003: src/exceptions.py — AppError + 6 subclasses (codes, status codes)
  - T003: src/models.py    — TimestampMixin column descriptors
  - T003: src/database.py  — NAMING_CONVENTION keys, get_db is async generator
"""

import inspect
from pathlib import Path

import pytest
from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_EXAMPLE = PROJECT_ROOT / ".env.example"


# ===========================================================================
# T002 — .env.example contains the 9 required variables
# ===========================================================================


@pytest.mark.parametrize(
    "var_name",
    [
        "DATABASE_URL",
        "REDIS_URL",
        "JWT_SECRET",
        "JWT_ALG",
        "JWT_EXP_MINUTES",
        "MODEL_STORAGE_DIR",
        "MODEL_RETENTION_COUNT",
        "BOOTSTRAP_ADMIN_EMAIL",
        "BOOTSTRAP_ADMIN_PASSWORD",
    ],
)
def test_env_example_contains_required_variable(var_name: str) -> None:
    """Each of the 9 plan §11.1 variables must appear in .env.example."""
    content = ENV_EXAMPLE.read_text()
    assert var_name in content, f"{var_name} is missing from .env.example"


def test_env_example_no_real_secrets() -> None:
    """JWT_SECRET line in .env.example must not carry a real value."""
    content = ENV_EXAMPLE.read_text()
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("JWT_SECRET"):
            # Acceptable forms: 'JWT_SECRET=' or 'JWT_SECRET=  ' (blank value)
            assert stripped in ("JWT_SECRET=", "JWT_SECRET= ") or stripped.endswith("="), (
                f"JWT_SECRET appears to have a real value: {stripped!r}"
            )


# ===========================================================================
# T003 — src/config.py
# ===========================================================================


_TEST_DB_URL = "postgresql+asyncpg://user:pass@host:5432/db"
_TEST_JWT_SECRET = "my-very-secret-key"  # noqa: S105


class TestSettingsInstantiation:
    def test_settings_instantiates_with_required_vars(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Settings must build successfully when DATABASE_URL and JWT_SECRET are present."""
        monkeypatch.setenv("DATABASE_URL", _TEST_DB_URL)
        monkeypatch.setenv("JWT_SECRET", _TEST_JWT_SECRET)

        from src.config import Settings

        s = Settings()
        assert s.DATABASE_URL == _TEST_DB_URL
        assert s.JWT_SECRET == _TEST_JWT_SECRET

    def test_settings_raises_without_database_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Settings must raise a validation error when DATABASE_URL is missing."""
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.setenv("JWT_SECRET", "some-secret")
        # Prevent pydantic-settings from reading .env (which may not have the var)
        monkeypatch.setattr(
            "src.config.Settings.model_config",
            {"env_file": None, "extra": "ignore"},
            raising=False,
        )
        # Override model_config by subclassing to avoid .env file fallback
        from pydantic_settings import SettingsConfigDict
        from src.config import Settings

        class SettingsNoEnvFile(Settings):
            model_config = SettingsConfigDict(env_file=None, extra="ignore")

        with pytest.raises(PydanticValidationError) as exc_info:
            SettingsNoEnvFile()

        error_fields = {e["loc"][0] for e in exc_info.value.errors()}
        assert "DATABASE_URL" in error_fields

    def test_settings_raises_without_jwt_secret(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Settings must raise a validation error when JWT_SECRET is missing."""
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@host:5432/db")
        monkeypatch.delenv("JWT_SECRET", raising=False)

        from pydantic_settings import SettingsConfigDict
        from src.config import Settings

        class SettingsNoEnvFile(Settings):
            model_config = SettingsConfigDict(env_file=None, extra="ignore")

        with pytest.raises(PydanticValidationError) as exc_info:
            SettingsNoEnvFile()

        error_fields = {e["loc"][0] for e in exc_info.value.errors()}
        assert "JWT_SECRET" in error_fields


class TestSettingsDefaults:
    """Verify that optional fields have the defaults specified in plan §11.1."""

    @pytest.fixture(autouse=True)
    def _inject_required(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@host:5432/db")
        monkeypatch.setenv("JWT_SECRET", "my-very-secret-key")

    def _make_settings(self) -> BaseSettings:
        from src.config import Settings

        return Settings()

    def test_jwt_alg_default(self) -> None:
        assert self._make_settings().JWT_ALG == "HS256"

    def test_jwt_exp_minutes_default(self) -> None:
        assert self._make_settings().JWT_EXP_MINUTES == 60

    def test_model_storage_dir_default(self) -> None:
        assert self._make_settings().MODEL_STORAGE_DIR == "/data/models"

    def test_model_retention_count_default(self) -> None:
        assert self._make_settings().MODEL_RETENTION_COUNT == 5


# ===========================================================================
# T003 — src/exceptions.py
# ===========================================================================


class TestAppError:
    def test_app_error_stores_attributes(self) -> None:
        from src.exceptions import AppError

        err = AppError(message="something went wrong", code="SOME_CODE", status_code=400)
        assert err.message == "something went wrong"
        assert err.code == "SOME_CODE"
        assert err.status_code == 400

    def test_app_error_is_exception(self) -> None:
        from src.exceptions import AppError

        err = AppError(message="oops", code="ERR", status_code=400)
        assert isinstance(err, Exception)

    def test_app_error_str_is_message(self) -> None:
        from src.exceptions import AppError

        err = AppError(message="the message", code="CODE", status_code=400)
        assert str(err) == "the message"


@pytest.mark.parametrize(
    "exc_class_name, expected_status, expected_code",
    [
        ("NotFoundError", 404, "NOT_FOUND"),
        ("ConflictError", 409, "CONFLICT"),
        ("ForbiddenError", 403, "FORBIDDEN"),
        ("UnauthorizedError", 401, "UNAUTHORIZED"),
        ("ValidationError", 422, "VALIDATION_ERROR"),
        ("ModelNotAvailableError", 503, "MODEL_NOT_AVAILABLE"),
    ],
)
def test_subclass_defaults(exc_class_name: str, expected_status: int, expected_code: str) -> None:
    """Each subclass must have the correct default status_code and code."""
    import src.exceptions as exc_module

    exc_class = getattr(exc_module, exc_class_name)
    instance = exc_class(message="test error")

    assert instance.status_code == expected_status, (
        f"{exc_class_name}.status_code expected {expected_status}, got {instance.status_code}"
    )
    assert instance.code == expected_code, (
        f"{exc_class_name}.code expected {expected_code!r}, got {instance.code!r}"
    )


@pytest.mark.parametrize(
    "exc_class_name",
    [
        "NotFoundError",
        "ConflictError",
        "ForbiddenError",
        "UnauthorizedError",
        "ValidationError",
        "ModelNotAvailableError",
    ],
)
def test_all_subclasses_inherit_app_error(exc_class_name: str) -> None:
    """Every exception subclass must be an instance of AppError."""
    import src.exceptions as exc_module
    from src.exceptions import AppError

    exc_class = getattr(exc_module, exc_class_name)
    instance = exc_class(message="check inheritance")
    assert isinstance(instance, AppError), f"{exc_class_name} does not inherit from AppError"


def test_subclass_code_can_be_overridden() -> None:
    """AppError subclass code defaults can be replaced when explicitly passed."""
    from src.exceptions import NotFoundError

    err = NotFoundError(message="custom code", code="CUSTOM_CODE")
    assert err.code == "CUSTOM_CODE"
    assert err.status_code == 404  # status_code is fixed by subclass constructor


# ===========================================================================
# T003 — src/models.py
# ===========================================================================


class TestTimestampMixin:
    def test_mixin_has_created_at_attribute(self) -> None:
        from src.models import TimestampMixin

        assert hasattr(TimestampMixin, "created_at"), "TimestampMixin must define created_at"

    def test_mixin_has_updated_at_attribute(self) -> None:
        from src.models import TimestampMixin

        assert hasattr(TimestampMixin, "updated_at"), "TimestampMixin must define updated_at"

    def test_created_at_has_server_default(self) -> None:
        from sqlalchemy.orm import MappedColumn
        from src.models import TimestampMixin

        col_descriptor = TimestampMixin.__dict__["created_at"]
        assert isinstance(col_descriptor, MappedColumn)
        col = col_descriptor.column
        assert col.server_default is not None, "created_at must have a server_default"

    def test_updated_at_has_server_default(self) -> None:
        from sqlalchemy.orm import MappedColumn
        from src.models import TimestampMixin

        col_descriptor = TimestampMixin.__dict__["updated_at"]
        assert isinstance(col_descriptor, MappedColumn)
        col = col_descriptor.column
        assert col.server_default is not None, "updated_at must have a server_default"

    def test_updated_at_has_onupdate(self) -> None:
        """updated_at must also carry an onupdate expression for automatic refresh."""
        from sqlalchemy.orm import MappedColumn
        from src.models import TimestampMixin

        col_descriptor = TimestampMixin.__dict__["updated_at"]
        assert isinstance(col_descriptor, MappedColumn)
        col = col_descriptor.column
        assert col.onupdate is not None, "updated_at must have an onupdate expression"


# ===========================================================================
# T003 — src/database.py
# ===========================================================================


class TestDatabaseModule:
    def test_naming_convention_has_required_keys(self) -> None:
        """Base.metadata.naming_convention must contain the 5 standard constraint keys."""
        from src.database import Base

        convention = Base.metadata.naming_convention
        required_keys = {"ix", "uq", "ck", "fk", "pk"}
        missing = required_keys - set(convention.keys())
        assert not missing, f"naming_convention is missing keys: {missing}"

    def test_get_db_is_async_generator_function(self) -> None:
        """get_db must be declared as an async generator (uses 'yield' inside 'async def')."""
        from src.database import get_db

        assert inspect.isasyncgenfunction(get_db), (
            "get_db must be an async generator function (async def ... yield ...)"
        )

    def test_base_is_declarative_base(self) -> None:
        from sqlalchemy.orm import DeclarativeBase
        from src.database import Base

        assert issubclass(Base, DeclarativeBase)

    def test_create_engine_returns_async_engine(self) -> None:
        from sqlalchemy.ext.asyncio import AsyncEngine
        from src.database import create_engine

        engine = create_engine()
        assert isinstance(engine, AsyncEngine)

    def test_create_session_factory_returns_async_sessionmaker(self) -> None:
        from sqlalchemy.ext.asyncio import async_sessionmaker
        from src.database import create_engine, create_session_factory

        factory = create_session_factory(create_engine())
        assert isinstance(factory, async_sessionmaker)

    def test_naming_convention_ix_pattern(self) -> None:
        from src.database import Base

        assert "%(table_name)s" in Base.metadata.naming_convention["ix"]

    def test_naming_convention_fk_pattern(self) -> None:
        from src.database import Base

        assert "%(referred_table_name)s" in Base.metadata.naming_convention["fk"]


# ===========================================================================
# T002 — compose.yaml structural checks (via subprocess / no Docker daemon)
# ===========================================================================


def test_compose_yaml_exists() -> None:
    compose_file = PROJECT_ROOT / "compose.yaml"
    assert compose_file.exists(), "compose.yaml must exist"


def test_dockerfile_exists() -> None:
    dockerfile = PROJECT_ROOT / "Dockerfile"
    assert dockerfile.exists(), "Dockerfile must exist"


def test_dockerfile_contains_libgomp1() -> None:
    """Dockerfile must install libgomp1 (required by LightGBM) in the runtime stage."""
    dockerfile_content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert "libgomp1" in dockerfile_content, (
        "Dockerfile runtime stage must install libgomp1 for LightGBM"
    )


def test_dockerfile_has_nonroot_user() -> None:
    """Dockerfile must switch to a non-root user before CMD."""
    content = (PROJECT_ROOT / "Dockerfile").read_text()
    assert "USER app" in content, "Dockerfile must set USER to a non-root user"


def test_compose_defines_required_services() -> None:
    """compose.yaml must declare all 4 required services."""
    content = (PROJECT_ROOT / "compose.yaml").read_text()
    for service in ("db:", "redis:", "api:", "worker:"):
        assert service in content, f"compose.yaml must define service {service!r}"


def test_compose_db_healthcheck() -> None:
    """compose.yaml db service must include pg_isready healthcheck."""
    content = (PROJECT_ROOT / "compose.yaml").read_text()
    assert "pg_isready" in content, "compose.yaml must use pg_isready for db healthcheck"


def test_compose_redis_healthcheck() -> None:
    """compose.yaml redis service must include redis-cli ping healthcheck."""
    content = (PROJECT_ROOT / "compose.yaml").read_text()
    assert "redis-cli" in content, "compose.yaml must use redis-cli for redis healthcheck"


def test_compose_model_storage_volume() -> None:
    """compose.yaml must define a named volume for model storage shared by api and worker."""
    content = (PROJECT_ROOT / "compose.yaml").read_text()
    assert "model_storage" in content, (
        "compose.yaml must define a model_storage volume for MODEL_STORAGE_DIR"
    )


def test_compose_yaml_is_valid_yaml() -> None:
    """compose.yaml must be parseable as valid YAML (no syntax errors)."""
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        pytest.skip("PyYAML not available; skipping YAML syntax check")

    with open(PROJECT_ROOT / "compose.yaml") as f:
        parsed = yaml.safe_load(f)

    assert parsed is not None
    assert "services" in parsed
