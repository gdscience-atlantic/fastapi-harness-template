---
description: "Fase 3 SDD — descompone el plan en tareas atómicas, ordenadas y testeables."
argument-hint: "<NNN-slug | descripción para localizar la feature>"
---

Estás en la **fase 3 (Tareas)** del flujo Spec-Driven Development.

Feature objetivo: **$ARGUMENTS**

1. Localiza la carpeta `specs/NNN-slug/` (si es ambiguo, lista `specs/` y pregúntame).
2. Verifica que existe `plan.md`. Si falta, detente y dime que hay que correr `/plan`.
3. Lanza el sub-agent `task-breakdown` para producir `specs/NNN-slug/tasks.md`:
   tareas `T001..` ordenadas por dependencia, con `[P]` para las paralelizables, archivos
   afectados, criterio de aceptación y puntero al plan/spec. Incluye tareas de testing y,
   como primera tarea, los `uv add` previstos en el plan.

Al terminar, muéstrame la ruta, el número de tareas y recuérdame que sigue `/implement`.
