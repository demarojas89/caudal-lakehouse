# ADR-006 — Sinks disparados por Assets, con huella para no republicar

- **Estado:** retirado (2026-12-10)
- **Fecha:** 2026-12-03 (Fase 6)
- **Referencias:** [diseño, secciones 6.3 y 7.3](../superpowers/specs/2026-12-02-caudal-lakehouse-design.md), [notas de la Fase 6](notas-fase6.md)

> **Retirado el 2026-12-10.** Los sinks se quitaron del proyecto: termina en la capa gold y el dashboard, y el foco pasó a llevar el lakehouse a AWS con Terraform. Se borraron los sinks, la dead letter, la huella, `ducto run sink` y los DAGs de sink. Ver el [diseño de la migración](../superpowers/specs/2026-12-10-aws-athena-terraform-design.md). El resto de este ADR queda como registro de lo que se decidió.

## Contexto

Los sinks publican gold hacia afuera (API de un partner, Parquet en un bucket). dbt reconstruye gold con cualquier bronze nuevo (el BCRA llega todos los días hábiles), así que los Assets `gold.*` se emiten aunque los datos no cambien.

## Decisión

- Los sinks se disparan **siempre por Assets**, nunca por cron: el YAML de un sink no tiene `schedule`.
- Antes de publicar, el motor calcula una **huella**: filas + suma de hashes de lo que publicaría (con los `FLOAT`/`DOUBLE` a 12 cifras significativas, porque dbt los recalcula con ruido en el último bit) + la configuración del sink y de su conexión. Si es igual a la última publicada, la corrida queda `skipped`.
- Envío **al menos una vez**: un lote que falla va a `dead_letter` y el motor sigue; la corrida queda `failed`, la huella no se guarda y el próximo disparo reenvía todo. El receptor deduplica por clave natural.

## Consecuencias

- El partner recibe un reporte solo cuando cambia algo.
- Un partner que espere un envío diario aunque no haya cambios no lo recibe (se ve como `skipped` en `runs`).
- Después de una falla parcial puede haber duplicados en el receptor.
