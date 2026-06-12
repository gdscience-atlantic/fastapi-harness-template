# agent_python_template

Plantilla para desarrollar APIs con **Python + FastAPI** asistido por IA, siguiendo
**Spec-Driven Development (SDD)**: la intención (qué/por qué) se escribe y aprueba antes que
el código. Gestionada con **uv** y formateada/linteada con **ruff**.

## Filosofía

Nada de código de producción hasta que exista: especificación → plan técnico → tareas. El
código es la materialización de los artefactos en `specs/`, no al revés. Las reglas viven en
[`CLAUDE.md`](./CLAUDE.md) (la "constitución") y las siguen tanto Claude como los sub-agents.

## El flujo (4 fases)

| Fase | Slash command | Sub-agent             | Artefacto                    |
| ---- | ------------- | --------------------- | ---------------------------- |
| 1    | `/specify`    | `spec-writer`         | `specs/NNN-slug/spec.md`     |
| 2    | `/plan`       | `tech-planner`        | `specs/NNN-slug/plan.md`     |
| 3    | `/tasks`      | `task-breakdown`      | `specs/NNN-slug/tasks.md`    |
| 4    | `/implement`  | `fastapi-implementer` + `test-engineer` + `code-reviewer` | código + tests |

> **Gate de validación técnica (fase 2):** si la feature introduce/cambia una librería o
> integra con un sistema externo (OAuth, proveedores de identidad, APIs de terceros), el
> `/plan` lanza primero el sub-agent `tech-researcher`, que verifica la **versión actual**
> de las librerías (`./scripts/check-lib.sh`), su **API real** (introspección) y los
> **gotchas** de integración (web) antes de fijar el stack — para no iterar de más.

`/constitution` muestra o ajusta las reglas del proyecto.

### Ejemplo de uso

```
/specify   API de gestión de tareas con etiquetas y fechas de vencimiento
/plan      001-task-management
/tasks     001-task-management
/implement 001-task-management
```

## Estructura del repo

```
CLAUDE.md                 # Constitución: stack, flujo, convenciones, Definition of Done
pyproject.toml            # uv + ruff + pytest + mypy
Dockerfile                # Imagen de producción (multi-stage con uv, no-root, healthcheck)
compose.yaml              # Orquestación local: API + servicios de apoyo
.claude/
├── agents/               # Sub-agents (uno por responsabilidad)
├── commands/             # Slash commands del flujo SDD
└── skills/               # fastapi-expert, database-patterns, architecture-patterns, api-design-principles
.specify/templates/       # Plantillas de spec / plan / tasks
specs/                    # Features generadas: specs/NNN-slug/
```

## Puesta en marcha

```bash
./scripts/check-env.sh                   # verifica prerequisitos (python 3.13, uv, ruff, git)
./scripts/check-lib.sh fastapi httpx     # versión actual (PyPI) vs instalada de librerías
uv sync                                  # instala dependencias (uv baja Python 3.13 si falta)
uv run ruff check . && uv run pytest     # verifica el setup
uv run uvicorn src.main:app --reload     # (cuando exista src/, vía el flujo SDD)
```

> ¿No tenés Python 3.13? No hace falta instalarlo a mano: `uv python install 3.13` (o el
> propio `uv sync`) lo gestiona dentro del proyecto.

> El stack base (Python 3.13, FastAPI, uv, ruff) no se cambia sin confirmación explícita.
> Para añadir dependencias usa siempre `uv add`, nunca `pip`.

## Despliegue (Docker)

El destino final de la app es un contenedor: `Dockerfile` multi-stage (uv → runtime slim,
usuario no-root, healthcheck contra `GET /health`) y `compose.yaml` para orquestar la API
con sus servicios de apoyo. Las reglas que el código debe cumplir para ello (config por
env vars, logs a stdout, lifespan) están en `CLAUDE.md` §4.1.

```bash
uv sync                       # genera uv.lock (la imagen lo requiere)
docker compose up --build     # construir y levantar
curl localhost:8000/health    # smoke test
```
# fastapi-harness-template
# agent_python_template
