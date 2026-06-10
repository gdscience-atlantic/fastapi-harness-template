#!/usr/bin/env bash
#
# check-env.sh — Verifica que el entorno tenga lo necesario para este template SDD.
# Comprueba: bash, Python (>= versión de .python-version), uv, git (opcional) y ruff.
# Uso:   ./scripts/check-env.sh
# Salida: 0 si todo lo obligatorio está OK; 1 si falta algo obligatorio.

set -uo pipefail

# --- Colores (se desactivan si no hay TTY) -----------------------------------
if [ -t 1 ]; then
  RED=$'\033[0;31m'; GREEN=$'\033[0;32m'; YELLOW=$'\033[0;33m'
  BLUE=$'\033[0;34m'; BOLD=$'\033[1m'; RESET=$'\033[0m'
else
  RED=''; GREEN=''; YELLOW=''; BLUE=''; BOLD=''; RESET=''
fi

ok()   { printf "  ${GREEN}✓${RESET} %s\n" "$1"; }
warn() { printf "  ${YELLOW}!${RESET} %s\n" "$1"; }
fail() { printf "  ${RED}✗${RESET} %s\n" "$1"; }
info() { printf "  ${BLUE}i${RESET} %s\n" "$1"; }

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MISSING_REQUIRED=0

# --- Versión de Python requerida ---------------------------------------------
REQUIRED_PY="3.13"
if [ -f "$REPO_ROOT/.python-version" ]; then
  REQUIRED_PY="$(tr -d '[:space:]' < "$REPO_ROOT/.python-version")"
fi
REQ_MAJOR="${REQUIRED_PY%%.*}"
REQ_MINOR="${REQUIRED_PY#*.}"; REQ_MINOR="${REQ_MINOR%%.*}"

# Compara "a.b" >= "c.d" → 0 si se cumple
version_ge() {
  local a_major a_minor b_major b_minor
  a_major="${1%%.*}"; a_minor="${1#*.}"; a_minor="${a_minor%%.*}"
  b_major="${2%%.*}"; b_minor="${2#*.}"; b_minor="${b_minor%%.*}"
  if [ "$a_major" -gt "$b_major" ]; then return 0; fi
  if [ "$a_major" -lt "$b_major" ]; then return 1; fi
  [ "$a_minor" -ge "$b_minor" ]
}

printf "\n${BOLD}Verificación de entorno — agent_python_template${RESET}\n"
printf "Repo: %s\n\n" "$REPO_ROOT"

# --- bash --------------------------------------------------------------------
printf "${BOLD}Shell${RESET}\n"
ok "bash ${BASH_VERSION}"

# --- uv (obligatorio) --------------------------------------------------------
printf "\n${BOLD}Gestor de paquetes${RESET}\n"
if command -v uv >/dev/null 2>&1; then
  ok "uv $(uv --version 2>/dev/null | awk '{print $2}')"
  UV_OK=1
else
  fail "uv no encontrado (OBLIGATORIO)"
  info "Instala con: curl -LsSf https://astral.sh/uv/install.sh | sh"
  MISSING_REQUIRED=1
  UV_OK=0
fi

# --- Python (obligatorio) ----------------------------------------------------
printf "\n${BOLD}Python (requerido >= ${REQUIRED_PY})${RESET}\n"
PY_BIN=""
for c in python3 python; do
  if command -v "$c" >/dev/null 2>&1; then PY_BIN="$c"; break; fi
done

if [ -n "$PY_BIN" ]; then
  PY_VER="$("$PY_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null)"
  if [ -n "$PY_VER" ] && version_ge "$PY_VER" "${REQ_MAJOR}.${REQ_MINOR}"; then
    ok "$PY_BIN $PY_VER"
  else
    warn "$PY_BIN ${PY_VER:-desconocido} (se requiere >= ${REQUIRED_PY})"
    if [ "$UV_OK" -eq 1 ]; then
      info "uv puede instalarlo: uv python install ${REQUIRED_PY}"
    else
      MISSING_REQUIRED=1
    fi
  fi
else
  warn "Python del sistema no encontrado"
  if [ "$UV_OK" -eq 1 ]; then
    info "uv lo provee: uv python install ${REQUIRED_PY} (no necesitas Python global)"
  else
    fail "Sin Python ni uv (OBLIGATORIO tener al menos uno)"
    MISSING_REQUIRED=1
  fi
fi

# --- Entorno del proyecto (.venv) --------------------------------------------
printf "\n${BOLD}Entorno del proyecto${RESET}\n"
if [ -d "$REPO_ROOT/.venv" ]; then
  ok ".venv presente"
else
  warn ".venv no creado todavía → ejecuta: uv sync"
fi

if [ -f "$REPO_ROOT/uv.lock" ]; then
  ok "uv.lock presente"
else
  warn "uv.lock no existe todavía → se genera con: uv sync"
fi

# --- ruff (vía uv si hay venv) -----------------------------------------------
printf "\n${BOLD}Tooling${RESET}\n"
if [ "$UV_OK" -eq 1 ] && [ -d "$REPO_ROOT/.venv" ]; then
  if (cd "$REPO_ROOT" && uv run ruff --version >/dev/null 2>&1); then
    ok "ruff $(cd "$REPO_ROOT" && uv run ruff --version 2>/dev/null | awk '{print $2}')"
  else
    warn "ruff no disponible en el venv → uv sync lo instalará (dev group)"
  fi
else
  info "ruff se instala con 'uv sync' (grupo dev)"
fi

# --- git (opcional) ----------------------------------------------------------
printf "\n${BOLD}Opcionales${RESET}\n"
if command -v git >/dev/null 2>&1; then
  ok "git $(git --version | awk '{print $3}')"
else
  warn "git no encontrado (recomendado para versionar specs y código)"
fi

# --- docker (opcional: solo para construir/desplegar) --------------------------
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    ok "docker $(docker --version | awk '{print $3}' | tr -d ',')"
  else
    warn "docker instalado pero el daemon no responde (¿Docker Desktop apagado?)"
  fi
else
  warn "docker no encontrado (solo necesario para construir/desplegar la imagen)"
fi

# --- Resumen -----------------------------------------------------------------
printf "\n${BOLD}Resumen${RESET}\n"
if [ "$MISSING_REQUIRED" -eq 0 ]; then
  printf "  ${GREEN}${BOLD}Entorno listo.${RESET} Siguiente paso: ${BOLD}uv sync${RESET}\n\n"
  exit 0
else
  printf "  ${RED}${BOLD}Faltan requisitos obligatorios${RESET} (ver arriba). Instálalos y reintenta.\n\n"
  exit 1
fi
