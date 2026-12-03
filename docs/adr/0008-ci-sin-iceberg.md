# ADR-008 — CI sin infraestructura (dbt con target `ci`)

- **Estado:** aceptado
- **Fecha:** 2026-12-02 (diseño), implementado en las fases 4 y 8
- **Referencias:** [diseño, sección 10](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 4](notas-fase4.md), [Fase 8](notas-fase8.md)

## Contexto

La CI de GitHub Actions corre en cada PR. Levantar MinIO, Lakekeeper y la API simulada en cada corrida sería lento y frágil.

## Decisión

- La CI corre solo lo que no necesita servicios: ruff (lint y formato), tests unitarios (incluido el anti-hardcoding y los generadores de DAGs), `ducto validate`, `ducto schema --check` y `dbt build --target ci`.
- El target `ci` de dbt lee fixtures de bronze (`transform/seeds/ci/`) en un archivo DuckDB local; la materialización `iceberg_table` funciona igual sobre DuckDB.
- La lectura y escritura real de Iceberg se cubre con los tests de integración (`pytest -m integration`), que corren en local con el compose arriba.

## Consecuencias

- La CI tarda minutos y no tiene secretos.
- Un problema que solo aparece con Iceberg real (por ejemplo, del catálogo REST) no lo detecta la CI.
- Una fuente nueva que se use en dbt necesita su fixture en `transform/seeds/ci/`.
