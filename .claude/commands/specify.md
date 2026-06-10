---
description: "Fase 1 SDD — crea la especificación funcional de una feature (qué y por qué)."
argument-hint: "<descripción de la feature>"
---

Estás en la **fase 1 (Especificación)** del flujo Spec-Driven Development.

Feature solicitada: **$ARGUMENTS**

Delega en el sub-agent `spec-writer` para producir `specs/NNN-slug/spec.md`:

1. Lanza el sub-agent `spec-writer` con la descripción de la feature.
2. El sub-agent debe calcular el siguiente `NNN` de 3 dígitos mirando `specs/`, elegir un
   `slug` en kebab-case, y redactar la spec usando `.specify/templates/spec-template.md`.
3. La spec NO debe contener decisiones técnicas (ni FastAPI, ni endpoints, ni tablas).

Al terminar, muéstrame: la ruta del archivo, un resumen breve y los `[NECESITA ACLARACIÓN]`
pendientes. Recuérdame que el siguiente paso es `/plan` una vez aprobada la spec.

Si no se pasó descripción en $ARGUMENTS, pídeme la feature antes de continuar.
