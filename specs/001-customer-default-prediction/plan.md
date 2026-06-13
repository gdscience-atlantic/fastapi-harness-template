# Plan técnico — Predicción de riesgo de mora de clientes

> Fase 2 (Plan). El CÓMO técnico. Firmas, contratos y pseudocódigo sí; cuerpos de funciones
> reales no. Todo traza a un requisito de la spec.

- **ID:** 001-customer-default-prediction — ver `spec.md`
- **Estado:** Borrador
- **Autor / fecha:** tech-planner — 2026-06-12

---

## 1. Resumen de la solución

API FastAPI async organizada por dominios (`auth`, `data`, `customers`, `training`,
`predictions`, `ml`) con persistencia en PostgreSQL (SQLAlchemy 2.0 async + Alembic). El
trabajo pesado y CPU-intensivo (entrenamiento del modelo y scoring de lotes con SHAP) se
delega a un **worker Celery con broker/result-backend Redis**, porque `BackgroundTasks` de
FastAPI corre dentro del proceso uvicorn y no soporta el volumen ni el SLA exigidos
(RF5, RF8, RF12). El modelo es **LightGBM** serializado con joblib en disco, registrado en
la tabla `ml_model`; la explicabilidad usa **TreeSHAP** (`shap.TreeExplainer`), que es
exacto y rápido para modelos de árbol. Autenticación JWT con RBAC (admin / analista) vía
dependencias `Annotated`.

---

## 2. Arquitectura

### 2.1 Estructura de carpetas (por dominio)

```
src/
├── main.py                  # App init + lifespan (engine DB, Redis client) + health + exception handlers + routers /api/v1
├── config.py                # Settings global (ENVIRONMENT, DATABASE_URL, REDIS_URL, MODEL_STORAGE_DIR)
├── database.py              # engine async, async_session, get_db, Base + NAMING_CONVENTION (skill database-patterns §1)
├── models.py                # Base mixins compartidos (TimestampMixin)
├── exceptions.py            # AppError base + handler global
├── celery_app.py            # Instancia Celery + config (broker/backend Redis, serializer, time limits)
├── auth/
│   ├── router.py            # POST /auth/login, POST /auth/logout
│   ├── schemas.py           # LoginRequest, TokenResponse
│   ├── models.py            # User (credenciales, rol)
│   ├── service.py           # autenticación, hashing, emisión/validación de JWT
│   ├── dependencies.py      # get_current_user, require_admin, require_analyst_or_admin
│   ├── security.py          # helpers de hashing (passlib) y JWT (python-jose)
│   ├── config.py            # AuthConfig (JWT_SECRET, JWT_ALG, JWT_EXP_MINUTES)
│   ├── constants.py         # Role enum, error codes
│   └── exceptions.py        # InvalidCredentials, NotAuthenticated, InsufficientRole
├── customers/
│   ├── models.py            # CustomerProfile (snapshot del CSV por customer_id)
│   ├── schemas.py           # CustomerProfileRead, CustomerFeatures (para el modelo)
│   ├── service.py           # upsert por customer_id, lectura por lista de ids
│   └── constants.py         # nombres de columnas/features, enums categóricos
├── data/
│   ├── router.py            # POST /data/uploads, GET /data/status
│   ├── schemas.py           # UploadSummaryResponse, DataStatusResponse, RowError
│   ├── service.py           # validación de CSV, parseo, upsert masivo, conteos
│   ├── constants.py         # esquema esperado de columnas (§9 spec), reglas de validación
│   └── exceptions.py        # InvalidFile, MissingColumns, EmptyFile
├── training/
│   ├── router.py            # POST /training/jobs, GET /training/jobs/{job_id}
│   ├── schemas.py           # TrainingJobCreateResponse, TrainingJobStatusResponse
│   ├── models.py            # TrainingJob
│   ├── service.py           # crear job, encolar tarea Celery, consultar estado
│   ├── tasks.py             # tarea Celery train_model (CPU intensivo)
│   ├── constants.py         # JobStatus enum
│   └── exceptions.py        # NoDataToTrain, TrainingJobNotFound
├── predictions/
│   ├── router.py            # POST /predictions/batches, GET .../{id}, .../{id}/results, GET /predictions/batches
│   ├── schemas.py           # BatchCreateRequest, BatchCreateResponse, BatchStatusResponse,
│   │                        # BatchItemResult, PaginatedResults, ShapContribution
│   ├── models.py            # PredictionBatch, BatchItem
│   ├── service.py           # crear lote, encolar, consultar estado, paginar resultados
│   ├── tasks.py             # tarea Celery score_batch (carga modelo + predict + SHAP)
│   ├── constants.py         # BatchStatus enum, Recommendation enum, ItemStatus enum
│   └── exceptions.py        # NoModelAvailable, EmptyBatch, BatchNotFound, BatchNotOwned
└── ml/
    ├── registry.py          # localizar/registrar el modelo activo (lee ml_model en DB)
    ├── pipeline.py          # contrato del preprocesamiento (encoders + orden de features)
    ├── trainer.py           # firma de entrenamiento LightGBM (sin cuerpo real)
    ├── predictor.py         # firma de inferencia por lotes + TreeSHAP
    ├── storage.py           # guardar/cargar artefacto joblib desde MODEL_STORAGE_DIR
    └── schemas.py           # ModelMetadata, FeatureContribution
```

> El dominio `ml` no expone routers: es la capa de lógica de modelo que consumen las
> tareas Celery de `training` y `predictions`. Mantiene el código de modelo separado de la
> capa web (skill `fastapi-expert` §1, separación por dominio).

### 2.2 Integración de componentes (API → cola → worker → BD)

```
                    ┌─────────────────────────────────────────────┐
   Cliente ───────▶ │  uvicorn (src.main:app)  — async, no-root    │
   (HTTP+JWT)       │  routers finos /api/v1, services con DB       │
                    └───────┬──────────────────────────┬───────────┘
                            │ INSERT job/batch (Todo)   │ enqueue task
                            ▼                           ▼
                    ┌───────────────┐           ┌───────────────┐
                    │  PostgreSQL   │◀──────────│     Redis      │  (broker + result backend)
                    │ (estado/datos)│  update   │  cola Celery   │
                    └───────────────┘  estado   └──────┬─────────┘
                            ▲                           │ consume
                            │  escribe resultados       ▼
                            │                   ┌───────────────────────────┐
                            └───────────────────│  Celery worker (proceso    │
                                                │  aparte): train_model /     │
                                                │  score_batch + LightGBM+SHAP│
                                                └───────────────────────────┘
```

Flujo de un lote (RF8, RF9, RF12):
1. `POST /api/v1/predictions/batches` → el service crea `PredictionBatch` (estado `pending`)
   y los `BatchItem` (estado `pending`) en una transacción, responde **202** con `batch_id`.
2. El service encola `score_batch.delay(batch_id)` en Redis. La conexión HTTP se cierra
   (el solicitante no la mantiene abierta — RF12).
3. El worker Celery toma la tarea, mueve el lote a `processing`, carga el modelo activo,
   resuelve qué `customer_id` tienen perfil, predice en bloque, calcula SHAP, escribe los
   `BatchItem` y marca el lote `completed` (o `failed` con motivo).
4. El analista consulta `GET .../status` y `GET .../results` (paginado) cuando quiera.

> Las migraciones Alembic corren como **paso de release previo al arranque**, nunca en el
> lifespan (skill `database-patterns` §6). El `lifespan` solo abre/cierra el engine DB y el
> cliente Redis para graceful shutdown (CLAUDE.md §4.1).

---

## 3. Modelo de datos

Convenciones: SQLAlchemy 2.0 async, `Mapped`/`mapped_column`, tablas en singular
`snake_case`, `TimestampMixin` en toda tabla, `lazy="raise"` en relaciones, toda FK con
`index=True` + `ondelete` explícito (skill `database-patterns` §2-§4).

### 3.1 Entidades

**`user`** (RF14, RF15, RF16)

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `id` | `int` | PK | identity |
| `email` | `str` | `String(255)`, `unique=True`, `index=True` | login |
| `hashed_password` | `str` | `String(255)`, not null | bcrypt vía passlib |
| `role` | `str` (Enum) | not null, `CheckConstraint` in (`admin`,`analyst`) | RBAC |
| `is_active` | `bool` | default `True` | desactivar sin borrar |
| `created_at`/`updated_at` | `datetime` | server_default | mixin |

**`customer_profile`** (RF1, RF4, RF11) — snapshot consolidado por cliente (§9 spec, una
fila por cliente, no serie temporal).

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `customer_id` | `str` | PK, `String(64)` | llave opaca del negocio (numérica o alfanumérica, spec §7) |
| `stratum` | `int` | `CheckConstraint 1..6` | feature categórica ordinal |
| `city` | `str` | `String(120)`, not null | feature categórica |
| `contract_type` | `str` | `String(40)`, not null | feature categórica |
| `months_as_customer` | `int` | `CheckConstraint >= 0` | feature numérica |
| `avg_monthly_consumption_m3` | `Numeric(12,2)` | `CheckConstraint >= 0` | feature numérica |
| `last_3_invoices_paid` | `int` | `CheckConstraint 0..3` | feature numérica |
| `days_overdue_last_invoice` | `int` | `CheckConstraint >= 0` | feature numérica |
| `total_debt_cop` | `Numeric(16,2)` | `CheckConstraint >= 0` | feature numérica |
| `num_payment_agreements` | `int` | `CheckConstraint >= 0` | feature numérica |
| `had_service_cut` | `bool` | not null | feature binaria |
| `last_contact_channel` | `str` | `String(40)`, not null | feature categórica |
| `pqr_last_6months` | `int` | `CheckConstraint >= 0` | feature numérica |
| `consumption_trend` | `str` | `String(20)`, not null | feature categórica |
| `defaulted_next_month` | `bool` \| null | nullable | etiqueta; presente solo en datos de entrenamiento (§9) |
| `created_at`/`updated_at` | `datetime` | server_default + onupdate | el upsert refresca `updated_at` (RF4) |

> PK = `customer_id` (no surrogate): el upsert por `customer_id` (RF4 / CA4) usa
> `INSERT ... ON CONFLICT (customer_id) DO UPDATE` de PostgreSQL, evitando duplicados sin
> SELECT previo. `defaulted_next_month` es nullable porque el flujo de predicción no la
> trae y solo el de entrenamiento la exige.

**`ml_model`** (RF6, RF7) — registro de versiones del modelo entrenado.

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `id` | `int` | PK | versión incremental |
| `version` | `str` | `String(40)`, `unique=True` | etiqueta legible (p.ej. `2026-06-12T10:00:00`) |
| `artifact_path` | `str` | `String(512)`, not null | ruta del joblib en `MODEL_STORAGE_DIR` |
| `status` | `str` (Enum) | `CheckConstraint` in (`active`,`archived`) | solo uno `active` a la vez |
| `metrics` | `JSONB` | nullable | ROC-AUC, PR-AUC, F1 del hold-out (skill data-science §metrics) |
| `feature_schema` | `JSONB` | not null | orden de columnas + categorías vistas, para inferencia reproducible |
| `trained_at` | `datetime` | server_default | fecha del modelo (CA6) |
| `training_job_id` | `int` | FK `training_job.id`, `ondelete="SET NULL"`, nullable, `index=True` | qué job lo produjo |

> Unicidad de "modelo activo": índice parcial `uq_ml_model_one_active` →
> `Index("uq_ml_model_one_active", "status", unique=True, postgresql_where=(status=='active'))`.
> Garantiza en la DB que nunca haya dos modelos activos (RF7), no solo en código.

**`training_job`** (RF5, RF6) — estado del entrenamiento encolado.

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `id` | `int` | PK | |
| `celery_task_id` | `str` | `String(64)`, nullable, `index=True` | correlación con la cola |
| `status` | `str` (Enum) | `CheckConstraint` in (`pending`,`processing`,`completed`,`failed`) | CA6 |
| `requested_by` | `int` | FK `user.id`, `ondelete="RESTRICT"`, `index=True` | auditoría (admin) |
| `error_message` | `str` \| null | `String(1024)`, nullable | motivo si `failed` (RF6) |
| `rows_used` | `int` \| null | nullable | nº de filas de entrenamiento |
| `started_at` / `finished_at` | `datetime` \| null | nullable | métricas de duración |
| `created_at`/`updated_at` | `datetime` | server_default | mixin |

**`prediction_batch`** (RF8, RF9, RF13) — un lote de solicitudes de crédito.

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `id` | `int` | PK | `batch_id` expuesto en API |
| `celery_task_id` | `str` | `String(64)`, nullable, `index=True` | correlación con la cola |
| `status` | `str` (Enum) | `CheckConstraint` in (`pending`,`processing`,`completed`,`failed`) | CA8 |
| `requested_by` | `int` | FK `user.id`, `ondelete="RESTRICT"`, `index=True` | dueño del lote (historial por usuario) |
| `model_id` | `int` \| null | FK `ml_model.id`, `ondelete="RESTRICT"`, nullable, `index=True` | modelo usado (RF10d); null hasta que el worker lo fija |
| `total_items` | `int` | `CheckConstraint > 0` | nº de customer_ids (rechaza lote vacío, RF8) |
| `error_message` | `str` \| null | `String(1024)`, nullable | motivo si `failed` |
| `created_at`/`updated_at` | `datetime` | server_default | fecha del lote (CA11) |

**`batch_item`** (RF10, RF11, RF13) — resultado individual por cliente en el lote.

| Campo | Tipo | Constraints | Notas |
| --- | --- | --- | --- |
| `id` | `int` | PK | |
| `batch_id` | `int` | FK `prediction_batch.id`, `ondelete="CASCADE"`, `index=True` | hijo del lote |
| `customer_id` | `str` | `String(64)`, `index=True` | NO FK (el cliente puede no existir → RF11) |
| `status` | `str` (Enum) | `CheckConstraint` in (`scored`,`no_history`,`error`) | `no_history` cubre RF11/CA10 |
| `recommendation` | `str` \| null | Enum (`approve`,`reject`), nullable | null si `no_history` (RF10a, CA10) |
| `default_probability` | `Numeric(6,5)` \| null | `CheckConstraint 0..1`, nullable | probabilidad de mora (RF10b) |
| `shap_contributions` | `JSONB` \| null | nullable | top-N features con dirección+magnitud (RF10c, CA9) |
| `predicted_at` | `datetime` \| null | nullable | timestamp de la predicción (RF10d) |
| `created_at`/`updated_at` | `datetime` | server_default | mixin |

> `customer_id` en `batch_item` deliberadamente **no es FK**: RF11/CA10 exigen que un
> cliente sin perfil produzca un item con estado `no_history` en vez de fallar; una FK
> rompería el `INSERT`. El worker valida la existencia consultando `customer_profile`.
> `shap_contributions` como `JSONB`: cada elemento `{feature, value, direction}` donde
> `direction ∈ {increases_risk, decreases_risk}` (signo del SHAP value).

### 3.2 Relaciones

| Relación | Cardinalidad | ondelete | Eager loading típico |
| --- | --- | --- | --- |
| `prediction_batch` → `batch_item` | 1-N | `CASCADE` | `selectinload` solo en results (paginado por query directa, no relación) |
| `user` → `prediction_batch` | 1-N | `RESTRICT` (no borrar usuarios con historial — RF13 retención permanente) | sin eager (se filtra por `requested_by`) |
| `user` → `training_job` | 1-N | `RESTRICT` | sin eager |
| `training_job` → `ml_model` | 1-1 (opcional) | `SET NULL` | sin eager |
| `prediction_batch` → `ml_model` | N-1 | `RESTRICT` (no borrar un modelo referenciado por lotes — auditoría) | `joinedload` en status para mostrar versión |

Todas las relaciones con `back_populates` explícito y `lazy="raise"` (skill
`database-patterns` §3). El cascade del ORM en `prediction_batch.items` se alinea con el
`ondelete="CASCADE"` de la FK.

### 3.3 Índices y unicidad (justificados por queries del plan)

- `ix_user_email` (unique): login por email (`POST /auth/login`).
- `customer_profile.customer_id` (PK): lookup masivo por lista de ids en el scoring del lote.
- `ix_prediction_batch_requested_by`: `GET /predictions/batches` filtra por dueño (historial por usuario, RF13).
- `Index("ix_batch_item_batch_id_id", "batch_id", "id")`: paginación estable de results por lote
  (`WHERE batch_id = ? ORDER BY id LIMIT/OFFSET`), evita full scan en lotes de 10 000 items.
- `uq_ml_model_one_active` (parcial, `WHERE status='active'`): invariante RF7 en la DB.
- `ix_training_job_celery_task_id`, `ix_prediction_batch_celery_task_id`: correlación cola↔BD.

### 3.4 Migración Alembic de la feature

Una migración inicial `2026-06-12_initial_schema.py` que **crea**: `user`, `customer_profile`,
`ml_model`, `training_job`, `prediction_batch`, `batch_item`, con sus FKs, CheckConstraints,
índices (incluido el parcial de modelo activo) y el `NAMING_CONVENTION` para nombres
deterministas. `downgrade` real que dropea en orden inverso de dependencias. Sin backfill de
datos en esta migración (el seed de usuarios admin va en una migración/idempotente aparte o
script de bootstrap). Corre como paso de release `uv run alembic upgrade head` antes de
arrancar contenedor (skill `database-patterns` §6).

### 3.5 Schemas Pydantic v2 (separados de los modelos ORM)

Responses con `model_config = ConfigDict(from_attributes=True)`; nunca se devuelve un modelo
ORM crudo (skill `database-patterns` §2). Schemas notables:

- `auth`: `LoginRequest{email, password}`, `TokenResponse{access_token, token_type}`.
- `data`: `UploadSummaryResponse{accepted, rejected, row_errors: list[RowError]}`,
  `RowError{row_number, errors: list[str]}`, `DataStatusResponse{total_profiles, last_upload_at}`.
- `customers`: `CustomerFeatures` (DTO interno con las 14 features de entrada al modelo).
- `training`: `TrainingJobCreateResponse{job_id, status}`,
  `TrainingJobStatusResponse{job_id, status, trained_model_version?, trained_at?, error_message?}`.
- `predictions`:
  - `BatchCreateRequest{customer_ids: list[str] = Field(min_length=1)}` (rechaza lote vacío, RF8).
  - `BatchCreateResponse{batch_id, status, total_items}`.
  - `BatchStatusResponse{batch_id, status, total_items, model_version?, created_at, error_message?}`.
  - `ShapContribution{feature: str, value: float, direction: Literal["increases_risk","decreases_risk"]}`.
  - `BatchItemResult{customer_id, status, recommendation?, default_probability?,
    top_contributions: list[ShapContribution], predicted_at?, model_version?}`.
  - `PaginatedResults{items: list[BatchItemResult], page, per_page, total}`.

---

## 4. Contratos de API

Todos los routers bajo `/api/v1` (versionado por URL), recursos en plural kebab-case,
campos JSON `snake_case`, formato de error único `{"code","message"}` (skill
`api-design-principles`). Todas las rutas requieren JWT salvo `/auth/login` y `/health`.

| Método | Ruta | Request | Response | Códigos | RF |
| --- | --- | --- | --- | --- | --- |
| POST | `/api/v1/auth/login` | `LoginRequest{email,password}` | `TokenResponse{access_token,token_type}` | 200 / 401 `INVALID_CREDENTIALS` / 422 | RF14 |
| POST | `/api/v1/auth/logout` | — (JWT) | `204` | 204 / 401 | RF14 |
| POST | `/api/v1/data/uploads` | `multipart/form-data` archivo CSV (admin) | `UploadSummaryResponse{accepted,rejected,row_errors}` | 200 / 400 `INVALID_FILE`/`MISSING_COLUMNS`/`EMPTY_FILE` / 401 / 403 `FORBIDDEN` / 422 | RF1, RF2, RF3, RF4 |
| GET | `/api/v1/data/status` | — (admin) | `DataStatusResponse{total_profiles,last_upload_at}` | 200 / 401 / 403 | RF3 |
| POST | `/api/v1/training/jobs` | — (admin) | `TrainingJobCreateResponse{job_id,status}` | 202 / 401 / 403 / 409 `NO_DATA_TO_TRAIN` | RF5 |
| GET | `/api/v1/training/jobs/{job_id}` | — (admin) | `TrainingJobStatusResponse` | 200 / 401 / 403 / 404 `TRAINING_JOB_NOT_FOUND` | RF6 |
| POST | `/api/v1/predictions/batches` | `BatchCreateRequest{customer_ids}` (analista+admin) | `BatchCreateResponse{batch_id,status,total_items}` | 202 / 400 `EMPTY_BATCH` / 401 / 403 / 409 `NO_MODEL_AVAILABLE` / 422 | RF7, RF8 |
| GET | `/api/v1/predictions/batches/{batch_id}` | — (analista+admin) | `BatchStatusResponse` | 200 / 401 / 403 / 404 `BATCH_NOT_FOUND` | RF9 |
| GET | `/api/v1/predictions/batches/{batch_id}/results` | query `page`,`per_page` (analista+admin) | `PaginatedResults{items,page,per_page,total}` | 200 / 401 / 403 / 404 `BATCH_NOT_FOUND` / 409 `BATCH_NOT_READY` | RF9, RF10, RF11 |
| GET | `/api/v1/predictions/batches` | query `page`,`per_page` (analista+admin) | `PaginatedResults` de `BatchStatusResponse` | 200 / 401 / 403 | RF13 |
| GET | `/health` | — | `{"status":"ok"}` | 200 | infra (CLAUDE.md §4.1) |

Notas de contrato:
- **202 Accepted** para operaciones encoladas (`training/jobs`, `predictions/batches`):
  semánticamente correcto, el recurso aún no tiene resultado (RF5, RF8).
- `GET .../results` devuelve **409 `BATCH_NOT_READY`** si el lote no está `completed`,
  para distinguir "no existe" de "aún procesando" (CA8).
- `/predictions/batches` (historial): los admin ven todos los lotes; los analistas, los
  suyos. La autorización fina se resuelve en el service según el rol (RF13, RF15).
- Validación de `batch_id` vía dependency `valid_batch_id` que también chequea propiedad
  (`BATCH_NOT_OWNED` → 403 si un analista pide un lote ajeno) — patrón dependency-chaining
  (skill `fastapi-expert` §4).
- `per_page` con default 50 y tope (p.ej. `le=200`) para acotar el costo en lotes grandes.

---

## 5. Dependencias FastAPI

Aliases `Annotated` (skill `fastapi-expert` §4):

```
DB              = Annotated[AsyncSession, Depends(get_db)]
CurrentUser     = Annotated[User, Depends(get_current_user)]   # valida JWT, 401 si inválido
AdminUser       = Annotated[User, Depends(require_admin)]      # 403 si rol != admin
AuthedUser      = Annotated[User, Depends(require_analyst_or_admin)]
ValidBatch      = Annotated[PredictionBatch, Depends(valid_batch_id)]  # 404 si no existe, 403 si no es dueño
```

- `get_current_user`: extrae token del header `Authorization: Bearer`, lo valida con
  `python-jose`, carga el `User` por `sub`; 401 si falla (RF14, CA13).
- `require_admin` / `require_analyst_or_admin`: dependencias que reciben `CurrentUser` y
  validan `role`; 403 con `FORBIDDEN` si no corresponde (RF15, RF16, CA14). RBAC declarativo:
  cada router fija su dependency de rol.
- `valid_batch_id`: dependency de validación con DB (404/403) reusada por los 2 endpoints
  de detalle de lote (dependency chaining).
- El service es dueño de la transacción; las dependencias no hacen commit (skill
  `database-patterns` §5).

---

## 6. Manejo de errores

Excepciones de dominio tipadas heredando de `AppError(message, code, status_code)` con
handler global en `main.py` que serializa a `{"code","message"}` (skill `fastapi-expert` §7,
`api-design-principles`).

| Excepción de dominio | code | status_code | Cuándo | RF |
| --- | --- | --- | --- | --- |
| `NotAuthenticated` | `NOT_AUTHENTICATED` | 401 | Sin token o token inválido/expirado | RF14, CA13 |
| `InvalidCredentials` | `INVALID_CREDENTIALS` | 401 | Email/password incorrectos en login | RF14 |
| `InsufficientRole` | `FORBIDDEN` | 403 | Rol no autorizado para la operación | RF16, CA14 |
| `EmptyFile` | `EMPTY_FILE` | 400 | CSV sin filas de datos | RF2 |
| `MissingColumns` | `MISSING_COLUMNS` | 400 | Faltan columnas obligatorias (§9) | RF2, CA2 |
| `InvalidFile` | `INVALID_FILE` | 400 | No es CSV / no parseable / encoding inválido | RF2, CA2 |
| `NoDataToTrain` | `NO_DATA_TO_TRAIN` | 409 | Se pide entrenar sin perfiles cargados | RF5 |
| `TrainingJobNotFound` | `TRAINING_JOB_NOT_FOUND` | 404 | job_id inexistente | RF6 |
| `NoModelAvailable` | `NO_MODEL_AVAILABLE` | 409 | Se envía lote sin modelo activo | RF7, CA7 |
| `EmptyBatch` | `EMPTY_BATCH` | 400 | `customer_ids` vacío | RF8 |
| `BatchNotFound` | `BATCH_NOT_FOUND` | 404 | batch_id inexistente | RF9 |
| `BatchNotOwned` | `BATCH_NOT_OWNED` | 403 | Analista consulta lote ajeno | RF13, RF15 |
| `BatchNotReady` | `BATCH_NOT_READY` | 409 | Se piden resultados de un lote no `completed` | RF9 |

> RF2/CA2 ("rechaza completamente y no modifica datos existentes") vs RF3/CA3 ("incorpora
> filas válidas, descarta inválidas"): el plan distingue **fallo estructural** (faltan
> columnas / archivo ilegible → rechazo total, excepción 400, transacción no se abre) de
> **fallos por fila** (algunas filas con valores inválidos → se aceptan las válidas, se
> reportan las inválidas en `row_errors`, en una sola transacción). Esta es la lectura
> coherente de ambos requisitos; queda documentada como decisión (§9).
>
> Los `IntegrityError` de PostgreSQL se traducen a excepción de dominio en el service; el
> router nunca ve excepciones de SQLAlchemy (skill `database-patterns` §5). Las tareas
> Celery capturan excepciones y persisten `status=failed` + `error_message` en el job/lote
> (RF6, RF9) en vez de propagar al cliente, que ya recibió su 202.

---

## 7. Componente ML (dominio `ml`)

### 7.1 Modelo y explicabilidad

- **Modelo: LightGBM** (`LGBMClassifier`). Elegido sobre XGBoost porque para datos
  tabulares con categóricas y este volumen (~1,3M filas de entrenamiento, lotes de 10 000)
  LightGBM entrena más rápido (histogram-based, crecimiento leaf-wise), maneja categóricas
  nativamente (`categorical_feature`) y tiene menor latencia de inferencia por lote — clave
  para el SLA < 5 min (RF12). Es el orden recomendado por la skill `data-science-expert`
  (LightGBM → XGBoost). Salida `predict_proba` da directamente la probabilidad de mora (RF10b).
- **Explicabilidad: SHAP TreeExplainer (TreeSHAP)**. Exacto y rápido para modelos de árbol;
  vectorizado sobre toda la matriz del lote en vez de fila a fila. Por cada cliente se toman
  los top-N (≥5, métrica de éxito spec §8; ≥3 obligatorio CA9) por `|shap_value|`, con
  `direction` = signo (positivo → `increases_risk`, negativo → `decreases_risk`). Cumple
  RF10c y CA9. Skill `data-science-expert`: SHAP para tabular.
- **Métrica de negocio sobre métrica de modelo**: dataset desbalanceado (mora suele ser
  clase minoritaria) → métrica primaria **PR-AUC** + F1, no accuracy; `class_weight`/
  `scale_pos_weight` en LightGBM (skill `data-science-expert`, clases desbalanceadas). Las
  métricas del hold-out se guardan en `ml_model.metrics`.

### 7.2 Pipeline de preprocesamiento (reproducible)

Contrato (`ml/pipeline.py`), sin cuerpo real:
- **Categóricas** (`city`, `contract_type`, `last_contact_channel`, `consumption_trend`) →
  codificación por categoría nativa de LightGBM (`pandas.Categorical`) o `OrdinalEncoder`
  con `handle_unknown="use_encoded_value"` para no fallar ante categorías nuevas en
  predicción. `stratum` se trata como ordinal entero.
- **Numéricas** → LightGBM no requiere escalado (modelo de árbol); no se normaliza. Sí se
  imputa por categoría/valor centinela si hubiera nulos (no debería: §9 exige completitud).
- **`had_service_cut`** → entero 0/1.
- **`feature_schema`** (orden de columnas + categorías vistas en entrenamiento) se persiste
  en `ml_model.feature_schema` y se reaplica idéntico en inferencia → predicciones
  reproducibles, sin train/serve skew. Fijar `random_state` (skill `data-science-expert`,
  "fix all seeds").

### 7.3 Serialización y carga

- El artefacto entrenado (modelo LightGBM + explainer/metadatos del pipeline) se serializa
  con **joblib** en `MODEL_STORAGE_DIR/<version>.joblib`. Se registra la ruta en
  `ml_model.artifact_path` y la metadata en BD.
- `ml/registry.py` resuelve el modelo `active` consultando `ml_model`; `ml/storage.py`
  carga el joblib. El worker mantiene el modelo en memoria del proceso para reusarlo entre
  tareas (evita recargar el joblib por lote).

### 7.4 Rendimiento para el SLA (RF12, CA12)

- **Batch predict vectorizado**: una sola llamada `predict_proba` sobre el DataFrame del
  lote (10 000 filas) en vez de fila a fila; TreeSHAP también vectorizado sobre la matriz.
  Una matriz de 10 000 × 14 features es trivial para LightGBM/TreeSHAP (segundos).
- **Lookup masivo** de perfiles: un único `SELECT ... WHERE customer_id IN (...)`
  (o `unnest`) por lote, no N queries.
- **Escritura masiva** de `batch_item` con `bulk_insert` en una transacción.
- **Paralelismo entre lotes**: lo da Celery con N workers/procesos; dentro de un lote, la
  vectorización ya satura el cómputo. El cuello de botella esperado es I/O de DB, no el ML.

---

## 8. Autenticación y RBAC

- **JWT** firmado con `python-jose[cryptography]` (HS256 por defecto, secreto por env).
  `passlib[bcrypt]` para hash de contraseñas. Elegimos `python-jose` por su integración
  idiomática con el flujo OAuth2 password de FastAPI; alternativa `PyJWT` queda descartada
  por menor ergonomía con `OAuth2PasswordBearer` (trade-off menor).
- **Access token de vida corta** (`JWT_EXP_MINUTES`, default 60). **Sin refresh token en
  v1**: la spec no pide sesiones largas; el solicitante reautentica al expirar. Mantener el
  esquema simple reduce superficie de ataque. (Trade-off: UX de re-login; aceptable para un
  servicio B2B interno consumido por sistemas, no por humanos en sesión larga.)
- **RBAC** vía dependencias `Annotated` por rol (§5). El claim `role` viaja en el JWT; las
  dependencias `require_admin`/`require_analyst_or_admin` lo validan. Rol como Enum
  (`admin`,`analyst`) con CheckConstraint en `user.role`.
- **Logout**: en v1 es stateless (el cliente descarta el token); el endpoint existe por
  contrato/simetría y devuelve 204. (Sin blacklist de tokens en v1; documentado como
  limitación.)
- Seed inicial de un usuario admin vía script de bootstrap / variables de entorno
  (`BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`), idempotente, parte del release.

---

## 9. Decisiones y trade-offs

- **Decisión: Celery + Redis para el trabajo async.** — **Por qué:** entrenamiento y
  scoring con SHAP son **CPU-intensivos** y largos; `BackgroundTasks` de FastAPI corre en
  el mismo proceso uvicorn, bloquearía el event loop / la imagen (1 proceso por contenedor,
  CLAUDE.md §4.1) y no sobrevive a un reinicio ni escala a 10 000 ítems en SLA. Necesitamos
  un **worker real, separado, con reintentos y persistencia de cola** (RF5, RF8, RF12).
  Celery es maduro y con result-backend; Redis sirve de broker y backend. — **Alternativa
  descartada:** `BackgroundTasks` (no soporta el volumen/SLA, explícito en el brief). ARQ
  (async-native, más liviano) es una alternativa válida; se elige Celery por madurez del
  ecosistema y soporte de tareas síncronas CPU-bound, que es justo nuestro caso.
- **Decisión: LightGBM sobre XGBoost.** — **Por qué:** entrenamiento más rápido en este
  volumen, soporte nativo de categóricas, menor latencia de inferencia por lote (clave para
  el SLA), orden recomendado por la skill. — **Alternativa descartada:** XGBoost (rendimiento
  comparable en calidad, pero algo más lento en entrenamiento y sin categóricas nativas tan
  cómodas); queda como fallback si LightGBM diera problemas de calibración.
- **Decisión: versionado de modelos con un único `active` + histórico `archived`.** —
  **Por qué:** RF7 exige siempre ≥1 modelo listo; el índice parcial garantiza un solo
  activo. Cada entrenamiento crea una fila nueva y archiva el anterior en la misma
  transacción → rollback trivial reactivando una versión previa. **Retención:** se conservan
  las últimas N versiones de artefacto en disco (configurable, p.ej. N=5); las más viejas se
  archivan en BD pero su `.joblib` puede purgarse. Los lotes guardan `model_id` (FK
  `RESTRICT`) para trazar con qué versión se predijeron (RF10d, auditoría RF13).
- **Decisión: clientes sin historial no fallan el lote.** — **Por qué:** RF11/CA10. El
  worker resuelve qué `customer_id` tienen `customer_profile`; los que no, generan un
  `batch_item` con `status="no_history"` sin recomendación ni probabilidad. `customer_id` en
  `batch_item` no es FK justamente para permitirlo. El lote completa igual (métrica de éxito
  >99% para los que sí tienen historial, spec §8).
- **Decisión: validación de carga en dos niveles.** — **Por qué:** reconciliar RF2/CA2
  (rechazo total ante fallo estructural) con RF3/CA3 (aceptar válidas, descartar inválidas
  por fila). Estructural (columnas/parseo) → 400 sin tocar datos; por fila → upsert de las
  válidas + reporte de inválidas. — **Alternativa descartada:** rechazar todo ante cualquier
  fila inválida (contradice CA3).
- **Decisión: paginación offset (`page`/`per_page`) para resultados de lote.** — **Por qué:**
  es el patrón mandado por el template (skill `fastapi-expert` §8 / `api-design-principles`),
  el índice compuesto `(batch_id, id)` lo hace eficiente y los lotes (≤ decenas de miles)
  no justifican keyset. — **Alternativa descartada:** keyset/cursor (mejor para scroll
  infinito masivo, innecesario aquí; mayor complejidad de contrato).
- **Decisión: `model_id` y `celery_task_id` nullable hasta que el worker arranca.** —
  **Por qué:** el lote se crea en `pending` antes de saber qué modelo se usará y antes de
  encolar; el worker los fija. Mantiene la creación del lote en una transacción simple.

---

## 10. Dependencias nuevas (uv add — NO ejecutar en esta fase)

Runtime:
```
uv add fastapi "uvicorn[standard]" "sqlalchemy[asyncio]" asyncpg alembic pydantic-settings \
       "python-jose[cryptography]" "passlib[bcrypt]" python-multipart \
       lightgbm shap pandas numpy joblib scikit-learn \
       "celery[redis]" redis
```
- `python-multipart` — necesario para `POST /data/uploads` (multipart/form-data).
- `scikit-learn` — utilidades de preprocesamiento/encoders y split del hold-out.
- `pandas`/`numpy` — matriz de features para LightGBM/SHAP.

Dev:
```
uv add --dev pytest pytest-asyncio httpx ruff
```
- `httpx` — cliente ASGI para tests de endpoints (skill `fastapi-expert` §12).
- Tests de DB contra PostgreSQL real vía `compose.yaml` (skill `database-patterns` §7), no SQLite.

---

## 11. Despliegue y configuración (Docker)

La app se despliega en Docker (CLAUDE.md §4.1): toda config por env vars, nada de rutas
locales ni logs a archivo. El nuevo proceso **Celery worker** es un servicio aparte que
reusa la misma imagen con otro comando.

### 11.1 Variables de entorno nuevas (→ `.env.example`, sin valores reales)

| Variable | Propósito | Default sugerido |
| --- | --- | --- |
| `DATABASE_URL` | Conexión PostgreSQL async (`postgresql+asyncpg://...`) | — |
| `REDIS_URL` | Broker + result backend de Celery (`redis://redis:6379/0`) | — |
| `JWT_SECRET` | Secreto de firma JWT | — |
| `JWT_ALG` | Algoritmo JWT | `HS256` |
| `JWT_EXP_MINUTES` | Vida del access token | `60` |
| `MODEL_STORAGE_DIR` | Directorio del artefacto joblib (volumen montado, compartido API↔worker) | `/data/models` |
| `MODEL_RETENTION_COUNT` | Nº de versiones de artefacto a conservar en disco | `5` |
| `BOOTSTRAP_ADMIN_EMAIL` | Seed del admin inicial | — |
| `BOOTSTRAP_ADMIN_PASSWORD` | Seed del admin inicial | — |

> `MODEL_STORAGE_DIR` debe ser un **volumen compartido** entre el contenedor API y el del
> worker (ambos leen/escriben el joblib). Es config por env, no ruta hardcodeada.

### 11.2 Servicios de apoyo (→ `compose.yaml`)

- **`db`** (PostgreSQL): con `healthcheck` (`pg_isready`) y volumen de datos.
- **`redis`**: broker/backend Celery, con `healthcheck` (`redis-cli ping`).
- **`api`**: imagen actual, `uvicorn src.main:app`, depende de `db`+`redis` healthy.
- **`worker`**: misma imagen, comando `celery -A src.celery_app worker`, depende de
  `db`+`redis` healthy, monta el mismo volumen `MODEL_STORAGE_DIR`.
- Volumen nombrado para `MODEL_STORAGE_DIR` montado en `api` y `worker`.

### 11.3 Migraciones en el despliegue

`uv run alembic upgrade head` como **paso de release previo al arranque** (job/comando
init), nunca en el `lifespan` — con réplicas el lifespan provoca carreras (skill
`database-patterns` §6). El seed del admin (idempotente) corre tras las migraciones.

### 11.4 Impacto en `Dockerfile`

- LightGBM trae binarios; verificar que la imagen base (slim) tenga `libgomp1` (OpenMP)
  disponible — posible `apt-get install libgomp1` en la etapa final. Único cambio de
  sistema esperado.
- El resto (multi-stage uv, no-root, puerto 8000) ya está cubierto por el `Dockerfile`
  existente; el worker reusa la imagen con `command` distinto en compose.
- Logs a stdout/stderr tanto en API como en worker (CLAUDE.md §4.1); el `/health` ya existe.

---

## 12. Hallazgos del dataset real (`data/gdc_customer_billing_sample.csv`)

Análisis de la muestra de 1 200 registros. El implementador debe tener esto presente
al escribir el pipeline de preprocesamiento y los tests.

| Hallazgo | Detalle | Acción requerida |
|---|---|---|
| **Desbalance de clases** | 88 % no-mora (1 056) / 12 % mora (144) | Usar `class_weight='balanced'` en LightGBM. Métrica primaria: **PR-AUC**, no accuracy ni ROC-AUC. |
| **Nulos en `avg_monthly_consumption_m3`** | 91/1 200 filas (7,6 %) | Imputar con mediana por `city` o mediana global en el pipeline. No rechazar la fila. |
| **Nulos en `consumption_trend`** | 84 filas vacías (`''`) | Unificar `''` → `'unknown'` en normalización antes de encoding. Ya existe la categoría `unknown` (183 ocurrencias). |
| **Ciudad con capitalización inconsistente** | `'barranquilla'`, `'BARRANQUILLA'`, `'Barranquilla'`, `'Soledad '` (trailing space) | Normalizar con `.strip().lower()` en la ingesta (paso previo a validación). No rechazar filas por esto. |
| **`days_overdue_last_invoice` negativos** | Mínimo −7 (pago anticipado) | Valor de negocio válido. El validador **no** debe rechazarlo; no poner `≥ 0` como constraint. |
| **`total_debt_cop` negativos** | Mínimo −79 861 (saldo a favor del cliente) | Valor de negocio válido. Misma regla: no rechazar. |
| **Ciudades del dataset** | Barranquilla, Soledad, Malambo, Baranoa, Sabanalarga (Costa Caribe colombiana) | El `OrdinalEncoder` con `handle_unknown="use_encoded_value"` cubre ciudades nuevas en producción. |

**Consecuencia directa sobre el pipeline** (§7.2 del plan):

- El paso de normalización de strings (lowercase + strip) se ejecuta **antes** de la
  validación de columnas, para no rechazar filas que solo tienen capitalización variable.
- El pipeline debe imputar nulos (no asumir completitud); actualizar §7.2 con estrategia:
  mediana para `avg_monthly_consumption_m3`, `'unknown'` para `consumption_trend`.
- El `feature_schema` persiste las categorías normalizadas (post-strip/lower) vistas en
  entrenamiento, no las originales del CSV.

---

## 12. Riesgos / desconocidos técnicos

- **Calidad/calibración del modelo**: la spec fija el SLA de tiempo y la presencia de
  explicabilidad, pero no un umbral de calidad (ROC/PR-AUC). El umbral de decisión
  `approve/reject` (default `prob >= 0.5`) debería ser configurable y validado por negocio;
  se deja como parámetro del entrenamiento. **No es bloqueante para el plan.**
- **Tiempo de entrenamiento con ~1,3M filas**: LightGBM lo maneja, pero la duración real y
  el consumo de memoria del worker deben medirse; puede requerir dimensionar el contenedor
  del worker. El SLA formal (RF12) aplica a **predicción**, no a entrenamiento (RF5/RF6 solo
  piden async + estado).
- **Concurrencia de entrenamiento vs. predicción**: si un lote se procesa mientras se
  publica un modelo nuevo, el `model_id` del lote ya quedó fijado al activo del momento; no
  hay inconsistencia. Conviene impedir dos entrenamientos simultáneos (lock por estado del
  job) — detalle de implementación.
- **Tamaño de `customer_ids` en el request del lote**: para lotes muy grandes (>10 000) el
  body JSON crece; el SLA solo cubre hasta 10 000 (spec §7). Sin tope duro, pero conviene un
  límite de validación configurable para proteger memoria.
- **Memoria del worker con el modelo cargado**: mantener el modelo en memoria entre tareas
  acelera, pero hay que invalidar la caché cuando se publica una versión nueva (el worker
  relee `ml_model.active` por lote o vía señal).

---

## 13. Trazabilidad spec → plan

| RF | Cubierto por |
| --- | --- |
| RF1 | `POST /data/uploads`, `data.service` |
| RF2 | Validación estructural en `data.service` → `MissingColumns`/`InvalidFile`/`EmptyFile` (CA2) |
| RF3 | `UploadSummaryResponse{accepted,rejected,row_errors}` (CA3) |
| RF4 | upsert `ON CONFLICT (customer_id)` en `customer_profile` (CA4) |
| RF5 | `POST /training/jobs` + tarea Celery `train_model` (CA5) |
| RF6 | `GET /training/jobs/{id}` + estados de `training_job` (CA6) |
| RF7 | `ml_model` con índice parcial de único activo + `NoModelAvailable` (CA7) |
| RF8 | `POST /predictions/batches` (202) + Celery `score_batch`, `EmptyBatch` |
| RF9 | `GET .../{id}` y `.../{id}/results` + estados de `prediction_batch` (CA8) |
| RF10 | `batch_item` (recommendation, default_probability, shap_contributions, predicted_at, model_id) (CA9) |
| RF11 | `batch_item.status="no_history"`, `customer_id` sin FK (CA10) |
| RF12 | Celery worker + batch predict vectorizado + índice `(batch_id,id)` + SLA<5min (CA12) |
| RF13 | Persistencia permanente, `GET /predictions/batches`, `ondelete=RESTRICT` en usuarios/modelos (CA11) |
| RF14 | JWT obligatorio, `NotAuthenticated` (CA13) |
| RF15 | Enum `role` + dependencias `require_admin`/`require_analyst_or_admin` (CA14) |
| RF16 | `InsufficientRole`/`FORBIDDEN` 403 (CA14) |

**Huecos detectados en la spec** (no bloquean el plan; documentar si negocio quiere fijarlos):
- La spec contiene un bloque §7 antiguo de `[NECESITA ACLARACION]` que **ya está resuelto**
  por las entradas `[RESUELTO]` y por §9; conviene limpiarlo en una pasada de `/specify`,
  pero no afecta el diseño.
- No se especifica **umbral de decisión** ni **métrica mínima de calidad** del modelo
  (riesgo §12). Es decisión de negocio; el plan lo deja parametrizable. Si negocio quiere
  fijarlo como requisito observable, volver a fase 1.
- No se especifica **autorización del historial** (¿un analista ve solo sus lotes o todos?).
  El plan asume: admin = todos, analista = los suyos. Si el negocio difiere, ajustar en
  `/specify` (afecta RF13/RF15).

---

> **Siguiente fase:** `/tasks` — descomponer este plan en tareas atómicas y ordenadas
> (infra DB/migraciones → auth → data/customers → ml/training → predictions → despliegue).
