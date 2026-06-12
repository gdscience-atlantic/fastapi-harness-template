#!/usr/bin/env bash
#
# check-lib.sh — Verifica la versión ACTUAL (última en PyPI) y la instalada de uno o más
# paquetes Python, para decidir el stack con datos reales antes de fijar dependencias.
# Lo usa el sub-agent `tech-researcher` (gate de validación técnica de /plan).
#
# Uso:    ./scripts/check-lib.sh <paquete> [<paquete> ...]
# Ejemplo: ./scripts/check-lib.sh fastapi httpx pydantic
# Salida:  por cada paquete, la última versión publicada en PyPI y la instalada (si la hay).

set -uo pipefail

if [ -t 1 ]; then
  GREEN=$'\033[0;32m'; YELLOW=$'\033[0;33m'; BOLD=$'\033[1m'; DIM=$'\033[2m'; RESET=$'\033[0m'
else
  GREEN=''; YELLOW=''; BOLD=''; DIM=''; RESET=''
fi

if [ "$#" -eq 0 ]; then
  echo "Uso: $0 <paquete> [<paquete> ...]" >&2
  echo "Ej:  $0 fastapi httpx pydantic" >&2
  exit 2
fi

# Resuelve un intérprete de Python para parsear JSON / leer metadata.
if command -v uv >/dev/null 2>&1; then
  PY=(uv run --no-project python)
elif command -v python3 >/dev/null 2>&1; then
  PY=(python3)
else
  echo "No se encontró python3 ni uv." >&2
  exit 1
fi

latest_pypi() {
  # Última versión publicada en PyPI (campo info.version).
  curl -fsSL "https://pypi.org/pypi/$1/json" 2>/dev/null \
    | "${PY[@]}" -c "import sys,json;print(json.load(sys.stdin)['info']['version'])" 2>/dev/null \
    || echo "?"
}

installed_version() {
  # Versión instalada en el entorno actual (nombre de distribución de PyPI).
  "${PY[@]}" -c "import importlib.metadata as m;print(m.version('$1'))" 2>/dev/null || echo "-"
}

printf "%s%-28s %-16s %-16s%s\n" "$BOLD" "Paquete" "Última (PyPI)" "Instalada" "$RESET"
for pkg in "$@"; do
  latest=$(latest_pypi "$pkg")
  installed=$(installed_version "$pkg")
  note=""
  if [ "$installed" = "-" ]; then
    note="${DIM}(no instalada)${RESET}"
  elif [ "$latest" != "?" ] && [ "$installed" != "$latest" ]; then
    note="${YELLOW}(desactualizada)${RESET}"
  else
    note="${GREEN}(al día)${RESET}"
  fi
  printf "%-28s %-16s %-16s %s\n" "$pkg" "$latest" "$installed" "$note"
done
