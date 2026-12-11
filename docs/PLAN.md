# caudal-lakehouse — Roadmap

- **Diseño aprobado:** [`docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md`](superpowers/specs/2026-12-02-caudal-lakehouse-design.md)
- **Regla:** cada fase tiene un plan detallado (TDD, tarea por tarea) en `docs/superpowers/plans/`. Ese plan se escribe **al empezar la fase**, porque las fases 2 a 7 dependen del resultado de la Fase 1 (plan A o B de escritura Iceberg).

| # | Fase | Entregable | Criterio de aceptación | Depende de | Plan detallado |
|---|---|---|---|---|---|
| 0 | ✅ **Entorno** | WSL2 + Docker Desktop + `uv` + Astro CLI; repo en el filesystem Linux; MinIO + Lakekeeper levantados | `docker run hello-world`, `uv --version` y `astro version` funcionan en Ubuntu; el smoke test crea y lista una tabla Iceberg | — | [fase 0-1](superpowers/plans/2026-12-02-fase0-1-entorno-y-poc-iceberg.md) |
| 1 | ✅ **Prueba de concepto Iceberg** | Bronze escrito con PyIceberg; dbt-duckdb lee bronze y materializa silver (incremental con rectificación) en Iceberg | Los tests de integración de la PoC pasan y queda **ADR-001** con la decisión plan A / B / C | 0 | [fase 0-1](superpowers/plans/2026-12-02-fase0-1-entorno-y-poc-iceberg.md) |
| 2 | ✅ **Núcleo ducto + conector `file`** | Spec Pydantic + JSON Schema, CLI (`validate`, `run source`, `list`, `state`), perfiles `local`/`aws`, landing, escritor bronze, `ducto_meta.state` y `runs`, conector `file` | Una ingesta de los CSV de producción (desde 2018) termina en bronze; re-ejecutar no duplica en silver; el test anti-hardcoding pasa | 1 | [fase 2](superpowers/plans/2026-12-02-fase2-nucleo-ducto-conector-file.md) |
| 3 | ✅ **Conector `rest_api` + API simulada** | Paginación `page`, `offset` y `cursor` (incluye `Link`); auth `none`, `api_key` y `bearer`; reintentos; API simulada; sources BCRA (A 3500) y EIA (Brent, Henry Hub) | Las tres paginaciones probadas contra la API simulada; BCRA y EIA cargan a bronze de forma incremental | 2 | [fase 3](superpowers/plans/2026-12-03-fase3-conector-rest-api.md) |
| 4 | ✅ **dbt silver → gold** | Modelos de la sección 7.2 del diseño, con tests, contratos y supuestos documentados | `dbt build` en verde (local con Iceberg y target `ci` con fixtures) | 1, 2, 3 | [fase 4](superpowers/plans/2026-12-03-fase4-dbt-silver-gold.md) |
| 5 | ✅ **Orquestación (Astro)** | Proyecto Astro, generador de DAGs desde YAML, Cosmos, Assets, `max_active_runs=1` | `astro dev start` levanta todo; agregar un YAML crea un DAG; la cadena source → dbt → gold se dispara sola | 2, 4 | [fase 5](superpowers/plans/2026-12-03-fase5-orquestacion-astro.md) |
| 6 | ~~**Sinks**~~ retirado (2026-12-10) | Sinks `rest_api` (con dead letter) y `file`, disparados por Assets. Se quitaron en la parte A de la migración a AWS ([diseño](superpowers/specs/2026-12-10-aws-athena-terraform-design.md), [ADR-006](adr/0006-sinks-por-assets-y-huella.md)) | — | 4, 5 | [fase 6](superpowers/plans/2026-12-03-fase6-sinks.md) |
| 7 | ✅ **Evidence** | Dashboard (producción, valorización, declinación, salud del pipeline), comando de snapshot manual, publicación en GitHub Pages | El sitio público muestra las 4 páginas con el snapshot commiteado | 4 | [fase 7](superpowers/plans/2026-12-03-fase7-evidence.md) |
| 8 | ✅ **CI y documentación** | GitHub Actions (`ruff`, unit, `ducto validate`, dbt target `ci`), README, guía "agregar una fuente en 5 minutos", ADRs | Un PR corre todo en verde; alguien levanta el proyecto siguiendo solo el README | 2–7 | [fase 8](superpowers/plans/2026-12-03-fase8-ci-y-documentacion.md) |
| 9 | ✅ **Extensión demo: renovables** | Fuente Open-Meteo **solo con YAML** (más modelos dbt si se quieren mostrar) | Cero líneas de Python nuevas en `ducto/` para la ingesta | 3, 5 | [fase 9](superpowers/plans/2026-12-03-fase9-renovables.md) |
| 10 | ◐ **Nube** (10a hecha sin cuenta; 10b reemplazada por las partes A–E) | Resolver de secretos AWS y auth SigV4 (10a). El resto pasó al [diseño de la migración a AWS](superpowers/specs/2026-12-10-aws-athena-terraform-design.md) | — | todo | [fase 10](superpowers/plans/2026-12-03-fase10-nube.md) |
| A | ✅ **Sin sinks** | Sinks, dead letter, huella, `run sink`, DAGs de sink y receptor de la API simulada borrados; ADR-006 retirado | `ducto validate` sin sinks; CI en verde | — | [parte A](superpowers/plans/2026-12-10-parte-a-sin-sinks.md) |
| B | **Base en AWS** | Herramientas y MCP en WSL; Terraform: estado remoto, S3, Glue, Athena, IAM, Parameter Store, presupuesto, OIDC de GitHub | `terraform plan` sin cambios después del `apply` | — | (al empezar) |
| C | **Lakehouse en AWS** | PyIceberg contra Glue, dbt-athena (Athena v3), recarga de datos, integración contra AWS; se retiran MinIO, Lakekeeper, DuckDB y la PoC | `dbt build` en Athena en verde con los datos reales | A, B | (al empezar) |
| D | **CI, dashboard y documentación** | CI (PR sin AWS, `main` con Athena por OIDC), snapshot y consultas sobre Athena, docs y ADRs | CI en verde en `main`; dashboard publicado desde Athena | C | (al empezar) |
| E | **Astro en la nube** | Terraform de Astro (deployment, rol IAM con workload identity, horario para dormir), `astro deploy`, corrida real y `destroy` | La cadena corre en Astro contra AWS durante la prueba gratuita | C, D | (al empezar) |

## Puntos de decisión

- **Fin de la Fase 1 — decidido: plan A** ([ADR-001](adr/0001-escritura-iceberg.md)). Fases 0 y 1 completas el 2026-12-02.
- **Fin de la Fase 1 (contexto):** ADR-001 elige entre tres caminos, y los planes de las fases 2, 4 y 6 se escriben en consecuencia:
  - **Plan A:** dbt-duckdb escribe Iceberg directo.
  - **Plan B:** DuckDB materializa y PyIceberg registra en Iceberg.
  - **Plan C:** gold queda en DuckDB/Parquet e Iceberg solo en bronze y silver.
- **Fase 0:** se decide si MinIO y Lakekeeper entran en el `docker-compose.override.yml` de Astro o quedan en un compose separado. Se resuelve en la Fase 5 y queda anotado en el README.
