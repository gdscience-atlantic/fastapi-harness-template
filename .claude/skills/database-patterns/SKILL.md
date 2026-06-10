---
name: database-patterns
description: "Convenciones de base de datos para este template: SQLAlchemy 2.0 async, modelado de relaciones (1-N, N-N), constraints e índices, sesiones y transacciones, migraciones con Alembic y testing de la capa de datos. Usar SIEMPRE que un plan o tarea toque modelos de DB, relaciones, queries o migraciones."
---

# Database Patterns (SQLAlchemy 2.0 async + Alembic)

Convenciones obligatorias para la capa de datos de este template. Complementa
`fastapi-expert` §8 (queries, N+1, paginación); aquí vive el **modelado**: relaciones,
constraints, sesiones, transacciones y migraciones.

El template no incluye DB por defecto: cuando un plan la introduzca, la primera tarea es
`uv add "sqlalchemy[asyncio]" asyncpg alembic` (PostgreSQL es el default del template).

---

## 1. Setup: engine, sesión y naming conventions

```python
# src/database.py
from collections.abc import AsyncIterator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from src.config import settings

engine = create_async_engine(settings.DATABASE_URL, pool_pre_ping=True)
async_session = async_sessionmaker(engine, expire_on_commit=False)

# Nombres deterministas de constraints → migraciones Alembic reproducibles y reversibles.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with async_session() as session:
        yield session
```

- El engine se crea una vez a nivel de módulo y se cierra en el `lifespan`
  (`await engine.dispose()`) — regla Docker/graceful-shutdown de `CLAUDE.md` §4.1.
- `expire_on_commit=False` es obligatorio en async: evita lazy-refresh tras commit.
- `DATABASE_URL` (formato `postgresql+asyncpg://...`) llega por `BaseSettings`, nunca
  hardcodeada; documentada en `.env.example`.

## 2. Convenciones de modelado

- Tablas en **singular**, `lower_snake_case`: `user`, `post`, `payment_account`.
- PK por defecto: `id: Mapped[int] = mapped_column(primary_key=True)` (identity).
  Si el id se expone públicamente en la API y no debe ser adivinable, usa UUID
  (`Mapped[uuid.UUID]` + `server_default=func.gen_random_uuid()`) — decisión del plan.
- Timestamps en **toda** tabla vía mixin (los pone la DB, no Python):

```python
from datetime import datetime
from sqlalchemy import func
from sqlalchemy.orm import Mapped, mapped_column


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
```

- Los modelos ORM viven en `src/<dominio>/models.py`, **separados** de los schemas
  Pydantic (`schemas.py`). Las responses usan `model_config = ConfigDict(from_attributes=True)`;
  nunca devuelvas un modelo ORM crudo desde un router.

## 3. Relaciones

**Regla de oro async:** `lazy="raise"` en toda relación. El lazy loading implícito en
async lanza `MissingGreenlet`; con `raise` el error aparece en desarrollo y obliga a
declarar el eager loading (`selectinload`/`joinedload`) en cada query que lo necesite.

**1-N (User → Post):**
```python
class User(TimestampMixin, Base):
    __tablename__ = "user"
    id: Mapped[int] = mapped_column(primary_key=True)
    posts: Mapped[list["Post"]] = relationship(
        back_populates="author",
        cascade="all, delete-orphan",   # hijos sin sentido sin el padre
        lazy="raise",
    )


class Post(TimestampMixin, Base):
    __tablename__ = "post"
    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(
        ForeignKey("user.id", ondelete="CASCADE"), index=True
    )
    author: Mapped["User"] = relationship(back_populates="posts", lazy="raise")
```

- `back_populates` explícito en ambos lados (nunca `backref`).
- **Toda FK lleva `index=True`** (PostgreSQL no las indexa solo) y `ondelete` explícito:
  `CASCADE` si el hijo no existe sin el padre, `RESTRICT` si borrar debe fallar,
  `SET NULL` (columna nullable) si el hijo sobrevive huérfano.
- El borrado se decide **en la DB** (`ondelete`), y `cascade=` del ORM se alinea con eso.

**N-N (Post ↔ Tag), tabla de asociación sin datos propios:**
```python
post_tag = Table(
    "post_tag",
    Base.metadata,
    Column("post_id", ForeignKey("post.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tag.id", ondelete="CASCADE"), primary_key=True),
)

class Post(Base):
    tags: Mapped[list["Tag"]] = relationship(secondary=post_tag, lazy="raise")
```

Si la asociación tiene datos propios (ej. `role`, `added_at`), usa un **modelo de
asociación** (clase con su propia PK compuesta) en lugar de `Table`, y navega a través
de él explícitamente.

**1-1:** como 1-N con `uselist=False` + `UniqueConstraint` en la FK.

## 4. Constraints e índices

Las invariantes del negocio que la DB pueda garantizar van en la DB, no solo en Pydantic:

```python
class Subscription(TimestampMixin, Base):
    __tablename__ = "subscription"
    __table_args__ = (
        UniqueConstraint("user_id", "plan_id"),          # un plan por usuario
        CheckConstraint("price >= 0", name="price_positive"),
        Index("ix_subscription_user_status", "user_id", "status"),  # índice compuesto p/ query frecuente
    )
```

- `UniqueConstraint` para unicidad de negocio (Pydantic no protege contra carreras).
- `CheckConstraint` para rangos/estados válidos.
- Índices compuestos solo para queries reales del plan (columna más selectiva primero);
  no indexes "por si acaso".
- Columnas `Mapped[str]` con límite real: `mapped_column(String(255))` — nunca TEXT
  ilimitado para campos acotados.

## 5. Sesiones y transacciones

- **Una sesión por request**, inyectada con `Depends(get_db)` (alias
  `DB = Annotated[AsyncSession, Depends(get_db)]`).
- **El service es dueño de la transacción**, no el router ni la dependency:

```python
# src/posts/service.py
async def create_post(db: AsyncSession, data: PostCreate, author_id: int) -> Post:
    post = Post(**data.model_dump(), author_id=author_id)
    db.add(post)
    try:
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        raise PostAlreadyExists() from e   # excepción de dominio, no IntegrityError crudo
    await db.refresh(post)
    return post
```

- Varias escrituras que deben ser atómicas → **una** transacción
  (`async with db.begin():` o un solo `commit` al final), nunca commits intermedios.
- Los `IntegrityError`/`OperationalError` se traducen a excepciones de dominio en el
  service; el router jamás ve excepciones de SQLAlchemy.
- Lecturas puras: sin commit; no abuses de `refresh` (solo si necesitas defaults
  generados por la DB).

## 6. Migraciones (Alembic)

- Setup async: `uv run alembic init -t async migrations`; en `env.py` apunta
  `target_metadata = Base.metadata` e importa **todos** los `models.py` de los dominios
  (si no, autogenerate "borra" tablas que no ve).
- **Toda** alteración de esquema pasa por una migración. `Base.metadata.create_all`
  está prohibido fuera de fixtures de test.
- `alembic revision --autogenerate` es un borrador: **revisa el diff** antes de aceptar
  (autogenerate no detecta renames — los convierte en drop+add que pierde datos).
- Una migración por tarea, **reversible** (`downgrade` real). Archivo nombrado
  `YYYY-MM-DD_slug.py` (config `file_template` de alembic.ini).
- No mezcles cambio de esquema y backfill de datos en la misma migración; si hay
  backfill, es una migración separada e idempotente.
- En despliegue (Docker): las migraciones corren como **paso previo al arranque**
  (`uv run alembic upgrade head` como job/comando de release), no en el `lifespan` —
  con varias réplicas el lifespan provoca carreras. El plan (§8 Despliegue) debe decir
  cómo se ejecutan.

## 7. Testing de la capa de datos

- Tests de service/router con DB: PostgreSQL real vía `compose.yaml` (o testcontainers),
  no SQLite — los CheckConstraints, tipos y `ondelete` difieren y darían falsos verdes.
- Fixture de aislamiento: transacción que se revierte al final de cada test:

```python
@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    async with engine.connect() as conn:
        await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)
        yield session
        await session.close()
        await conn.rollback()   # nada persiste entre tests
```

- Lógica de negocio pura (sin SQL relevante): repositorio en memoria
  (skill `architecture-patterns`, sección Testing) en lugar de DB real.

## 8. Anti-patrones (bloqueantes en review)

| Anti-patrón | Por qué | Correcto |
|---|---|---|
| Lazy loading en async (`MissingGreenlet`) | rompe en runtime | `lazy="raise"` + `selectinload` |
| FK sin índice ni `ondelete` | scans + huérfanos | `ForeignKey(..., ondelete=...)`, `index=True` |
| Unicidad solo en Pydantic | carreras concurrentes | `UniqueConstraint` + capturar `IntegrityError` |
| `create_all` en producción | esquema sin historia | migraciones Alembic |
| Commit en el router | transacción sin dueño | el service es dueño de la transacción |
| Devolver modelos ORM en responses | acopla API a la DB | schema Pydantic con `from_attributes` |
| `IntegrityError` llegando al cliente | filtra detalles internos | traducir a excepción de dominio |
| Editar una migración ya aplicada | divergencia entre entornos | nueva migración correctiva |

## Related Skills

- `fastapi-expert` §8 — queries, eager loading, paginación, naming de columnas.
- `architecture-patterns` — cuándo abstraer un repositorio con `Protocol`.

**Version:** 1.0.0
