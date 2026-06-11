# Constitución del proyecto — Marco de trabajo IA (Spec-Driven Development)

> Este archivo es la **fuente de verdad** para cualquier agente (Claude o sub-agent) que
> trabaje en este repositorio. Léelo completo antes de actuar. Las reglas aquí son de
> cumplimiento obligatorio salvo que el usuario indique lo contrario de forma explícita.

---

## 1. Qué es este proyecto

Plantilla para construir APIs con **Python + FastAPI** siguiendo **Spec-Driven Development
(SDD)**: nada de código de producción se escribe hasta que existe una especificación
aprobada, un plan técnico y una lista de tareas. La intención (el _qué_ y el _por qué_)
vive en `specs/`; el código es solo su materialización.

## 2. Stack y herramientas (no negociable salvo aviso)

| Área              | Herramienta            | Regla                                                            |
| ----------------- | ---------------------- | --------------------------------------------------------------- |
| Lenguaje          | Python ≥ 3.13          | Type hints obligatorios en todo código nuevo. (build estándar, no free-threaded) |
| Framework         | FastAPI                | Async-first. Seguir la skill `fastapi-expert`.                  |
| Entorno/paquetes  | **uv**                 | Nunca usar `pip`/`poetry`/`venv` a mano. Ver §6.                |
| Lint + formato    | **ruff**               | `ruff check` y `ruff format` deben pasar antes de cerrar tarea. |
| Tipos             | mypy (opcional/estricto) | Si está configurado, debe pasar.                              |
| Tests             | pytest + pytest-asyncio | Todo cambio de lógica lleva test. Ver §5.                     |
| Validación        | Pydantic v2            | Schemas separados de modelos de DB.                            |
| Base de datos     | SQLAlchemy 2.0 async + Alembic (PostgreSQL) | Solo cuando un plan la introduzca. Seguir la skill `database-patterns`. Ver §4.2. |
| Despliegue        | **Docker**             | Destino final: imagen multi-stage con uv (`Dockerfile`) + `compose.yaml`. Ver §4.1. |

## 3. El flujo Spec-Driven (4 fases)

Cada feature recorre estas fases **en orden**. Cada fase tiene un slash command, un
sub-agent responsable y un artefacto. No saltes fases.

```
/specify  → spec-writer        → specs/NNN-slug/spec.md     (QUÉ y POR QUÉ, sin tecnología)
   ↓
/plan     → tech-planner       → specs/NNN-slug/plan.md     (CÓMO técnico: arquitectura, contratos, datos)
   ↓
/tasks    → task-breakdown     → specs/NNN-slug/tasks.md    (tareas ordenadas, atómicas, testeables)
   ↓
/implement → fastapi-implementer + test-engineer + code-reviewer → código + tests
```

Reglas del flujo:

- **No mezclar fases.** La spec NO contiene decisiones de stack ni nombres de endpoints.
  El plan NO contiene código. Las tareas SÍ son accionables y verificables.
- Cada artefacto referencia al anterior. Si una fase revela un hueco en la anterior,
  **vuelve atrás y corrige el artefacto**, no improvises hacia adelante.
- Antes de implementar una tarea, debe existir su criterio de aceptación.
- Una feature = una carpeta `specs/NNN-slug/` con número incremental de 3 dígitos.

### 3.1 Gestión de tareas en Plane (seguimiento)

El **artefacto local `tasks.md` sigue siendo la fuente de verdad ejecutable**. Plane es la
capa de *seguimiento* espejo, para visibilidad y gestión del estado del trabajo.

> **Configuración de la plantilla:** al instanciar este template, sustituye los
> placeholders `<proyecto-plane>` (nombre del proyecto en Plane) y `<PREFIJO>` (prefijo de
> los work items, p.ej. `CMCP`, `PROJ`) por los valores reales de tu proyecto, aquí y en
> los sub-agents de fase 3-4. El MCP de Plane se configura en `.mcp.json` (ver
> `.mcp.json.example`); ese archivo está gitignored por contener la API key.

- **Proyecto Plane:** `<proyecto-plane>`. Los agentes lo localizan por nombre con
  `list_projects`; no hardcodean el UUID.
- **Mapeo:** una feature `specs/NNN-slug/` = un **Módulo** de Plane llamado `NNN-slug`.
  Cada tarea `Txxx` de `tasks.md` = un **work item** dentro de ese módulo. El título del
  work item es `Txxx — <título de la tarea>` y su descripción incluye archivos afectados,
  criterio de aceptación y la ref a la spec/plan.
- **Vínculo bidireccional:** al crear el work item, su identificador (`<PREFIJO>-N`) se
  anota en la línea `- Plane: <PREFIJO>-N` de la tarea en `tasks.md`. Así los agentes de
  fase 4 saben qué work item actualizar sin volver a buscar por título.
- **Flujo de estados** (los agentes resuelven el ID del estado con `list_states` por nombre):
  - `task-breakdown` crea los work items en **Todo**.
  - `fastapi-implementer` mueve a **In Progress** al empezar una tarea.
  - `test-engineer` y `code-reviewer` comentan sus resultados en el work item.
  - `code-reviewer` mueve a **Done** si el veredicto es APROBADO; si es CAMBIOS REQUERIDOS,
    lo deja en **In Progress** y comenta los bloqueantes.
- **Degradación elegante:** si el MCP de Plane no está disponible, el agente **no se
  bloquea**: continúa con `tasks.md`, lo deja anotado y reporta que el espejo en Plane
  quedó pendiente. Plane nunca es un prerrequisito para implementar.

## 4. Convenciones de código

- Estructura **por dominio**, no por tipo de archivo (ver skill `fastapi-expert` §1).
- Una capa de servicio por dominio: routers finos, lógica en `service.py`.
- Dependencias de FastAPI para validación + DI; usar aliases `Annotated`.
- Errores de dominio como excepciones tipadas con `code`/`status_code`.
- `snake_case` para funciones/variables, `PascalCase` para clases y modelos Pydantic.
- Nada de imports relativos profundos: `from src.<dominio> import service as <dominio>_service`.

### 4.1 Despliegue y configuración (Docker)

El destino final de la app es un contenedor Docker. Esto impone reglas desde el día uno:

- **Toda configuración entra por variables de entorno** vía `pydantic-settings`
  (`BaseSettings`). Nunca hardcodear hosts, puertos, credenciales ni flags de entorno.
- Cada variable nueva se documenta en `.env.example` (sin valores reales).
- `src/main.py` expone **`GET /health`** (responde `200 {"status": "ok"}` sin tocar
  dependencias externas): lo usan el `HEALTHCHECK` del `Dockerfile` y los orquestadores.
- Recursos con ciclo de vida (DB engine, clientes HTTP) se abren/cierran en el `lifespan`
  para que el contenedor haga **graceful shutdown** (SIGTERM).
- La imagen corre `uvicorn src.main:app` como usuario **no-root** en el puerto 8000;
  el escalado horizontal es por réplicas de contenedor, no por workers dentro de la imagen.
- Si un plan introduce un servicio de apoyo (DB, cache, cola), se añade a `compose.yaml`
  con healthcheck y el plan debe decir cómo se ejecutan las migraciones en el despliegue.
- Logs a **stdout/stderr** (nunca a archivos): el runtime del contenedor los recolecta.

### 4.2 Base de datos (cuando un plan la introduzca)

Las convenciones completas viven en la skill `database-patterns`. Las innegociables:

- SQLAlchemy 2.0 **async** (`Mapped`/`mapped_column`) + PostgreSQL (`asyncpg`).
- Modelos ORM en `src/<dominio>/models.py`, separados de los schemas Pydantic; las
  responses usan `from_attributes`, nunca un modelo ORM crudo.
- Relaciones con `lazy="raise"` y `back_populates`; toda FK con `index=True` y
  `ondelete` explícito. Invariantes de negocio como constraints en la DB
  (`UniqueConstraint`/`CheckConstraint`), no solo en Pydantic.
- **Todo cambio de esquema es una migración Alembic** revisada y reversible;
  `create_all` solo en fixtures de test. Las migraciones corren como paso de release
  (antes de arrancar el contenedor), nunca en el `lifespan`.
- Una sesión por request vía DI; el **service** es dueño de la transacción y traduce
  `IntegrityError` a excepciones de dominio.

## 5. Definición de "Hecho" (Definition of Done)

Una tarea está hecha **solo si**:

1. Cumple su criterio de aceptación en `tasks.md`.
2. `uv run ruff check .` y `uv run ruff format --check .` pasan sin errores.
3. Hay tests que cubren el camino feliz y al menos un caso de error; `uv run pytest` pasa.
4. No hay `TODO`/`print`/credenciales hardcodeadas dejados atrás.
5. El código respeta la spec y el plan; cualquier desvío quedó documentado en `plan.md`.
6. Si la tarea añadió variables de entorno, dependencias de sistema o servicios de apoyo:
   `.env.example`, `Dockerfile` y `compose.yaml` quedaron coherentes con el cambio.

## 6. Comandos uv de referencia

```bash
uv sync                      # instalar/sincronizar dependencias del lock
uv add fastapi               # añadir dependencia de runtime
uv add --dev pytest ruff     # añadir dependencia de desarrollo
uv run uvicorn src.main:app --reload   # correr la app
uv run pytest                # tests
uv run ruff check . --fix    # lint con autofix
uv run ruff format .         # formato
```

> Regla: si necesitas un paquete, **`uv add`**. Nunca edites `pyproject.toml` a mano para
> dependencias salvo ajustar versiones ya presentes.

### 6.1 Comandos Docker de referencia

```bash
docker build -t agent-api .          # construir la imagen (requiere uv.lock → uv sync antes)
docker compose up --build            # levantar la app (y servicios de compose.yaml)
docker compose down                  # apagar
curl localhost:8000/health           # smoke test del contenedor
```

> Docker es el destino de despliegue, no el entorno de desarrollo: para desarrollar y
> testear se usa `uv run ...` local. Construir la imagen solo es exigible cuando una tarea
> toca despliegue/configuración (DoD §5.6) o al cerrar una feature.

## 7. Cómo deben comportarse los agentes

- **Lee la spec/plan/tasks antes de tocar código.** Si no existen para la feature pedida,
  detente y propón empezar por `/specify`.
- **Verifica el entorno antes de ejecutar código/tests por primera vez en la sesión:**
  corre `./scripts/check-env.sh`. Si sale con código ≠ 0, detente y reporta qué falta; si no
  hay `.venv`/`uv.lock`, corre `uv sync`. No improvises sobre un entorno roto.
- Prefiere herramientas dedicadas (Read/Edit/Grep) sobre shell.
- Cambios pequeños y verificables; corre lint y tests al terminar.
- Si una decisión es del usuario (stack alternativo, romper una regla de aquí), pregunta.
- No inventes endpoints, tablas ni librerías que no estén en el plan.

## 8. Sub-agents disponibles

Ver `.claude/agents/`. Resumen:

| Sub-agent             | Responsabilidad                                                |
| --------------------- | -------------------------------------------------------------- |
| `spec-writer`         | Redacta la especificación funcional (qué/por qué).             |
| `tech-planner`        | Diseña el plan técnico (arquitectura, datos, contratos).       |
| `task-breakdown`      | Descompone el plan en tareas atómicas y ordenadas.             |
| `fastapi-implementer` | Implementa tareas con FastAPI, uv y ruff.                      |
| `test-engineer`       | Escribe y ejecuta tests pytest.                                |
| `code-reviewer`       | Revisa calidad, lint, y cumplimiento de spec/plan.             |
