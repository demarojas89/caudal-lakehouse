# Notas de la Fase 5 — orquestación con Astro

Registro de decisiones y resultados de la Fase 5 ([plan](../superpowers/plans/2026-12-03-fase5-orquestacion-astro.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Versiones

| Pieza | Versión |
|---|---|
| Astro CLI | 1.48.0 |
| Astro Runtime | `astrocrpublic.azurecr.io/runtime:3.4-1` (Airflow 3.4.0, Python 3.14.10) |
| astronomer-cosmos | 1.16.0 (entorno de Airflow) |
| uv (en la imagen) | `ghcr.io/astral-sh/uv:0.13.12` |
| ducto + dbt | venv propio `/opt/caudal_venv`, Python 3.12.16, versiones de `uv.lock` |

## Cómo quedó

```bash
bash scripts/dev/levantar.sh     # compose (MinIO, Lakekeeper, API simulada) + bootstrap + preparar + astro dev start
cd orchestration && astro dev pytest --env ../.env   # tests de los DAGs dentro del contenedor
```

- **Un DAG por source** (`ducto__source__<nombre>`), generado desde `pipelines/sources/*.yaml`: schedule del YAML, `catchup=False`, `max_active_runs=1`, una tarea `ingest` que corre `ducto run source <nombre> --json` y publica el Asset `bronze.<tabla>`.
- **`caudal_transform`**: se dispara con cualquier Asset de bronze (OR), corre dbt con Cosmos (una tarea `run` + `test` por modelo) y termina en `publicar_gold`, que emite un Asset `gold.<modelo>` por cada modelo gold renderizado. La Fase 6 engancha los sinks ahí.
- La UI queda en `http://orchestration.localhost:6563` (proxy de Astro) o en `localhost:8080`.

## Decisiones tomadas durante la fase

1. **Dos entornos en la imagen.** El runtime trae Python 3.14 y el proyecto está probado en 3.12: `ducto` y dbt van en `/opt/caudal_venv`, instalado con `uv` desde `uv export`. Airflow los llama por subprocess; Cosmos usa ese `dbt`. *Costo si es incorrecto:* una imagen un poco más grande (Python 3.12 extra).
2. **`include/caudal/` es una copia generada.** El contexto de build de Astro es `orchestration/`; `scripts/orquestacion/preparar.sh` copia el wheel de `ducto`, el lock, `pipelines/`, `profiles/` y `transform/`. Astro monta `include/` en desarrollo: un YAML nuevo + `preparar.sh` alcanza (el DAG apareció en ~30 s); un cambio en `ducto` o en dependencias requiere `astro dev restart`. *Costo si es incorrecto:* olvidarse de correr `preparar.sh` deja a Airflow con una copia vieja (`levantar.sh` lo corre siempre).
3. **El venv va en `/opt`**, no bajo `/usr/local/airflow` (que Astro monta por partes). *Costo:* nulo.
4. **Sin filas nuevas, la tarea queda `skipped`** y no emite el Asset: el CSV anual de producción no dispara dbt todos los días. `ducto run source` ganó `--json` para esto.
5. **Assets por nombre** (`Asset(name="bronze.x")`, la URI queda igual al nombre). La emisión automática de Cosmos está apagada (`emit_datasets=False`): sus URIs dependen del perfil (`:memory:` en DuckDB).
6. **`CAUDAL_DBT_EXCLUDE`** (`.env`, por defecto `tag:eia+`) se pasa a Cosmos: sin clave de la EIA, la valorización no se renderiza ni se publica como Asset.
7. **Red:** los contenedores de Airflow se unen a `caudal-local_default`; `docker-compose.override.yml` pisa `ICEBERG_CATALOG_URI` (`http://lakekeeper:8181/catalog`) y `MOCK_API_URL` (`http://mock-api:8000`), que desde WSL apuntan a `localhost`.
8. **Tests de DAGs dentro del contenedor** (`astro dev pytest`): inicializan la base de metadata (`initdb`) porque Cosmos guarda la caché de `dbt ls` en Variables, y leen `dagbag.dags` en lugar de `get_dag` (que consulta la base).
9. **El generador de DAGs no importa `ducto`**: lee los YAML con PyYAML (`include/caudal_orq/plan.py`), porque `ducto` no está en el entorno de Airflow. La validación completa sigue siendo `ducto validate`.

## Verificación de punta a punta (2026-12-03)

| Prueba | Resultado |
|---|---|
| `ducto validate`, `state show` y `dbt debug` desde el contenedor | OK (catálogo y S3 alcanzables por la red del compose) |
| `dags test ducto__source__bcra_tipo_cambio_a3500` | `success`, 6 filas |
| Despausar BCRA y `caudal_transform`, disparar BCRA | BCRA `success` en ~5 s → `caudal_transform` `asset_triggered` `success` en 51 s (46 tareas) → 8 eventos `gold.*` |
| Dos corridas de BCRA seguidas | dos corridas de `caudal_transform`, una después de la otra (`max_active_runs=1`) |
| `dags test ducto__source__energia_produccion_pozos` (sin CSV nuevos) | `ingest` `skipped`, 0 eventos del Asset, ninguna corrida nueva de dbt |
| YAML nuevo (`bcra_demo`) + `preparar.sh` | DAG `ducto__source__bcra_demo` en ~30 s; al borrar el YAML queda `is_stale` y pausado |

Al despausar un DAG de source, Airflow crea enseguida la corrida programada más reciente (por eso hubo una corrida `scheduled` de BCRA además de la manual).

Memoria con todo arriba (`docker stats`): scheduler 1,2 GiB (incluye dbt mientras corre), api-server 0,36 GiB, MinIO 0,43 GiB, resto < 0,2 GiB cada uno. WSL quedó con ~4 GiB disponibles de 7,8.

10. **Revisión final** (subagente revisor): sin hallazgos críticos ni importantes según el revisor. Se corrigieron dos menores por su efecto: una salida JSON inesperada de `ducto` con código 0 ahora falla la tarea (antes la habría dado por "sin datos" en silencio), y `ingest` tiene `execution_timeout` (60 min, `CAUDAL_INGEST_TIMEOUT_MIN`), para que una corrida colgada no bloquee el source.

## Pendiente

- Las sources de la EIA tienen DAG pero quedan pausadas hasta cargar `EIA_API_KEY`; después, sacar `tag:eia+` de `CAUDAL_DBT_EXCLUDE`.
- `include/` se monta con el uid del usuario de WSL (1000) y el contenedor corre como `astro` (50000): dbt no puede escribir `target/` ni `logs/` ahí. Cosmos trabaja sobre una copia temporal, así que no afecta a los DAGs; sí a quien corra `dbt` a mano dentro del contenedor (usar `--log-path /tmp/...`).
- **Falla parcial sin evento de Asset:** si un source `file` carga un archivo y falla con el siguiente, las filas ya commiteadas en bronze no emiten evento. Se corrige sola con el próximo evento de cualquier bronze (dbt corre todo el proyecto). Revisar en la Fase 6 si algún sink depende de eso.
- **Redacción de secretos con caracteres reservados** (código de la Fase 3): `HttpClient.redact` compara el secreto crudo con la URL codificada; una clave con `+`, `/` o `=` no se redactaría en el mensaje de error, que ahora llega al log de Airflow. Las claves actuales no tienen esos caracteres.
- Menores diferidos de la revisión: el filtro de modelos gold usa la ruta del archivo en lugar del `fqn`; `reduce` sin sources rompe el import de `caudal_transform`; los tests fijan la cantidad actual de sources; la caché de `uv` queda en la imagen; el lock va sin hashes; `levantar.sh` reconstruye la imagen siempre.
