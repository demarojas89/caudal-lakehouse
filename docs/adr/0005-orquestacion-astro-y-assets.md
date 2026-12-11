# ADR-005 — Airflow 3 con Astro CLI, DAGs generados y encadenados por Assets

- **Estado:** aceptado; modificado el 2026-12-10: ya no hay DAGs de sink; los Assets `gold.*` se siguen publicando, sin consumidores ([ADR-006](0006-sinks-por-assets-y-huella.md))
- **Fecha:** 2026-12-02 (diseño), implementado en la Fase 5
- **Referencias:** [diseño, secciones 4.4 y 8](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 5](notas-fase5.md)

## Contexto

La orquestación tiene que correr en local con poca memoria y migrar después a Astro (nube). Los pipelines se declaran en YAML, así que los DAGs no deberían escribirse a mano.

## Decisión

- Proyecto Astro en `orchestration/`: un DAG por source (`ducto__source__<nombre>`, con el `schedule` del YAML) y por sink (`ducto__sink__<nombre>`), generados leyendo `pipelines/` con PyYAML.
- Airflow **no importa** `ducto`: lo invoca por CLI (`--json`) desde un venv propio de la imagen.
- La cadena es por **Assets**: una carga con filas nuevas emite `bronze.<tabla>`, que dispara `caudal_transform` (dbt con Cosmos); este publica `gold.<modelo>`, que dispara los sinks. Sin filas nuevas, la tarea queda `skipped` y no emite nada.
- `max_active_runs=1` en todos los DAGs y una tarea dbt por vez (`CAUDAL_DBT_MAX_TASKS`), por la memoria de la máquina.
- MinIO y Lakekeeper quedan en un compose separado; los contenedores de Airflow se unen a su red.

## Consecuencias

- Un YAML nuevo + `scripts/orquestacion/preparar.sh` alcanza para que aparezca su DAG.
- Un cambio en `ducto` o en dependencias exige `astro dev restart`.
- Dos comandos de arranque (compose y Astro), unificados en `scripts/dev/levantar.sh`.
