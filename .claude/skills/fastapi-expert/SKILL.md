---
name: fastapi-expert
description: "Expert-level FastAPI and Python backend patterns. PROACTIVELY use when writing or reviewing any Python API code in this project: FastAPI routers, Pydantic schemas, SQLAlchemy models, dependency injection, background tasks, async code, settings/config, testing, or Docker deployment. This is the canonical pattern reference for phases 2-4 of the SDD flow."
---

# FastAPI & Python Expert Skill

Expert-level patterns for FastAPI projects: structure, async, Pydantic, SQLAlchemy, testing, configuration, and Docker deployment.

---

## 1. Project Structure

Organize by **domain**, not by file type:

```
src/
├── {domain}/               # e.g., auth/, posts/, agents/
│   ├── router.py           # API endpoints
│   ├── schemas.py          # Pydantic models
│   ├── models.py           # DB models
│   ├── service.py          # Business logic
│   ├── dependencies.py     # Route dependencies
│   ├── config.py           # Domain env vars (BaseSettings)
│   ├── constants.py        # Constants and error codes
│   ├── exceptions.py       # Domain-specific exceptions
│   └── utils.py            # Helpers
├── config.py               # Global config
├── models.py               # Global models
├── exceptions.py           # Global exceptions
├── database.py             # DB connection
└── main.py                 # App init + lifespan
```

**Import convention across domains:**
```python
from src.auth import constants as auth_constants
from src.notifications import service as notification_service
```

---

## 2. App Init & Lifespan

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.connect()     # Startup
    yield
    await database.disconnect()  # Shutdown

app = FastAPI(lifespan=lifespan)
```

---

## 3. Pydantic v2 Patterns

```python
from pydantic import BaseModel, EmailStr, Field, field_validator, ConfigDict

class UserCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, populate_by_name=True)

    email: EmailStr
    name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=8)
    age: int = Field(ge=18)

    @field_validator('name')
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError('Name cannot be empty')
        return v.strip()
```

**Split BaseSettings by domain:**
```python
# src/auth/config.py
from pydantic_settings import BaseSettings

class AuthConfig(BaseSettings):
    JWT_ALG: str
    JWT_SECRET: str
    JWT_EXP: int = 5

auth_settings = AuthConfig()
```

---

## 4. Dependency Injection

```python
from typing import Annotated
from fastapi import Depends, HTTPException

async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db)
) -> User:
    user = await verify_token(token, db)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")
    return user

# Aliases for cleaner signatures
CurrentUser = Annotated[User, Depends(get_current_user)]
DB = Annotated[AsyncSession, Depends(get_db)]

@app.get("/me")
async def get_me(user: CurrentUser, db: DB):
    return user
```

**Use dependencies for validation, not just DI:**
```python
async def valid_post_id(post_id: UUID4, db: DB) -> Post:
    post = await service.get_by_id(db, post_id)
    if not post:
        raise PostNotFound()
    return post

# Chain dependencies
async def valid_owned_post(
    post: Post = Depends(valid_post_id),
    token_data: dict = Depends(parse_jwt_data),
) -> Post:
    if post.creator_id != token_data["user_id"]:
        raise UserNotOwner()
    return post
```

> Dependencies are cached per request — the same dependency called multiple times executes only once.

---

## 5. Async Routes

| Scenario | Solution |
|---|---|
| Non-blocking I/O | `async def` + `await` |
| Blocking I/O | `def` sync (runs in threadpool) |
| Sync lib in async context | `run_in_threadpool()` |
| CPU-intensive | Celery / multiprocessing |

```python
from fastapi.concurrency import run_in_threadpool

@router.get("/")
async def call_sync_library():
    result = await run_in_threadpool(sync_client.make_request, data=my_data)
    return result
```

---

## 6. Background Tasks

```python
from fastapi import BackgroundTasks

@app.post("/users/")
async def create_user(user: UserCreate, background_tasks: BackgroundTasks, db: DB):
    db_user = await crud.create_user(db, user)
    background_tasks.add_task(send_welcome_email, user.email)
    return db_user
```

---

## 7. Exception Handling

```python
class AppError(Exception):
    def __init__(self, message: str, code: str = "UNKNOWN", status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)

class NotFoundError(AppError):
    def __init__(self, resource: str, id: int):
        super().__init__(f"{resource} {id} not found", "NOT_FOUND", 404)

@app.exception_handler(AppError)
async def app_exception_handler(request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": exc.code, "message": exc.message}
    )
```

**Result pattern (opcional, para lógica de servicio):**
```python
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar('T')
E = TypeVar('E')

@dataclass
class Ok(Generic[T]):
    value: T

@dataclass
class Err(Generic[E]):
    error: E

Result = Ok[T] | Err[E]

# Usage
match await get_user(123):
    case Ok(user): ...
    case Err(error): ...
```

---

## 8. SQLAlchemy 2.0

> Aquí: queries, eager loading y paginación. El **modelado** (relaciones, `ondelete`,
> constraints, sesiones/transacciones, migraciones Alembic) vive en la skill
> `database-patterns` — úsala siempre que toques `models.py` o migraciones.

```python
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True, index=True)
    name: Mapped[str]
    is_active: Mapped[bool] = mapped_column(default=True)
    posts: Mapped[list["Post"]] = relationship(back_populates="author")
```

**Async queries:**
```python
async def get_user(db: AsyncSession, user_id: int) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()
```

**Prevenir N+1 con eager loading:**
```python
stmt = select(User).options(
    selectinload(User.posts),   # Query separada
    joinedload(User.profile)    # JOIN
)
```

**Paginación:**
```python
async def get_paginated(db: AsyncSession, page: int = 1, per_page: int = 20):
    total = await db.scalar(select(func.count()).select_from(User))
    result = await db.execute(select(User).offset((page-1)*per_page).limit(per_page))
    return result.scalars().all(), total
```

**Naming conventions DB:**
- `lower_case_snake`, tablas en singular: `post`, `user`
- Timestamps: `created_at`, `updated_at`
- Grupos con prefijo: `payment_account`, `payment_bill`

---

## 9. Configuración y despliegue (Docker)

El destino final de la app es un contenedor (ver `Dockerfile` y `compose.yaml` en la raíz).
Patrones que el código debe respetar para que eso funcione:

**Toda config por entorno, vía `BaseSettings`:**
```python
# src/config.py
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    ENVIRONMENT: str = "local"          # local | staging | production
    DATABASE_URL: str | None = None

settings = Settings()
```
- Cada variable nueva se refleja en `.env.example` (sin valores reales).
- Nunca hardcodear hosts/puertos/secretos. Dentro del contenedor `.env` no existe:
  las variables llegan por el entorno (compose `env_file`/`environment`).

**Health check obligatorio** (lo consume el `HEALTHCHECK` del Dockerfile):
```python
@app.get("/health", tags=["infra"], include_in_schema=False)
async def health() -> dict[str, str]:
    return {"status": "ok"}   # sin tocar DB ni servicios externos
```

**Lifespan = graceful shutdown:** todo recurso con ciclo de vida (engine de DB, cliente
HTTP compartido) se crea y cierra en el `lifespan` (§2). Uvicorn maneja SIGTERM y espera
a que terminen las requests en curso — no atrapes señales a mano.

**Logging a stdout**, formato simple, configurado una sola vez en `main.py`:
```python
import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger(__name__)   # por módulo; nunca print()
```

**Reglas de imagen** (ya materializadas en el `Dockerfile`, no las dupliques):
- Multi-stage con uv y `uv sync --locked --no-dev`: la imagen no lleva ruff/pytest.
- Usuario no-root, puerto 8000, `uvicorn src.main:app` sin `--reload`.
- 1 proceso por contenedor; escalar = más réplicas, no más workers.
- Docs OpenAPI ocultas en producción (§13).

---

## 10. Async Best Practices

```python
# Parallel I/O
user, posts, notifs = await asyncio.gather(
    get_user(user_id),
    get_user_posts(user_id),
    get_notifications(user_id)
)

# Timeout
async with asyncio.timeout(5.0):
    return await client.get(url)

# Semáforo para concurrencia controlada
semaphore = asyncio.Semaphore(10)
async def fetch_limited(url):
    async with semaphore:
        return await fetch(url)

# TaskGroup (Python 3.11+)
async with asyncio.TaskGroup() as tg:
    for item in items:
        tg.create_task(process_item(item))
```

---

## 11. Type Hints (Python 3.10+)

```python
def get_users(active: bool | None = None) -> list[User]: ...

T = TypeVar('T', bound=BaseModel)

async def get_or_404(db: AsyncSession, model: type[T], id: int) -> T:
    obj = await db.get(model, id)
    if obj is None:
        raise HTTPException(status_code=404)
    return obj

class Repository(Protocol):
    async def get(self, id: int) -> Model | None: ...
    async def create(self, data: dict) -> Model: ...
```

---

## 12. Testing

```python
import pytest
from httpx import AsyncClient, ASGITransport

@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as client:
        yield client

@pytest.fixture
async def db_session():
    async with async_session() as session:
        yield session
        await session.rollback()

@pytest.mark.asyncio
async def test_endpoint(client: AsyncClient):
    resp = await client.post("/users/")
    assert resp.status_code == 201

@pytest.mark.parametrize("email,valid", [
    ("test@example.com", True),
    ("invalid", False),
])
def test_validate_email(email, valid):
    assert validate_email(email) == valid

# Mock async
from unittest.mock import AsyncMock, patch

async def test_sends_email():
    with patch('app.services.send_email', new_callable=AsyncMock) as mock:
        await create_user(UserCreate(email="test@example.com"))
        mock.assert_called_once()
```

---

## 13. API Documentation & Config

```python
# Ocultar docs en producción
if ENVIRONMENT not in ("local", "staging"):
    app_configs["openapi_url"] = None

# Documentar endpoints correctamente
@router.post(
    "/items",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Items"],
    responses={
        201: {"model": CreatedResponse},
        400: {"model": ErrorResponse},
    },
)
```

---

## 14. REST & Migrations

- Usar nombres de path variables consistentes para reutilizar dependencies
- Alembic: migraciones estáticas y reversibles
- Nombre de archivos: `2024-08-24_add_post_content_idx.py`

---

## Quick Reference

| Escenario | Solución |
|---|---|
| Non-blocking I/O | `async def` + `await` |
| Blocking I/O | `def` sync |
| Sync lib en async | `run_in_threadpool()` |
| CPU intensivo | Celery / multiprocessing |
| Validación en request | Dependency con DB check |
| Validación compartida | Dependency chaining |
| Config por dominio | `BaseSettings` separado |
| Queries complejas | SQL con JSON aggregation |
| N+1 ORM | `selectinload` / `joinedload` |
| Transacciones | `async with db.begin()` |
| Config/secretos | env vars + `BaseSettings`, reflejar en `.env.example` |
| Health check | `GET /health` sin dependencias externas |
| Despliegue | Docker multi-stage (ver `Dockerfile` raíz) |

**Version:** 2.1.0 — FastAPI-only + sección de configuración y despliegue Docker