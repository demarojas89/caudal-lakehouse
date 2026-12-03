# orchestration/ — proyecto Astro (Airflow 3)

Un DAG por source de `pipelines/sources/` y un DAG `caudal_transform` (dbt con Cosmos) que se
dispara por los Assets de bronze y publica los Assets `gold.*`. Un DAG por sink de `pipelines/sinks/`
(`ducto__sink__<nombre>`), disparado por los Assets gold de su `depends_on` (todos), con
`max_active_runs=1`; si el contenido no cambió desde la última publicación, la tarea `publish`
queda `skipped`. Ver los planes de la [Fase 5](../docs/superpowers/plans/2026-12-03-fase5-orquestacion-astro.md)
y la [Fase 6](../docs/superpowers/plans/2026-12-03-fase6-sinks.md).

Levantar todo desde la raíz del repo:

```bash
bash scripts/dev/levantar.sh
```

`include/caudal/` es una copia del repo (wheel de ducto, lock, pipelines, profiles, transform)
que genera `scripts/orquestacion/preparar.sh`: no se edita a mano ni se commitea.
