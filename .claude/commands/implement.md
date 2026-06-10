---
description: "Fase 4 SDD — implementa las tareas con FastAPI/uv/ruff, añade tests y revisa."
argument-hint: "<NNN-slug> [Txxx | rango de tareas opcional]"
---

Estás en la **fase 4 (Implementación)** del flujo Spec-Driven Development.

Objetivo: **$ARGUMENTS**

0. **Verifica el entorno primero.** Ejecuta `./scripts/check-env.sh`. Si sale con código
   distinto de 0 (falta algo obligatorio como `uv`), **detente** y muéstrame la salida con la
   instrucción de instalación; no implementes con el entorno roto. Si todavía no existe
   `.venv`/`uv.lock`, corre `uv sync` antes de seguir.
1. Localiza `specs/NNN-slug/` y verifica que existen `spec.md`, `plan.md` y `tasks.md`.
   Si falta `tasks.md`, detente y dime que hay que correr `/tasks`.
2. Determina qué tareas implementar: las indicadas en $ARGUMENTS, o las pendientes (`[ ]`)
   en orden si no se especifica. Respeta las dependencias entre tareas.
3. Para el lote de tareas, orquesta los sub-agents en este orden:
   a. `fastapi-implementer` → implementa el código (estructura por dominio, `uv add` para
      deps nuevas, `ruff format`/`ruff check --fix`), y marca tareas `[x]` en `tasks.md`.
   b. `test-engineer` → escribe y corre los tests (`uv run pytest`). Si encuentra bugs,
      vuelve al implementer.
   c. `code-reviewer` → verifica DoD (`CLAUDE.md` §5): ruff, tipos, tests, cumplimiento de
      spec/plan y convenciones. Veredicto APROBADO / CAMBIOS REQUERIDOS.
4. Itera implementer↔tests↔review hasta que el reviewer apruebe.

Al terminar, resume: tareas completadas, estado de `uv run pytest` y `uv run ruff check .`,
y el veredicto del review. No declares la feature "hecha" sin review APROBADO.
