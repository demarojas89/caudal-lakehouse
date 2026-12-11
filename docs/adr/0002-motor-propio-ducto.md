# ADR-002 — Motor de ingesta y egreso propio (`ducto`)

- **Estado:** aceptado; modificado el 2026-12-10: el egreso (sinks) se retiró y `ducto` es solo de ingesta, con `connection` y `source` (ver [ADR-006](0006-sinks-por-assets-y-huella.md))
- **Fecha:** 2026-12-02 (diseño), implementado en las fases 2, 3 y 6
- **Referencias:** [diseño, secciones 4.1, 6 y 6.3](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 2](notas-fase2.md), [Fase 3](notas-fase3.md), [Fase 6](notas-fase6.md)

## Contexto

El proyecto quiere mostrar ingesta y egreso **declarativos**: agregar una fuente debería ser escribir un YAML, no código. Las alternativas eran adoptar una herramienta existente (dlt, Meltano/Singer, Airbyte) o escribir un motor propio chico.

## Decisión

Un motor propio, `ducto`, con tres tipos de recurso en YAML (`connection`, `source`, `sink`) validados con Pydantic y exportados como JSON Schema. El alcance de los conectores es fijo (spec 6.3): `file` (CSV, JSON o JSONL desde un bucket de llegada), `rest_api` (paginación `page`/`offset`/`cursor`, auth `none`/`api_key`/`bearer`, reintentos, incremental con `lookback`) y los sinks `rest_api` y `file`. Un tipo nuevo se registra en `CONNECTION_TYPES`/`SOURCE_TYPES`/`SINK_TYPES` y con `@register`.

## Consecuencias

- El valor de portfolio está en el diseño del motor (spec, estado, incremental, dead letter), no en configurar una herramienta.
- El costo es mantenerlo: por eso el alcance fijo y el test que rechaza hosts, puertos y rutas locales en el código.
- La extensión de la Fase 9 (renovables) mide la promesa: una fuente nueva sin líneas nuevas de Python en `ducto/`.

## Alternativas descartadas

- **dlt:** muy cercano en espíritu, pero el aprendizaje buscado era construir ese núcleo.
- **Airbyte/Meltano:** infraestructura pesada para la máquina de desarrollo (8 GB) y menos control sobre el estado y el formato de bronze.
