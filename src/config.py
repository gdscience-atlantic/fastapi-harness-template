from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = Field(...)
    REDIS_URL: str = Field(default="redis://redis:6379/0")
    JWT_SECRET: str = Field(...)
    JWT_ALG: str = Field(default="HS256")
    JWT_EXP_MINUTES: int = Field(default=60)
    MODEL_STORAGE_DIR: str = Field(default="/data/models")
    MODEL_RETENTION_COUNT: int = Field(default=5)
    BOOTSTRAP_ADMIN_EMAIL: str = Field(default="")
    BOOTSTRAP_ADMIN_PASSWORD: str = Field(default="")


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings.

    Settings are instantiated lazily (not at import time) so that modules can be
    imported in environments without the required env vars (tests, Alembic).
    The first call validates the environment; subsequent calls return the cache.
    """
    return Settings()
