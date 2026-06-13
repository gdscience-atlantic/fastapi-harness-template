# Tareas — Predicción de riesgo de mora de clientes

> Fase 3 (Tareas). Atómicas, ordenadas por dependencia, testeables. `[P]` = paralelizable.
> Cada tarea se cierra con la Definition of Done (`CLAUDE.md` §5).

- **ID:** 001-customer-default-prediction — ver `plan.md`

## Convenciones
- `T001`, `T002`, ... orden de ejecución.
- `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable con la anterior.
- `- Plane: NICOL-N` — identificador del work item espejo en Plane (lo rellena
  `task-breakdown`; ver `CLAUDE.md` §3.1). `NICOL-?` mientras no se haya creado.

---

## Bloque 1 — Infraestructura y dependencias

### T001 — Instalar dependencias de runtime y dev ✓
- **Estado:** `[x]`
- **Depende de:** ninguna
- **Archivos afectados:** `pyproject.toml`, `uv.lock`
- **Criterio de aceptación:** Ejecutar los siguientes comandos sin error:
  ```
  uv add fastapi "uvicorn[standard]" "sqlalchemy[asyncio]" asyncpg alembic pydantic-settings \
         "python-jose[cryptography]" "passlib[bcrypt]" python-multipart \
         lightgbm shap pandas numpy joblib scikit-learn "celery[redis]" redis
  uv add --dev pytest pytest-asyncio httpx ruff
  uv sync
  ```
  Luego `python -c "import lightgbm, shap, celery, fastapi, sqlalchemy"` sale con código 0.
- **Ref:** plan §10
- **Plane:** NICOL-? (error 403 al crear work item; pendiente de reflejar)

---

### T002 — Actualizar `.env.example`, `compose.yaml` y `Dockerfile` ✓
- **Estado:** `[x]`
- **Depende de:** T001
- **Archivos afectados:** `.env.example`, `compose.yaml`, `Dockerfile`
- **Criterio de aceptación:**
  - `.env.example` contiene todas las variables del plan §11.1: `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `JWT_ALG`, `JWT_EXP_MINUTES`, `MODEL_STORAGE_DIR`, `MODEL_RETENTION_COUNT`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`. Ninguna tiene valores reales.
  - `compose.yaml` define los servicios `db` (PostgreSQL con `healthcheck: pg_isready`), `redis` (con `healthcheck: redis-cli ping`), `api` (comando `uvicorn src.main:app`, depende de `db`+`redis` healthy) y `worker` (comando `celery -A src.celery_app worker`, depende de `db`+`redis` healthy). Ambos `api` y `worker` montan el mismo volumen nombrado para `MODEL_STORAGE_DIR`.
  - `Dockerfile` multi-stage con `apt-get install libgomp1` en la etapa final (requerido por LightGBM). La app corre como usuario no-root en puerto 8000.
  - `docker compose config` (o `docker compose up --dry-run`) sale con código 0 (sin arrancar).
- **Ref:** plan §11.1, §11.2, §11.4; CLAUDE.md §4.1

  **Plane:** NICOL-8

---

## Bloque 2 — Configuración base y esqueleto de la app

### T003 — Crear `src/config.py`, `src/database.py` y `src/exceptions.py` ✓
- **Estado:** `[x]`
- **Depende de:** T001
- **[P]** (paralelo con T002)
- **Archivos afectados:**
  - `src/config.py`
  - `src/database.py`
  - `src/exceptions.py`
  - `src/models.py`
- **Criterio de aceptación:**
  - `src/config.py` expone `Settings` (pydantic-settings `BaseSettings`) con todos los campos del plan §11.1 (`DATABASE_URL`, `REDIS_URL`, `JWT_SECRET`, `JWT_ALG`, `JWT_EXP_MINUTES`, `MODEL_STORAGE_DIR`, `MODEL_RETENTION_COUNT`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`).
  - `src/database.py` exporta `Base` con `NAMING_CONVENTION` (skill database-patterns §1), `get_db` (dependency de FastAPI que hace yield) y las funciones de ciclo de vida `create_engine`/`init_db`/`close_db`. El engine y la sessionmaker NO se crean a nivel de módulo: se inicializan en el lifespan (CLAUDE.md §4.1) para que importar `Base` no requiera configuración ni abra conexiones. No usa `create_all`.
  - `src/models.py` define `TimestampMixin` con `created_at` y `updated_at` (server_default + onupdate).
  - `src/exceptions.py` define `AppError(message, code, status_code)` base.
  - `python -c "from src.config import Settings; from src.database import Base"` sale con código 0.
- **Ref:** plan §2.1, §6; CLAUDE.md §4.1

  **Plane:** NICOL-9

---

### T004 — Crear `src/celery_app.py` y `src/main.py` con lifespan y health ✓
- **Estado:** `[x]`
- **Depende de:** T003
- **Archivos afectados:**
  - `src/celery_app.py`
  - `src/main.py`
- **Criterio de aceptación:**
  - `src/celery_app.py` crea la instancia Celery configurada con broker=`REDIS_URL`, result backend=`REDIS_URL`, serializer JSON, soft/hard time limits razonables.
  - `src/main.py` incluye: lifespan que abre/cierra engine DB y cliente Redis (graceful shutdown); handler global de `AppError` → `{"code","message"}`; `GET /health` responde `200 {"status":"ok"}` sin consultar dependencias externas; prefijo `/api/v1` reservado (los routers de dominio se enchufan aquí en tareas siguientes).
  - `uv run uvicorn src.main:app --host 0.0.0.0 --port 8000` arranca sin error; `curl http://localhost:8000/health` responde `{"status":"ok"}`.
- **Ref:** plan §2.1, §6; CLAUDE.md §4.1

  **Plane:** NICOL-10

---

## Bloque 3 — Base de datos: modelos ORM y migración Alembic

### T005 — Modelos ORM: `user`, `customer_profile` ✓
- **Estado:** `[x]`
- **Depende de:** T003
- **[P]**
- **Archivos afectados:**
  - `src/auth/models.py`
  - `src/customers/models.py`
  - `src/customers/constants.py`
- **Criterio de aceptación:**
  - `src/auth/models.py` define `User` con campos exactos del plan §3.1: `id` (PK int), `email` (String 255, unique, index), `hashed_password` (String 255), `role` (String con `CheckConstraint` in `('admin','analyst')`), `is_active` (bool, default True), `TimestampMixin`.
  - `src/customers/models.py` define `CustomerProfile` con `customer_id` como PK String(64) y todos los campos del plan §3.1 incluyendo `defaulted_next_month` (nullable bool). Los constraints de negocio están presentes: `stratum` 1-6, `last_3_invoices_paid` 0-3, `months_as_customer >= 0`, `avg_monthly_consumption_m3 >= 0`, `pqr_last_6months >= 0`, `num_payment_agreements >= 0`. Nota: `days_overdue_last_invoice` y `total_debt_cop` NO tienen constraint `>= 0` (valores negativos son válidos — plan §12).
  - `src/customers/constants.py` define `FEATURE_COLUMNS` (lista de las 14 features del modelo, sin `defaulted_next_month`) y los enumerados categóricos necesarios.
  - `python -c "from src.auth.models import User; from src.customers.models import CustomerProfile"` sale con código 0.
- **Ref:** plan §3.1, §3.2, §12 (hallazgos del dataset)

  **Plane:** NICOL-11

---

### T006 — Modelos ORM: `ml_model`, `training_job`, `prediction_batch`, `batch_item` ✓
- **Estado:** `[x]`
- **Depende de:** T005
- **Archivos afectados:**
  - `src/ml/schemas.py`
  - `src/training/models.py`
  - `src/training/constants.py`
  - `src/predictions/models.py`
  - `src/predictions/constants.py`
- **Criterio de aceptación:**
  - `src/training/models.py` define `TrainingJob` y `MlModel` con los campos del plan §3.1, incluyendo FKs con `ondelete` explícito e índices. `MlModel` incluye `metrics` (JSONB), `feature_schema` (JSONB not null), el índice parcial `uq_ml_model_one_active` (`WHERE status='active'`) que garantiza unicidad del modelo activo en PostgreSQL.
  - `src/predictions/models.py` define `PredictionBatch` y `BatchItem`. `BatchItem.customer_id` es String(64) con `index=True` pero **sin FK** (RF11). `BatchItem.shap_contributions` es JSONB nullable. `BatchItem.default_probability` es Numeric(6,5) nullable con `CheckConstraint 0..1`.
  - `src/training/constants.py` define `JobStatus` enum (`pending`, `processing`, `completed`, `failed`).
  - `src/predictions/constants.py` define `BatchStatus`, `Recommendation` y `ItemStatus` enums con los valores del plan §3.1.
  - Todas las relaciones tienen `back_populates` y `lazy="raise"`.
  - `python -c "from src.training.models import TrainingJob, MlModel; from src.predictions.models import PredictionBatch, BatchItem"` sale con código 0.
- **Ref:** plan §3.1, §3.2, §3.3; RF7, RF11, RF13

  **Plane:** NICOL-12

---

### T007 — Migración Alembic inicial ✓
- **Estado:** `[x]`
- **Depende de:** T005, T006
- **Archivos afectados:**
  - `alembic.ini`
  - `alembic/env.py`
  - `alembic/versions/2026_06_12_initial_schema.py`
- **Criterio de aceptación:**
  - `alembic/env.py` importa `Base` desde `src.database` y usa `DATABASE_URL` de settings; configurado para async.
  - La migración crea las 6 tablas en orden de dependencias (sin FK forward): `user`, `customer_profile`, `ml_model`, `training_job`, `prediction_batch`, `batch_item`. Incluye todos los `CheckConstraint`, FKs, índices ordinarios e índice parcial `uq_ml_model_one_active`.
  - La función `downgrade()` hace `DROP TABLE` en orden inverso.
  - Con PostgreSQL corriendo (via `compose.yaml`): `uv run alembic upgrade head` sale con código 0 y las 6 tablas existen. `uv run alembic downgrade base` también sale con código 0 y las tablas desaparecen.
- **Ref:** plan §3.4, §11.3; skill database-patterns §6

  **Plane:** NICOL-13

---

## Bloque 4 — Autenticación (dominio `auth`)

### T008 — Schemas, seguridad y servicio de auth ✓
- **Estado:** `[x]`
- **Depende de:** T005
- **[P]** (paralelo con T007)
- **Archivos afectados:**
  - `src/auth/schemas.py`
  - `src/auth/security.py`
  - `src/auth/config.py`
  - `src/auth/constants.py`
  - `src/auth/exceptions.py`
  - `src/auth/service.py`
- **Criterio de aceptación:**
  - `src/auth/schemas.py` define `LoginRequest{email: str, password: str}` y `TokenResponse{access_token: str, token_type: str}`.
  - `src/auth/security.py` implementa `hash_password(plain: str) -> str` con `passlib[bcrypt]` y `verify_password(plain, hashed) -> bool`; `create_access_token(data: dict) -> str` y `decode_token(token: str) -> dict` con `python-jose` (HS256). El secreto y expiración vienen de settings.
  - `src/auth/constants.py` define `Role` enum (`admin`, `analyst`) y los `code` de error.
  - `src/auth/exceptions.py` define `InvalidCredentials`, `NotAuthenticated`, `InsufficientRole` heredando de `AppError`.
  - `src/auth/service.py` implementa `authenticate_user(db, email, password) -> User | None` (consulta por email, verifica hash) e `issue_token(user: User) -> TokenResponse` (crea JWT con `sub=user.id`, `role=user.role`).
  - Test unitario: `verify_password(hash_password("secret"), "secret")` retorna `True`; `decode_token(create_access_token({"sub":"1"}))["sub"] == "1"`.
- **Ref:** plan §8, RF14; spec RF14-RF16

  **Plane:** NICOL-14

---

### T009 — Dependencies RBAC y router de auth ✓
- **Estado:** `[x]`
- **Depende de:** T008
- **Archivos afectados:**
  - `src/auth/dependencies.py`
  - `src/auth/router.py`
  - `src/main.py` (enchufar router `/api/v1/auth`)
- **Criterio de aceptación:**
  - `src/auth/dependencies.py` exporta `get_current_user` (extrae Bearer token, decodifica JWT, carga `User` por `sub`, lanza `NotAuthenticated` si falla), `require_admin` (lanza `InsufficientRole` si `role != admin`) y `require_analyst_or_admin` (acepta ambos roles). Todos como dependencias `Annotated`.
  - `src/auth/router.py` implementa `POST /auth/login` → llama `service.authenticate_user` → 200 `TokenResponse` o 401 `INVALID_CREDENTIALS`; `POST /auth/logout` → 204 (stateless en v1).
  - Integrado en `src/main.py` bajo `/api/v1/auth`.
  - Con servidor corriendo y usuario admin en DB: `POST /api/v1/auth/login` con credenciales válidas retorna `access_token`. `POST /api/v1/auth/login` con contraseña incorrecta retorna 401.
  - `GET /api/v1/data/status` sin token retorna 401 (usando `get_current_user`).
- **Ref:** plan §4, §5, §8; RF14, RF15, RF16; spec CA13, CA14

  **Plane:** NICOL-15

---

### T010 — Script bootstrap de usuario admin ✓
- **Estado:** `[x]`
- **Depende de:** T009
- **Archivos afectados:**
  - `scripts/bootstrap_admin.py`
- **Criterio de aceptación:**
  - `uv run python scripts/bootstrap_admin.py` lee `BOOTSTRAP_ADMIN_EMAIL` y `BOOTSTRAP_ADMIN_PASSWORD` del entorno, crea el usuario admin en DB si no existe (idempotente: si ya existe, no falla ni crea duplicado), e imprime confirmación.
  - Ejecutado dos veces seguidas con las mismas variables: la segunda ejecución sale con código 0 y no crea duplicados (verificable con `SELECT COUNT(*) FROM "user"` = 1).
- **Ref:** plan §8, §11.3; CLAUDE.md §4.1

  **Plane:** NICOL-16

---

## Bloque 5 — Datos y clientes (dominios `data` + `customers`)

### T011 — Servicio de clientes: upsert y lectura masiva ✓
- **Estado:** `[x]`
- **Depende de:** T005
- **[P]** (paralelo con T008-T010)
- **Archivos afectados:**
  - `src/customers/schemas.py`
  - `src/customers/service.py`
- **Criterio de aceptación:**
  - `src/customers/schemas.py` define `CustomerProfileRead` (con `model_config = ConfigDict(from_attributes=True)`) y `CustomerFeatures` DTO interno con las 14 features del modelo (sin `defaulted_next_month`).
  - `src/customers/service.py` implementa:
    - `upsert_profiles(db, records: list[dict]) -> int`: usa `INSERT ... ON CONFLICT (customer_id) DO UPDATE` de PostgreSQL (SQLAlchemy `insert().on_conflict_do_update()`), devuelve número de filas upserted.
    - `get_profiles_by_ids(db, ids: list[str]) -> dict[str, CustomerProfile]`: un único `SELECT ... WHERE customer_id IN (...)`, devuelve dict keyed por `customer_id`.
  - Test: insertar 2 perfiles, hacer upsert del primero con datos distintos, verificar que `SELECT COUNT(*) = 2` y que los datos del primero se actualizaron.
- **Ref:** plan §3.1, RF1, RF4; spec CA4

  **Plane:** NICOL-17

---

### [x] T012 — Servicio de datos: validación y carga de CSV
- **Depende de:** T011
- **Archivos afectados:**
  - `src/data/constants.py`
  - `src/data/exceptions.py`
  - `src/data/schemas.py`
  - `src/data/service.py`
- **Criterio de aceptación:**
  - `src/data/constants.py` define `REQUIRED_COLUMNS` (las 15 columnas del spec §9) y las reglas de validación por fila.
  - `src/data/exceptions.py` define `InvalidFile`, `MissingColumns`, `EmptyFile` heredando de `AppError`.
  - `src/data/schemas.py` define `UploadSummaryResponse{accepted: int, rejected: int, row_errors: list[RowError]}`, `RowError{row_number: int, errors: list[str]}`, `DataStatusResponse{total_profiles: int, last_upload_at: datetime | None}`.
  - `src/data/service.py` implementa `process_upload(db, file_bytes, filename) -> UploadSummaryResponse`:
    1. Intenta parsear como CSV; si falla → lanza `InvalidFile` (400).
    2. Verifica columnas obligatorias; si faltan → lanza `MissingColumns` (400) sin tocar DB.
    3. Si no hay filas de datos → lanza `EmptyFile` (400).
    4. Normalización previa a validación: `city.strip().lower()`, `consumption_trend` vacío (`''`) → `'unknown'`.
    5. Por fila: valida tipos/rangos; filas inválidas van a `row_errors`. Filas válidas se pasan a `upsert_profiles`.
    6. Devuelve `UploadSummaryResponse` con conteos reales.
  - Con el archivo real `data/gdc_customer_billing_sample.csv` (1 200 filas): `accepted >= 1100`, `rejected >= 0`, ninguna fila se rechaza por capitalización variable de ciudad o por `days_overdue_last_invoice`/`total_debt_cop` negativos.
  - Nulos en `avg_monthly_consumption_m3` (91 filas) NO causan rechazo de fila (se aceptan con `None`/`NULL`).
  - `'BARRANQUILLA'`, `'barranquilla'` y `'Barranquilla'` quedan almacenados como `'barranquilla'` en DB.
- **Ref:** plan §3.1, §12 (hallazgos dataset), RF1-RF4; spec CA1-CA4

  **Plane:** NICOL-18

---

### [x] T013 — Router de datos: `POST /data/uploads` y `GET /data/status`
- **Depende de:** T009, T012
- **Archivos afectados:**
  - `src/data/router.py`
  - `src/main.py` (enchufar router `/api/v1/data`)
- **Criterio de aceptación:**
  - `POST /api/v1/data/uploads` acepta `multipart/form-data` con un archivo CSV. Requiere rol `admin` (403 si es analista). Llama `data.service.process_upload`. Responde 200 con `UploadSummaryResponse` en éxito. Responde 400 con `{"code":"MISSING_COLUMNS","message":...}` si faltan columnas, 400 `INVALID_FILE` si no es CSV parseable, 400 `EMPTY_FILE` si no hay filas.
  - `GET /api/v1/data/status` requiere rol `admin`. Responde 200 con `DataStatusResponse{total_profiles, last_upload_at}`.
  - Sin token → 401. Con token de analista → 403. Con token de admin y CSV válido → 200 y registros en DB.
- **Ref:** plan §4; RF1-RF4; spec CA1-CA4, CA13, CA14

  **Plane:** NICOL-19

---

### [x] T014 — Tests del dominio `data` y `customers`
- **Depende de:** T013
- **[P]**
- **Archivos afectados:**
  - `tests/data/test_upload.py`
  - `tests/data/test_validation.py`
  - `tests/customers/test_service.py`
- **Criterio de aceptación:** `uv run pytest tests/data/ tests/customers/ -v` pasa. Cubre:
  - Carga de `data/gdc_customer_billing_sample.csv`: `accepted >= 1100`, conteo de `customer_profile` en DB es correcto.
  - Ciudad normalizada: `'BARRANQUILLA'` → `'barranquilla'` en DB.
  - `consumption_trend` vacío → `'unknown'` en DB.
  - Nulos en `avg_monthly_consumption_m3` no causan rechazo de fila.
  - Valores negativos en `days_overdue_last_invoice` y `total_debt_cop` no causan rechazo.
  - CSV sin columna obligatoria → 400 `MISSING_COLUMNS`.
  - CSV con formato inválido → 400 `INVALID_FILE`.
  - Upsert: cargar el mismo `customer_id` dos veces actualiza sin duplicar (CA4).
  - Sin token → 401. Analista → 403 en uploads.
- **Ref:** spec CA1-CA4; plan §12

  **Plane:** NICOL-20

---

## Bloque 6 — ML: pipeline y entrenamiento (dominios `ml` + `training`)

### [x] T015 — Pipeline de preprocesamiento ML
- **Depende de:** T011
- **[P]** (paralelo con T013-T014)
- **Archivos afectados:**
  - `src/ml/pipeline.py`
  - `src/ml/storage.py`
  - `src/ml/schemas.py`
- **Criterio de aceptación:**
  - `src/ml/pipeline.py` implementa `build_pipeline() -> sklearn.Pipeline` que incluye: `OrdinalEncoder` con `handle_unknown="use_encoded_value"` para las 4 columnas categóricas (`city`, `contract_type`, `last_contact_channel`, `consumption_trend`); imputación de medianas para `avg_monthly_consumption_m3`; casteo de `had_service_cut` a entero; el orden de features coincide con `FEATURE_COLUMNS` de `src/customers/constants.py`. `random_state` fijado.
  - `build_pipeline()` transforma un DataFrame de 1 200 filas (el dataset real) sin errores, incluyendo filas con nulos en `avg_monthly_consumption_m3` y `consumption_trend='unknown'`.
  - `src/ml/storage.py` implementa `save_artifact(obj, version: str) -> Path` (joblib dump a `MODEL_STORAGE_DIR/<version>.joblib`) y `load_artifact(path: str | Path) -> Any` (joblib load).
  - `src/ml/schemas.py` define `ModelMetadata{version, trained_at, metrics, feature_schema}` y `FeatureContribution{feature, value, direction}`.
  - Test: `build_pipeline()` ajustado sobre el dataset real produce un array sin NaN de shape `(1200, 14)` (o el equivalente post-transformación).
- **Ref:** plan §7.1, §7.2; spec §8 (métrica PR-AUC)

  **Plane:** NICOL-21

---

### T016 — Trainer LightGBM y registry
- **Depende de:** T015
- **Archivos afectados:**
  - `src/ml/trainer.py`
  - `src/ml/predictor.py`
  - `src/ml/registry.py`
- **Criterio de aceptación:**
  - `src/ml/trainer.py` implementa `train(db, rows_df: pd.DataFrame) -> tuple[Any, dict]` que: ajusta el pipeline + `LGBMClassifier(class_weight='balanced', random_state=42)`; hace split hold-out (e.g. 80/20 stratificado); calcula métricas `pr_auc` y `roc_auc`; guarda artefacto con `storage.save_artifact`; crea/actualiza `MlModel` (archiva el `active` anterior, registra el nuevo como `active`) en una transacción; devuelve `(model_obj, metrics_dict)`.
  - `src/ml/predictor.py` implementa `predict_batch(model_obj, features_df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]` (probabilidades, predicciones binarias) y `compute_shap(model_obj, features_df: pd.DataFrame) -> list[list[dict]]` usando `shap.TreeExplainer`, vectorizado sobre el DataFrame completo.
  - `src/ml/registry.py` implementa `get_active_model(db) -> MlModel | None` (consulta `WHERE status='active'` y retorna el registro ORM o `None` si no existe).
  - Test con dataset real: `train(db, df_1200_filas)` termina sin error, crea un `MlModel` con `status='active'` en DB, y el artefacto `.joblib` existe en `MODEL_STORAGE_DIR`. Solo hay 1 modelo `active` al final (invariante RF7).
- **Ref:** plan §7.1, §7.3, §3.3 (índice parcial `uq_ml_model_one_active`); RF5, RF7

  **Plane:** NICOL-22

---

### T017 — Schemas, servicio y tarea Celery de entrenamiento
- **Depende de:** T016
- **Archivos afectados:**
  - `src/training/schemas.py`
  - `src/training/exceptions.py`
  - `src/training/service.py`
  - `src/training/tasks.py`
- **Criterio de aceptación:**
  - `src/training/schemas.py` define `TrainingJobCreateResponse{job_id: int, status: str}` y `TrainingJobStatusResponse{job_id, status, trained_model_version?, trained_at?, error_message?}`.
  - `src/training/exceptions.py` define `NoDataToTrain` y `TrainingJobNotFound` heredando de `AppError`.
  - `src/training/service.py` implementa:
    - `create_training_job(db, user: User) -> TrainingJob`: verifica que existan perfiles en DB (si no → `NoDataToTrain` 409); crea `TrainingJob` en `pending`; encola `train_model.delay(job_id)`.
    - `get_job_status(db, job_id: int) -> TrainingJobStatusResponse`: consulta el job (404 si no existe); si `completed`, incluye versión y fecha del modelo resultante.
  - `src/training/tasks.py` define la tarea Celery `train_model(job_id: int)` que: abre sesión DB sincrónica (Celery no es async); mueve el job a `processing`; carga todos los `CustomerProfile` con `defaulted_next_month not null`; llama `ml.trainer.train`; mueve el job a `completed` y registra `rows_used`; en caso de excepción mueve a `failed` + `error_message`.
  - Con worker Celery corriendo y datos en DB: enqueuing `train_model.delay(job_id)` completa el job en estado `completed` con un modelo `active`.
- **Ref:** plan §2.1, §7.3; RF5, RF6; spec CA5, CA6

  **Plane:** NICOL-23

---

### T018 — Router de entrenamiento: `POST /training/jobs` y `GET /training/jobs/{job_id}`
- **Depende de:** T009, T017
- **Archivos afectados:**
  - `src/training/router.py`
  - `src/main.py` (enchufar router `/api/v1/training`)
- **Criterio de aceptación:**
  - `POST /api/v1/training/jobs` requiere rol `admin`. Llama `training.service.create_training_job`. Responde 202 con `TrainingJobCreateResponse`. Responde 409 `NO_DATA_TO_TRAIN` si no hay perfiles. Sin token → 401. Analista → 403.
  - `GET /api/v1/training/jobs/{job_id}` requiere rol `admin`. Responde 200 con `TrainingJobStatusResponse` incluyendo estado actual. Responde 404 `TRAINING_JOB_NOT_FOUND` si el job no existe. En estado `completed`, el campo `trained_model_version` está presente.
  - Integrado en `src/main.py` bajo `/api/v1/training`.
- **Ref:** plan §4; RF5, RF6; spec CA5, CA6

  **Plane:** NICOL-24

---

### T019 — Tests del dominio `training` y `ml`
- **Depende de:** T018
- **[P]**
- **Archivos afectados:**
  - `tests/ml/test_pipeline.py`
  - `tests/ml/test_trainer.py`
  - `tests/training/test_router.py`
- **Criterio de aceptación:** `uv run pytest tests/ml/ tests/training/ -v` pasa. Cubre:
  - Pipeline: transforma el dataset real (1 200 filas incluyendo nulos) sin error; resultado sin NaN; columnas categóricas correctamente ordinalmente encodificadas; `avg_monthly_consumption_m3` nulos imputados con mediana.
  - Trainer: después de `train()` existe exactamente 1 `MlModel` con `status='active'`; las métricas incluyen `pr_auc`; artefacto `.joblib` existe.
  - Predictor: `predict_batch` sobre 10 filas devuelve probabilidades en [0,1]; `compute_shap` devuelve lista de listas con al menos 3 contribuciones por fila.
  - `POST /training/jobs` sin datos → 409. Con datos → 202. Analista → 403.
  - `GET /training/jobs/{job_id}` existente → 200 con estado. Inexistente → 404.
  - Sin token → 401 en ambos endpoints.
- **Ref:** spec CA5, CA6, CA7; plan §7

  **Plane:** NICOL-25

---

## Bloque 7 — Predicciones (dominio `predictions`)

### T020 — Schemas, excepciones y servicio de predicciones
- **Depende de:** T017
- **Archivos afectados:**
  - `src/predictions/schemas.py`
  - `src/predictions/exceptions.py`
  - `src/predictions/service.py`
- **Criterio de aceptación:**
  - `src/predictions/schemas.py` define todos los schemas del plan §3.5: `BatchCreateRequest{customer_ids: list[str] = Field(min_length=1)}`, `BatchCreateResponse{batch_id, status, total_items}`, `BatchStatusResponse{batch_id, status, total_items, model_version?, created_at, error_message?}`, `ShapContribution{feature, value, direction: Literal["increases_risk","decreases_risk"]}`, `BatchItemResult{customer_id, status, recommendation?, default_probability?, top_contributions: list[ShapContribution], predicted_at?, model_version?}`, `PaginatedResults{items, page, per_page, total}`.
  - `src/predictions/exceptions.py` define `NoModelAvailable`, `EmptyBatch`, `BatchNotFound`, `BatchNotOwned`, `BatchNotReady` heredando de `AppError`.
  - `src/predictions/service.py` implementa:
    - `create_batch(db, user, customer_ids: list[str]) -> PredictionBatch`: verifica modelo activo (→ `NoModelAvailable` 409); rechaza lista vacía (→ `EmptyBatch` 400); crea `PredictionBatch` + `BatchItem[]` en estado `pending` en una transacción; encola `score_batch.delay(batch_id)`; devuelve el batch.
    - `get_batch_status(db, user, batch_id: int) -> PredictionBatch`: verifica existencia (404) y propiedad (403 si analista y no es dueño).
    - `get_batch_results(db, user, batch_id: int, page, per_page) -> PaginatedResults`: verifica existencia + propiedad; si no `completed` → `BatchNotReady` 409; paginación estable con índice `(batch_id, id)`.
    - `list_batches(db, user, page, per_page) -> PaginatedResults`: admin ve todos; analista ve solo los suyos.
- **Ref:** plan §3.5, §4, §5; RF8-RF13; spec CA7-CA11

  **Plane:** NICOL-26

---

### T021 — Tarea Celery `score_batch`
- **Depende de:** T020
- **Archivos afectados:**
  - `src/predictions/tasks.py`
- **Criterio de aceptación:**
  - `src/predictions/tasks.py` define la tarea Celery `score_batch(batch_id: int)` que:
    1. Mueve `PredictionBatch` a `processing`.
    2. Carga el modelo activo con `ml.registry.get_active_model` + `ml.storage.load_artifact`.
    3. Extrae todos los `customer_id` del lote.
    4. Realiza **un único** `SELECT ... WHERE customer_id IN (...)` (lookup masivo, no N queries).
    5. Clientes sin perfil → `BatchItem.status = 'no_history'`, `recommendation = None`, `default_probability = None` (RF11, CA10).
    6. Clientes con perfil → `predict_batch` + `compute_shap` vectorizados sobre el DataFrame completo.
    7. Por cliente con perfil: top-5 contribuciones SHAP por `|value|` con `direction` según signo; `recommendation = 'approve'` si prob < 0.5 else `'reject'`.
    8. **Bulk insert** de todos los `BatchItem` actualizados en una transacción.
    9. Marca `PredictionBatch.status = 'completed'` y fija `model_id`.
    10. En caso de excepción → `status = 'failed'` + `error_message`.
  - Test de integración con dataset real: un lote de 50 `customer_id` conocidos se procesa completamente (todos con `status='scored'`), tiempo < 10 s, todas las probabilidades en [0,1], cada item tiene >= 3 contribuciones SHAP.
  - Un `customer_id` inexistente en el mismo lote produce `BatchItem.status = 'no_history'`.
- **Ref:** plan §7.4, RF8, RF10, RF11, RF12; spec CA8-CA10, CA12

  **Plane:** NICOL-27

---

### T022 — Router de predicciones: endpoints CRUD de lotes
- **Depende de:** T009, T020
- **Archivos afectados:**
  - `src/predictions/router.py`
  - `src/predictions/dependencies.py`
  - `src/main.py` (enchufar router `/api/v1/predictions`)
- **Criterio de aceptación:**
  - `src/predictions/dependencies.py` define `valid_batch_id` (dependency que verifica existencia y propiedad del lote; levanta 404 o 403 según el caso). Aliases `Annotated` según plan §5: `ValidBatch`, `AuthedUser`, `AdminUser`.
  - `src/predictions/router.py` implementa los 4 endpoints del plan §4:
    - `POST /api/v1/predictions/batches` → 202 `BatchCreateResponse` (analista+admin). Sin modelo → 409 `NO_MODEL_AVAILABLE`. Lista vacía → 400 `EMPTY_BATCH`. Sin token → 401.
    - `GET /api/v1/predictions/batches/{batch_id}` → 200 `BatchStatusResponse`. 404 si no existe. 403 si analista pide lote ajeno.
    - `GET /api/v1/predictions/batches/{batch_id}/results` → 200 `PaginatedResults`. 409 `BATCH_NOT_READY` si no `completed`. Query params `page` (default 1) y `per_page` (default 50, max 200).
    - `GET /api/v1/predictions/batches` → 200 lista paginada de `BatchStatusResponse`. Admin ve todos; analista solo los suyos.
  - Integrado en `src/main.py` bajo `/api/v1/predictions`.
- **Ref:** plan §4, §5; RF8-RF13; spec CA7-CA11, CA13, CA14

  **Plane:** NICOL-28

---

### T023 — Tests del dominio `predictions`
- **Depende de:** T021, T022
- **[P]**
- **Archivos afectados:**
  - `tests/predictions/test_router.py`
  - `tests/predictions/test_tasks.py`
- **Criterio de aceptación:** `uv run pytest tests/predictions/ -v` pasa. Cubre:
  - `POST /predictions/batches` sin modelo activo → 409. Con modelo activo → 202 con `batch_id`.
  - `POST /predictions/batches` con `customer_ids: []` → 400 `EMPTY_BATCH`.
  - `GET /predictions/batches/{id}` (estado `pending`) → 200, no contiene resultados.
  - `GET /predictions/batches/{id}/results` con lote `pending` → 409 `BATCH_NOT_READY`.
  - Después de `score_batch`: estado `completed`; resultados paginados con `total == len(customer_ids)`.
  - Cliente sin historial → `status='no_history'`, `recommendation=None`, `default_probability=None` (CA10).
  - Cliente con historial → `recommendation` en `['approve','reject']`; `default_probability` en [0,1]; `top_contributions` con >= 3 items; cada item tiene `direction` en `['increases_risk','decreases_risk']` (CA9).
  - Sin token → 401. Analista pide lote ajeno → 403.
  - `GET /predictions/batches` con admin → ve todos los lotes. Con analista → solo los suyos (CA11).
- **Ref:** spec CA7-CA12; plan §7.4

  **Plane:** NICOL-29

---

## Bloque 8 — Tests de integración end-to-end

### T024 — Test end-to-end: flujo completo CSV → train → batch → resultados SHAP
- **Depende de:** T014, T019, T023
- **Archivos afectados:**
  - `tests/e2e/test_full_flow.py`
- **Criterio de aceptación:** `uv run pytest tests/e2e/ -v` pasa. El test cubre el flujo completo:
  1. Admin hace `POST /api/v1/auth/login` → obtiene token.
  2. Admin hace `POST /api/v1/data/uploads` con `data/gdc_customer_billing_sample.csv` → respuesta 200 con `accepted >= 1100`.
  3. Admin hace `POST /api/v1/training/jobs` → 202; polling de `GET .../jobs/{id}` hasta `completed` (timeout 5 min).
  4. Admin hace `POST /api/v1/predictions/batches` con 100 `customer_id` del dataset → 202.
  5. Polling de `GET .../batches/{id}` hasta `completed`.
  6. `GET .../batches/{id}/results` → 200 con `total=100`; todos los items con historial tienen `recommendation`, `default_probability` en [0,1] y `top_contributions` con >= 3 items con campo `direction`.
  7. Un `customer_id` inventado en el mismo lote → resultado con `status='no_history'`.
  8. Analista autenticado puede leer los resultados de su propio lote, no los del admin.
  - El test pasa contra servicios reales levantados con `compose.yaml` (PostgreSQL + Redis + worker Celery).
- **Ref:** spec §5 (todos los CA); CLAUDE.md §5

  **Plane:** NICOL-30

---

## Bloque 9 — Revisión final y DoD

### T025 — Lint, formato, mypy y revisión de DoD
- **Depende de:** T024
- **Archivos afectados:** todos los archivos `src/` y `tests/`
- **Criterio de aceptación:**
  - `uv run ruff check .` sale con código 0 (sin errores).
  - `uv run ruff format --check .` sale con código 0 (sin cambios pendientes).
  - No hay `TODO`, `print()` ni credenciales hardcodeadas en `src/` ni `tests/` (verificable con `grep -r "TODO\|print(" src/ tests/`).
  - `.env.example` tiene todas las variables del plan §11.1 con comentarios; ninguna con valor real.
  - `GET /health` responde `{"status":"ok"}` sin depender de DB ni Redis.
  - `docker compose up --build` levanta todos los servicios (`api`, `worker`, `db`, `redis`) sin error.
  - `curl http://localhost:8000/health` → `{"status":"ok"}`.
  - `uv run alembic upgrade head` (en contenedor o local con DB corriendo) sale con código 0.
  - `uv run pytest` (suite completa) pasa.
- **Ref:** CLAUDE.md §5 (Definition of Done completa)

  **Plane:** NICOL-31

---

## Tareas bloqueadas / huecos

Ninguna tarea está bloqueada. Los siguientes ítems de la spec §7 quedan abiertos pero no bloquean la implementación:

- **Umbral de decisión configurable** (`approve` si `prob < threshold`, default 0.5): el plan lo menciona como parámetro de entrenamiento (plan §12). Si negocio quiere fijarlo como requisito observable, volver a `/specify`.
- **Autorización del historial de lotes**: el plan asume admin=todos, analista=los suyos. Si negocio difiere, ajustar en spec RF13/RF15.

---

## Tabla resumen

| T-ID | Título | Depende de | Paralela |
|------|--------|------------|---------|
| T001 | Instalar dependencias de runtime y dev | ninguna | — |
| T002 | Actualizar `.env.example`, `compose.yaml` y `Dockerfile` | T001 | — |
| T003 ✓ | Crear `config.py`, `database.py` y `exceptions.py` base | T001 | [P] con T002 |
| T004 ✓ | Crear `celery_app.py` y `main.py` con lifespan y health | T003 | — |
| T005 | Modelos ORM: `user`, `customer_profile` | T003 | [P] con T004 |
| T006 | Modelos ORM: `ml_model`, `training_job`, `prediction_batch`, `batch_item` | T005 | — |
| T007 | Migración Alembic inicial | T005, T006 | — |
| T008 | Schemas, seguridad y servicio de auth | T005 | [P] con T007 |
| T009 | Dependencies RBAC y router de auth | T008 | — |
| T010 | Script bootstrap de usuario admin | T009 | — |
| T011 | Servicio de clientes: upsert y lectura masiva | T005 | [P] con T008-T010 |
| T012 | Servicio de datos: validación y carga de CSV | T011 | — |
| T013 | Router de datos: `POST /data/uploads` y `GET /data/status` | T009, T012 | — |
| T014 | Tests del dominio `data` y `customers` | T013 | [P] |
| T015 | Pipeline de preprocesamiento ML | T011 | [P] con T013-T014 |
| T016 | Trainer LightGBM y registry | T015 | — |
| T017 | Schemas, servicio y tarea Celery de entrenamiento | T016 | — |
| T018 | Router de entrenamiento | T009, T017 | — |
| T019 | Tests del dominio `training` y `ml` | T018 | [P] |
| T020 | Schemas, excepciones y servicio de predicciones | T017 | — |
| T021 | Tarea Celery `score_batch` | T020 | — |
| T022 | Router de predicciones: endpoints CRUD de lotes | T009, T020 | — |
| T023 | Tests del dominio `predictions` | T021, T022 | [P] |
| T024 | Test end-to-end: flujo completo CSV → train → batch → resultados SHAP | T014, T019, T023 | — |
| T025 | Lint, formato, mypy y revisión de DoD | T024 | — |
