# Decisiones de arquitectura

Para una lectura de corrido, las doce decisiones principales están resumidas en [Decisiones clave](../06-decisiones-clave.md), dentro de la [documentación](../README.md). Los ADRs registran las decisiones que más condicionan el proyecto; las **notas de cada fase** guardan el detalle (decisiones menores, mediciones, verificaciones y pendientes). El diseño completo está en [`docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md`](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md).

| ADR | Decisión |
|---|---|
| [001](0001-escritura-iceberg.md) | dbt-duckdb escribe Iceberg directo (plan A), con la materialización propia `iceberg_table` |
| [002](0002-motor-propio-ducto.md) | Motor de ingesta propio, `ducto`, con alcance de conectores fijo (el egreso se retiró el 2026-12-10) |
| [003](0003-catalogo-rest-lakekeeper.md) | Catálogo Iceberg REST con Lakekeeper |
| [004](0004-metadatos-en-iceberg.md) | Estado y corridas como tablas Iceberg (`ducto_meta`) |
| [005](0005-orquestacion-astro-y-assets.md) | Airflow 3 con Astro CLI, DAGs generados desde YAML y encadenados por Assets |
| [006](0006-sinks-por-assets-y-huella.md) | ~~Sinks disparados por Assets, con huella para no republicar~~ (retirado el 2026-12-10) |
| [007](0007-dashboard-con-snapshot-manual.md) | Dashboard Evidence en GitHub Pages desde un snapshot versionado y manual |
| [008](0008-ci-sin-iceberg.md) | CI sin infraestructura, con dbt sobre fixtures (target `ci`) |

## Notas de fase

[PoC (fases 0-1)](notas-poc-fase0-1.md) · [Fase 2](notas-fase2.md) · [Fase 3](notas-fase3.md) · [Fase 4](notas-fase4.md) · [Fase 5](notas-fase5.md) · [Fase 6](notas-fase6.md) · [Fase 7](notas-fase7.md) · [Fase 8](notas-fase8.md) · [Fase 9](notas-fase9.md) · [Fase 10](notas-fase10.md) · [Portabilidad y GitHub](notas-portabilidad.md)
