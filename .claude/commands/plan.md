---
description: "Fase 2 SDD — genera el plan técnico (arquitectura, datos, contratos) desde la spec."
argument-hint: "<NNN-slug | descripción para localizar la feature>"
---

Estás en la **fase 2 (Plan técnico)** del flujo Spec-Driven Development.

Feature objetivo: **$ARGUMENTS**

1. Localiza la carpeta `specs/NNN-slug/` correspondiente (si $ARGUMENTS está vacío o es
   ambiguo, lista las features en `specs/` y pídeme cuál).
2. Verifica que `spec.md` existe y no tiene `[NECESITA ACLARACIÓN]` sin resolver. Si los
   tiene, detente y dime que hay que cerrar la spec antes (`/specify`).
3. **Gate de validación técnica (CLAUDE.md §3):** si la feature introduce/cambia una
   librería o framework, o integra con la auth/protocolo de un sistema externo (OAuth/OIDC,
   proveedores de identidad, APIs de terceros, clientes/agentes externos), lanza ANTES el
   sub-agent `tech-researcher` para verificar la versión actual de las librerías
   (`./scripts/check-lib.sh`), su API real (introspección) y los gotchas reales (web).
   Pásale esos hallazgos al `tech-planner` (el planner no tiene acceso web) para que decida
   el stack **con evidencia**, no de memoria.
4. Lanza el sub-agent `tech-planner` para producir `specs/NNN-slug/plan.md` con arquitectura,
   modelo de datos, contratos de API, dependencias FastAPI, manejo de errores, deps a
   instalar con `uv add` y decisiones/trade-offs. Sin código de implementación. Debe
   incorporar los hallazgos del `tech-researcher` (si se ejecutó) y dejar registrados los
   riesgos que aún requieran una prueba real.

Al terminar, muéstrame la ruta, un resumen de la arquitectura y recuérdame que sigue `/tasks`.
