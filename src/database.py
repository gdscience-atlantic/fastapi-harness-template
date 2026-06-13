from collections.abc import AsyncGenerator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from src.config import get_settings

# Nombres deterministas de constraints -> migraciones Alembic reproducibles y reversibles.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# ---------------------------------------------------------------------------
# Recursos con ciclo de vida (CLAUDE.md §4.1): el engine y la sessionmaker NO se
# crean a nivel de módulo. Importar este módulo (p.ej. para `Base`) no debe
# requerir configuración ni abrir conexiones. El lifespan de `src/main.py`
# llama a `init_db(create_engine())` al arrancar y a `close_db()` al apagar.
# ---------------------------------------------------------------------------

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def create_engine() -> AsyncEngine:
    """Construye un engine async a partir de la configuración actual."""
    return create_async_engine(
        get_settings().DATABASE_URL,
        echo=False,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Construye una sessionmaker async ligada a un engine."""
    return async_sessionmaker(engine, expire_on_commit=False)


def init_db(engine: AsyncEngine) -> None:
    """Registra el engine y su sessionmaker en el estado global (lifespan startup)."""
    global _engine, _session_factory
    _engine = engine
    _session_factory = create_session_factory(engine)


async def close_db() -> None:
    """Libera el engine y limpia el estado global (lifespan shutdown)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession]:
    """Dependency de FastAPI: una sesión por request, cerrada al terminar."""
    if _session_factory is None:
        raise RuntimeError("DB not initialized — call init_db() in the lifespan")
    async with _session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
