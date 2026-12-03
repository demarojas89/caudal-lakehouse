# Notas de la Fase 9 — renovables con Open-Meteo, solo YAML

Registro de decisiones y resultados de la Fase 9 ([plan](../superpowers/plans/2026-12-03-fase9-renovables.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Criterio de aceptación

**Cero líneas nuevas de Python en `ducto/` para la ingesta:** `git diff 84d9c42..HEAD -- ducto/` está vacío. La fuente son dos archivos:

- `pipelines/connections/open_meteo.yaml` (API de archivo, sin clave, 1 pedido por segundo).
- `pipelines/sources/open_meteo_clima_diario.yaml` (4 sitios en un pedido, `records_path: "$[*]"`, `end_date: {{ run.date }}`, semanal).

## Cómo quedó

- **Bronze** `bronze.open_meteo__clima_diario`: un registro por sitio y carga; `daily` (las series como arreglos) queda como texto JSON porque el motor ya aplana objetos anidados a texto.
- **Silver** `sitios_renovables` (los 4 sitios, `values`) y `clima_renovables_diario` (incremental `merge` por sitio y fecha; `json_transform` + `unnest` en paralelo; el sitio sale de la coordenada pedida más cercana, tolerancia 0,25°).
- **Gold** `mart_renovables_mensual` con contrato: radiación media y total, viento a 100 m medio y máximo, temperatura media y días con dato, por sitio y mes.
- **Dashboard:** página *Recurso renovable* (series mensuales y estacionalidad) y tabla `renovables_mensual` en el snapshot.
- **Fixture `ci`** `transform/seeds/ci/open_meteo__clima_diario.csv` con dos cargas (la segunda con un día nuevo sin dato y un valor corregido).

## Decisiones tomadas durante la fase

1. **Sitios:** eólicos Rawson (Chubut) y Bahía Blanca (Buenos Aires); solares Cauchari (Jujuy) y Ullum (San Juan). Coordenadas aproximadas de parques existentes, repetidas en el YAML y en `sitios_renovables.sql` (comentado en los dos).
2. **Ventana completa semanal, sin incremental:** la respuesta no trae un campo escalar de fecha para el watermark de `ducto`. Cada corrida baja ~380 KB (4 sitios × ~3300 días) y silver se queda con la última carga de cada sitio. *Costo:* ~20 MB/año de bronze repetido. Agregar al motor un incremental "por ventana sin watermark de registros" sería Python nuevo, contra el criterio de la fase.
3. **Asignación por cercanía**, no por orden: Open-Meteo omite `location_id` en el primer objeto de la lista. Un registro que no cae cerca de ningún sitio rompe el test `not_null` de `sitio` (no se pierde en silencio).
4. **Sitios en un modelo `values`, no en un seed:** los seeds usan la materialización `table`, que el catálogo REST no soporta (ver `CLAUDE.md`).
5. **Recurso, no energía:** sin capacidad instalada ni curvas de potencia, el mart no estima generación; la página lo aclara.
6. **Tests que fijaban "4 sources"** (`test_cli_validate_ok`, `test_source_dags_del_repo`) ahora cuentan los YAML del repo; el de DAGs en el contenedor incluye el source nuevo (menor diferido de la Fase 5).
7. **`dbt build --target ci` necesita `dbt seed` antes** (los seeds no son ancestros de las fuentes): con el fixture nuevo, el orden de un build sobre una base vacía dejó de salir bien por casualidad. Corregido en la CI y la documentación (ver notas de la Fase 8).

## Datos reales

| Sitio | Tecnología | Meses | Radiación media (MJ/m²·día) | Viento 100 m medio (km/h) |
|---|---|---|---|---|
| Bahía Blanca | eólica | 108 | 17,4 | 25,2 |
| Cauchari | solar | 108 | 26,0 | 15,9 |
| Rawson | eólica | 108 | 17,2 | 28,6 |
| Ullum | solar | 108 | 20,4 | 11,8 |

Cauchari (Puna, ~4000 m) tiene la mayor radiación y Rawson el viento más fuerte, como se espera.

## Verificación en Airflow (2026-12-03)

Incluye la verificación de la EIA en Airflow, que estaba pendiente desde su carga.

| Chequeo | Resultado |
|---|---|
| `astro dev pytest` (DAGs en el contenedor) | 13 passed, 1 skipped (el de la exclusión de la EIA, que ya no aplica) |
| `dags test ducto__source__open_meteo_clima_diario` | `success` |
| `dags test ducto__source__eia_brent_spot` | `success` |
| Trigger de `ducto__source__bcra_tipo_cambio_a3500` | `success` → disparó `caudal_transform` por Asset |
| `caudal_transform` (dbt completo, incluida la EIA) | publicó los Assets `gold.*` (los sinks se dispararon a los ~5 min); se cortó con `astro dev stop` antes de cerrar la corrida, ver abajo |
| `ducto__sink__reporte_mensual_operadoras` | `success` (disparado por Asset) |
| `ducto__sink__export_valorizacion_partner` | `success` (despausado; disparado por Asset por primera vez) |

**Memoria:** con Airflow arriba (~2,5 GB) y una tarea dbt (hasta 3 GB), más VS Code, WSL quedó con ~500 MB libres y la swap llena, y la PC se colgó (segunda vez en el día). Airflow se bajó a mano y la corrida de `caudal_transform` quedó sin cerrar. **Recomendación para revisar:** en máquinas de 8 GB, bajar `DBT_DUCKDB_MEMORY_LIMIT` a `1.5GB` dentro de Airflow (en el `.env` de Astro) o correr `caudal_transform` solo con VS Code cerrado. No lo cambié sin el usuario porque podría hacer fallar los modelos grandes (producción completa) por falta de memoria de DuckDB.
