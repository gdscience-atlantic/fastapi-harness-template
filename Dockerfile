# syntax=docker/dockerfile:1
# Imagen de producción para la API FastAPI de este template.
# Multi-stage: builder con uv (deps desde uv.lock) + runtime slim sin uv ni cachés.
# Requiere uv.lock actualizado: corre `uv sync` antes de construir.

# --- Stage 1: builder ---------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

# Instala solo dependencias primero (capa cacheable independiente del código)
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

# Copia el código (lo que excluye .dockerignore no entra)
COPY . /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# --- Stage 2: runtime ---------------------------------------------------------
FROM python:3.13-slim-bookworm

# Usuario no-root
RUN groupadd --system app && useradd --system --gid app --no-create-home app

# Dependencia de sistema requerida por LightGBM (OpenMP runtime)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder --chown=app:app /app /app

# Model storage dir: create it owned by app before switching to non-root user
RUN mkdir -p /data/models && chown -R app:app /data

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER app
WORKDIR /app
EXPOSE 8000

# Asume el endpoint GET /health definido en src/main.py (convención del template)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
