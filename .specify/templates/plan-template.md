# Plan técnico — [Nombre de la feature]

> Fase 2 (Plan). El CÓMO técnico. Firmas, contratos y pseudocódigo sí; cuerpos de funciones
> reales no. Todo traza a un requisito de la spec.

- **ID:** NNN-slug — ver `spec.md`
- **Estado:** Borrador | Aprobado

## 1. Resumen de la solución
Enfoque técnico en 3-5 líneas.

## 2. Arquitectura
Dominios/módulos afectados (estructura por dominio). Diagrama o lista de componentes.

```
src/
└── <dominio>/
    ├── router.py
    ├── schemas.py
    ├── service.py
    ├── dependencies.py
    └── exceptions.py
```

## 3. Modelo de datos
Entidades, campos, tipos y relaciones. Schemas Pydantic v2 y modelos de DB si aplica
(convenciones: skill `database-patterns`).

| Entidad | Campo | Tipo | Constraints | Notas |
| ------- | ----- | ---- | ----------- | ----- |

**Relaciones** (si hay DB): cardinalidad, `ondelete` y carga esperada por cada una.

| Relación | Cardinalidad | ondelete | Eager loading típico |
| -------- | ------------ | -------- | -------------------- |
| User→Post | 1-N | CASCADE | `selectinload` en listado |

**Índices y unicidad**: qué queries del plan los justifican.
**Migración**: qué crea/altera la migración Alembic de esta feature (si aplica).

## 4. Contratos de API
| Método | Ruta | Request | Response | Códigos | RF |
| ------ | ---- | ------- | -------- | ------- | -- |
| POST   | /... | Schema  | Schema   | 201/400 | RF1 |

## 5. Dependencias FastAPI
Validación, auth, DI necesarias (con `Annotated`).

## 6. Manejo de errores
| Excepción de dominio | code | status_code | Cuándo |
| -------------------- | ---- | ----------- | ------ |

## 7. Dependencias nuevas
Paquetes a instalar con `uv add` (NO ejecutar en esta fase).

- `uv add <pkg>` — para ...

## 8. Despliegue y configuración
Impacto en el contenedor Docker (destino final de la app, ver `CLAUDE.md` §4.1).

- **Variables de entorno nuevas:** nombre, propósito, default — añadir a `.env.example`.
- **Servicios de apoyo:** DB/cache/cola nuevos → entrada en `compose.yaml` con healthcheck.
- **Migraciones:** cómo y cuándo se ejecutan en el despliegue (si aplica).
- **Cambios a `Dockerfile`:** dependencias de sistema, puertos, etc. (normalmente ninguno).

## 9. Decisiones y trade-offs
- **Decisión:** ... — **Por qué:** ... — **Alternativa descartada:** ...

## 10. Riesgos / desconocidos técnicos
- ...

## 11. Trazabilidad spec → plan
Confirma que cada RF de la spec está cubierto. Marca huecos detectados en la spec.
