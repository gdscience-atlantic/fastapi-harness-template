# API de Predicción de Riesgo de Mora — Guía de uso

API FastAPI para predecir la probabilidad de mora de clientes de servicios públicos,
con entrenamiento LightGBM, explicabilidad SHAP y autenticación JWT por roles.

---

## Levantar la aplicación

### 1. Configurar variables de entorno

```bash
cp .env.example .env
```

Editá `.env` con los valores reales:

```env
DATABASE_URL=postgresql+asyncpg://app:changeme@db:5432/app
REDIS_URL=redis://redis:6379/0
JWT_SECRET=genera-un-secreto-largo-y-aleatorio-aqui
JWT_ALG=HS256
JWT_EXP_MINUTES=60
MODEL_STORAGE_DIR=/data/models
MODEL_RETENTION_COUNT=5
BOOTSTRAP_ADMIN_EMAIL=admin@tudominio.com
BOOTSTRAP_ADMIN_PASSWORD=TuPasswordSeguro123!
```

### 2. Construir y levantar los servicios

```bash
docker compose up --build -d
```

Levanta 4 contenedores: **PostgreSQL**, **Redis**, **API** (puerto 8000) y **Celery worker**.

### 3. Correr las migraciones

```bash
docker compose exec api alembic upgrade head
```

### 4. Crear el usuario admin inicial

```bash
docker compose exec api python scripts/bootstrap_admin.py
```

### 5. Verificar que todo funciona

```bash
curl http://localhost:8000/health
# → {"status": "ok"}
```

La documentación interactiva (Swagger) está en: **http://localhost:8000/docs**

### Volver a levantar sin perder datos

Si apagás los servicios y querés volver a levantarlos sin re-migrar ni re-crear el admin:

```bash
docker compose up -d
```

Los datos persisten en los volúmenes Docker (`pgdata`, `model_storage`). Solo si usás
`docker compose down -v` (con `-v`) se borran los volúmenes y necesitás repetir los pasos 3 y 4.

---

## Probar desde Swagger (sin curl)

La forma más cómoda de explorar la API es desde el navegador:

1. Abrí **http://localhost:8000/docs**
2. Expandí `POST /api/v1/auth/login` → **Try it out** → ingresá email y password → **Execute**
3. Copiá el valor de `access_token` de la respuesta
4. Hacé click en el botón **Authorize** (candado, arriba a la derecha) → pegá el token con el formato `Bearer <token>` → **Authorize**
5. Ahora todos los endpoints tienen tu sesión activa. Podés probarlos en orden:
   - `POST /data/uploads` → subí `data/gdc_customer_billing_sample.csv`
   - `POST /training/jobs` → iniciá el entrenamiento (esperá ~10 seg y consultá el estado)
   - `GET /training/jobs/{job_id}` → verificá que el status sea `completed`
   - `POST /predictions/batches` → enviá una lista de `customer_ids`
   - `GET /predictions/batches/{batch_id}` → verificá que el status sea `completed`
   - `GET /predictions/batches/{batch_id}/results` → ves la probabilidad, recomendación y SHAP por cliente

---

## Flujo de uso

### Autenticarse

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@tudominio.com", "password": "TuPasswordSeguro123!"}'
# → {"access_token": "eyJ..."}

TOKEN=eyJ...   # guardá el token para los siguientes pasos
```

### Subir datos CSV

```bash
curl -X POST http://localhost:8000/api/v1/data/uploads \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@data/gdc_customer_billing_sample.csv"
# → {"accepted": 1191, "rejected": 0, "errors": []}
```

### Entrenar el modelo

```bash
# Iniciar entrenamiento
curl -X POST http://localhost:8000/api/v1/training/jobs \
  -H "Authorization: Bearer $TOKEN"
# → {"job_id": 1, "status": "pending"}

# Hacer polling hasta que el estado sea "completed"
curl http://localhost:8000/api/v1/training/jobs/1 \
  -H "Authorization: Bearer $TOKEN"
# → {"status": "completed", "trained_model_version": "v1_20260612_..."}
```

### Crear un lote de predicciones

```bash
# Enviar customer_ids a puntuar
curl -X POST http://localhost:8000/api/v1/predictions/batches \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"customer_ids": ["33324", "72830", "76903"]}'
# → {"batch_id": 1, "status": "pending", "total_items": 3}

# Hacer polling hasta "completed"
curl http://localhost:8000/api/v1/predictions/batches/1 \
  -H "Authorization: Bearer $TOKEN"
# → {"status": "completed", ...}
```

### Ver resultados con explicabilidad SHAP

```bash
curl "http://localhost:8000/api/v1/predictions/batches/1/results?per_page=50" \
  -H "Authorization: Bearer $TOKEN"
```

Respuesta por cliente:

```json
{
  "customer_id": "33324",
  "status": "scored",
  "default_probability": "0.23451",
  "recommendation": "approve",
  "top_contributions": [
    {"feature": "total_debt_cop", "value": 0.18, "direction": "increases_risk"},
    {"feature": "days_overdue_last_invoice", "value": -0.12, "direction": "decreases_risk"},
    {"feature": "months_as_customer", "value": -0.08, "direction": "decreases_risk"}
  ],
  "predicted_at": "2026-06-12T15:30:00Z",
  "model_version": "v1_20260612_153000"
}
```

- `recommendation`: `approve` (probabilidad < 0.5) o `reject` (≥ 0.5)
- `top_contributions`: top 5 variables que más influyeron, con dirección de impacto
- Clientes sin historial devuelven `status: "no_history"` y `recommendation: null`

### Listar todos los lotes

```bash
curl "http://localhost:8000/api/v1/predictions/batches?page=1&per_page=20" \
  -H "Authorization: Bearer $TOKEN"
```

---

## Roles y permisos

| Endpoint | admin | analyst |
|---|---|---|
| `POST /data/uploads` | si | no |
| `POST /training/jobs` | si | no |
| `GET /training/jobs/{id}` | si | no |
| `POST /predictions/batches` | si | si |
| `GET /predictions/batches/{id}` | cualquiera | solo propios |
| `GET /predictions/batches/{id}/results` | cualquiera | solo propios |
| `GET /predictions/batches` | todos | solo propios |

Para crear usuarios analyst usar el endpoint de auth (solo admin puede hacerlo).

---

## Detener los servicios

```bash
docker compose down          # apaga, preserva datos en volúmenes
docker compose down -v       # apaga y borra todo (DB + modelos)
```

---

## Desarrollo local (sin Docker)

```bash
uv sync                                        # instala dependencias
uv run ruff check . && uv run pytest           # lint y tests
uv run uvicorn src.main:app --reload           # API en localhost:8000
# En otra terminal:
uv run celery -A src.celery_app worker --loglevel=info
```

Requiere PostgreSQL y Redis corriendo localmente (o via `docker compose up db redis -d`).

---

## Stack

- **Python 3.13** + **FastAPI** + **SQLAlchemy 2.0 async** + **Alembic**
- **LightGBM** + **SHAP** para predicción y explicabilidad
- **Celery** + **Redis** para tareas asíncronas (entrenamiento y scoring)
- **PostgreSQL** como base de datos
- **JWT** (python-jose) + **bcrypt** para autenticación
- **uv** para gestión de dependencias, **ruff** para lint/formato, **mypy** strict

---

## Estructura del proyecto

```
src/
├── auth/          # JWT, RBAC, usuarios
├── customers/     # Perfiles de clientes, upsert masivo
├── data/          # Upload y parsing de CSV
├── training/      # Jobs de entrenamiento LightGBM
├── predictions/   # Lotes de scoring + resultados SHAP
└── ml/            # Predictor, trainer, registry, storage
specs/             # Especificaciones, plan técnico y tareas (SDD)
tests/             # Unit + integration + E2E
```
