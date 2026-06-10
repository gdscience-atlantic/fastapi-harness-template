---
description: "Muestra o actualiza las reglas del proyecto (CLAUDE.md) — la constitución del flujo SDD."
argument-hint: "[cambio o regla a revisar/añadir]"
---

`CLAUDE.md` es la constitución de este proyecto: stack, flujo SDD, convenciones y Definition
of Done. Es la fuente de verdad que siguen todos los sub-agents.

Petición: **$ARGUMENTS**

- Si $ARGUMENTS está vacío: lee `CLAUDE.md` y resume las reglas vigentes (stack, las 4 fases,
  convenciones y DoD).
- Si pido un cambio: lee `CLAUDE.md`, propón la edición mínima y coherente, y al aplicarla
  revisa si algún sub-agent (`.claude/agents/`) o command (`.claude/commands/`) necesita
  ajustarse para seguir alineado. Señala cualquier inconsistencia que introduzca el cambio.

Nunca cambies el stack base (Python/FastAPI/uv/ruff) ni saltes fases del flujo sin que yo
lo confirme explícitamente.
