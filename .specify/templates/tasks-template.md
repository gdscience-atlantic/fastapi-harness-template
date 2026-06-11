# Tareas — [Nombre de la feature]

> Fase 3 (Tareas). Atómicas, ordenadas por dependencia, testeables. `[P]` = paralelizable.
> Cada tarea se cierra con la Definition of Done (`CLAUDE.md` §5).

- **ID:** NNN-slug — ver `plan.md`

## Convenciones
- `T001`, `T002`, ... orden de ejecución.
- `[ ]` pendiente · `[x]` hecha · `[P]` paralelizable con la anterior.
- `- Plane: <PREFIJO>-N` — identificador del work item espejo en Plane (lo rellena
  `task-breakdown`; ver `CLAUDE.md` §3.1). `<PREFIJO>-?` mientras no se haya creado.

## Tareas

- [ ] **T001 — Instalar dependencias del plan**
  - Archivos: `pyproject.toml`, `uv.lock`
  - Acción: `uv add ...` (según §7 del plan).
  - Aceptación: `uv sync` ok; deps disponibles.
  - Ref: plan §7
  - Plane: <PREFIJO>-?

- [ ] **T002 — [Schemas del dominio]**
  - Archivos: `src/<dominio>/schemas.py`
  - Aceptación: schemas Pydantic v2 que cumplen los contratos del plan §4.
  - Ref: RF?, plan §3/§4

- [ ] **T003 — [Capa de servicio]**
  - Archivos: `src/<dominio>/service.py`, `src/<dominio>/exceptions.py`
  - Aceptación: lógica de negocio + excepciones tipadas; sin lógica en el router.
  - Ref: RF?, plan §2/§6

- [ ] **T004 — [Router / endpoints]**
  - Archivos: `src/<dominio>/router.py`, `src/<dominio>/dependencies.py`
  - Aceptación: endpoints según contratos del plan §4; DI con `Annotated`.
  - Ref: RF?, plan §4/§5

- [ ] **T005 [P] — Tests del dominio**
  - Archivos: `tests/<dominio>/...`
  - Aceptación: camino feliz + ≥1 caso de error; `uv run pytest` pasa.
  - Ref: criterios de aceptación de la spec

- [ ] **T006 — Configuración y despliegue** *(solo si el plan §8 introduce env vars, servicios o migraciones)*
  - Archivos: `.env.example`, `compose.yaml`, (`Dockerfile` solo si el plan lo exige)
  - Aceptación: variables nuevas documentadas en `.env.example`; servicios de apoyo en
    `compose.yaml` con healthcheck; la app sigue arrancando en contenedor.
  - Ref: plan §8, CLAUDE.md §4.1

- [ ] **T007 — Lint, formato y review**
  - Aceptación: `uv run ruff check .` y `uv run ruff format --check .` limpios; review APROBADO.
  - Ref: CLAUDE.md §5

## Tareas bloqueadas / huecos
Si algo necesario no está en el plan, anótalo aquí y vuelve a `/plan`.
