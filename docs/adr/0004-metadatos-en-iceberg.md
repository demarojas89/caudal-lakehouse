# ADR-004 — Metadatos del motor en Iceberg (`ducto_meta`)

- **Estado:** aceptado; modificado el 2026-12-10: `dead_letter` y la huella de los sinks se retiraron con los sinks ([ADR-006](0006-sinks-por-assets-y-huella.md)); quedan `state` y `runs`
- **Fecha:** 2026-12-02 (diseño), implementado en las fases 2 y 6
- **Referencias:** [diseño, sección 6.2](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 2](notas-fase2.md), [Fase 6](notas-fase6.md)

## Contexto

El motor necesita guardar el estado incremental de cada source y sink, el registro de corridas y los lotes que no se pudieron entregar. Las opciones eran archivos JSON en S3, una base relacional aparte o tablas en el propio lakehouse.

## Decisión

Tres tablas Iceberg en el namespace de metadatos del perfil (`ducto_meta` en local): `state` (append-only; el vigente es la fila más nueva), `runs` (estado `success`, `failed` o `skipped`, filas, error) y `dead_letter` (payload de los lotes rechazados). El estado se guarda **después** del commit de los datos.

## Consecuencias

- Sin otra base de datos: los metadatos viajan con el lakehouse y se consultan con el mismo SQL (la página de salud del dashboard lee `runs`).
- Si la escritura de datos falla, el estado no avanza y la próxima corrida reintenta (al menos una vez).
- Los tests de integración usan un namespace propio por test como `meta_namespace`.
