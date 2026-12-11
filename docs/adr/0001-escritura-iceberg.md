# ADR-001 — Escritura Iceberg desde dbt-duckdb: plan A

- **Estado:** aceptado
- **Fecha:** 2026-12-02
- **Fases:** cierra las fases 0 y 1 ([plan](../superpowers/plans/2026-12-02-fase0-1-entorno-y-poc-iceberg.md))
- **Detalle de la PoC:** [notas-poc-fase0-1.md](notas-poc-fase0-1.md)

## Contexto

El diseño (sección 11) marcaba como riesgo principal que la escritura de Iceberg desde DuckDB/dbt estuviera inmadura. La Fase 1 fue una prueba de concepto con un criterio de éxito concreto: PyIceberg escribe bronze, y dbt-duckdb lee bronze desde Lakekeeper y materializa silver en Iceberg, incluido un modelo incremental que aplica rectificaciones. Según el resultado, el proyecto sigue uno de tres caminos:

- **Plan A:** dbt-duckdb escribe Iceberg directo.
- **Plan B:** DuckDB materializa y PyIceberg registra en Iceberg.
- **Plan C:** gold queda en DuckDB/Parquet e Iceberg solo en bronze y silver.

## Versiones fijadas

| Componente | Versión |
|---|---|
| Docker Engine (WSL) / Compose | 29.10.1 / 5.8.1 |
| Astro CLI | 1.48.0 |
| Almacenamiento S3 | `pgsty/silo:RELEASE.2026-11-12T00-00-00Z` (fork mantenido de MinIO) |
| Lakekeeper | `quay.io/lakekeeper/catalog:v0.15.1` |
| Postgres de Lakekeeper | `postgres:17.7-alpine` |
| Python | 3.12 (vía `uv`) |
| PyIceberg | `pyiceberg[pyarrow,s3fs]==0.12.0` |
| DuckDB | 2.0.1 (extensiones `iceberg` y `httpfs`) |
| dbt-core / dbt-duckdb | 1.12.8 / 1.11.1 |
| pytest / ruff | 9.2.0 / 0.17.6 |

Se usa Silo y no `minio/minio` porque MinIO dejó de publicar imágenes de la edición comunitaria (octubre de 2025) y la última tiene CVEs sin parchear. El servicio del compose se sigue llamando `minio`; el diseño no cambia.

## Resultado de cada criterio

| Criterio | Resultado | Evidencia |
|---|---|---|
| Escritura de bronze con PyIceberg (append, texto no ASCII, timestamps del CSV) | ✅ | `test_bronze_append_acumula`, `test_bronze_preserva_texto_no_ascii` y `test_bronze_admite_timestamps_del_csv` |
| dbt-duckdb lee bronze y escribe silver como tabla | ✅ con la materialización propia `iceberg_table` | `test_dbt_lee_bronze_y_escribe_silver_iceberg`, `test_silver_conserva_nulos`, `test_iceberg_table_reejecutar_reemplaza_sin_duplicar` |
| Lectura cruzada: PyIceberg lee lo que escribe DuckDB (incluidos position deletes) | ✅ | Task 4 (spike con SQL directo, ver notas) |
| Incremental con rectificación (mismo pozo, año y mes con otro valor) | ✅ con `merge` y con `delete+insert` | `test_silver_aplica_rectificacion` |
| Idempotencia ante un lote repetido | ✅ bronze acumula, silver no duplica | `test_silver_idempotente_ante_lote_repetido` |
| Servicios caídos: el smoke test falla con un mensaje claro | ✅ | `test_smoke_falla_claro_sin_catalogo` |

Lo que DuckDB-Iceberg **no** soporta contra Lakekeeper: `CREATE OR REPLACE TABLE`, y mezclar en una transacción la escritura de una tabla con el rename o drop de otra. Por eso la materialización `table` de dbt-duckdb (tabla `__dbt_tmp` + rename) falla y se reemplazó por `iceberg_table`:

1. Construye el resultado en una tabla temporal local.
2. Si la tabla no existe: `CREATE TABLE AS`.
3. Si existe con las mismas columnas: `DELETE` + `INSERT` en una transacción (un snapshot atómico, con historial).
4. Si cambiaron las columnas: `DROP` y `CREATE` en commits separados (no atómico, con aviso en el log).

Por el mismo motivo, `dbt run --full-refresh` sobre un modelo incremental falla. Mientras no se resuelva, para reconstruir se borra la tabla en el catálogo y se corre dbt.

## Mecanismo de attach elegido

El bloque `attach` del perfil de dbt-duckdb, sin macros en `on-run-start`:

- `type: iceberg`, con `options`: `endpoint` (= `ICEBERG_CATALOG_URI`), `authorization_type: none` y `access_delegation_mode: none`.
- Un `secret` S3 en `secrets`, armado desde las variables `S3_*`.
- Un macro `generate_schema_name` que usa el schema tal cual (el de dbt escribía en `main_silver` y creaba ese namespace).

El warehouse `lake` va **sin remote signing ni STS** (`sts-enabled: false`, `remote-signing-enabled: false`). Con remote signing la suite fallaba de forma intermitente (403) por un bug de PyIceberg 0.12.0: fsspec comparte la instancia de `S3FileSystem` entre tablas y PyIceberg re-registra el hook de firma sobre ella, así que un pedido en vuelo puede salir sin firmar. Cada cliente usa sus propias credenciales S3, igual que en AWS (credenciales del worker o rol IAM). Se pierde el control de acceso por tabla desde el catálogo, que en local no aporta.

**Endpoint S3 único: `http://caudal-minio:9000`.** Lakekeeper devuelve el endpoint de su storage profile en la config de cada tabla y PyIceberg lo antepone a la del cliente. Para que el mismo nombre funcione en WSL y en Docker, MinIO tiene el alias de red `caudal-minio` y WSL lo resuelve por `/etc/hosts` (`scripts/setup/configure-hosts-wsl.sh`).

## Mediciones (2021 real)

Dataset "Producción de Pozos de Gas y Petróleo – 2021" (Secretaría de Energía, CC BY 4.0): 961.051 filas, 38 columnas, 290 MB. WSL2 con 8 GB y 16 vCPU.

| Fase | Tiempo de la operación | Tiempo total | Memoria pico (RSS) |
|---|---|---|---|
| Append a bronze | 1,7 s | 3,3 s | 1,49 GB |
| Silver, primera corrida (`CREATE TABLE AS`) | 2,6 s | 4,6 s | 1,19 GB |
| Append a bronze del mismo año otra vez | 1,7 s | 3,2 s | 1,50 GB |
| Silver incremental (`merge` 961k sobre 961k) | 3,3 s | 5,8 s | 1,56 GB |

Un año completo entra holgado en un solo nodo. Confirma la elección de un nodo con DuckDB.

## Convivencia con Astro

Sin conflicto. Con el compose local arriba, `astro dev start` (Astro CLI 1.48) publica `8080` y `5432`; el compose publica `9000`, `9001` y `8181`, y el Postgres de Lakekeeper no publica puertos. Con los dos stacks arriba el smoke test pasa y WSL queda con unos 5 GB libres de 7,5.

## Decisión

**Plan A.** dbt-duckdb lee y escribe Iceberg directo a través de Lakekeeper, con estas reglas:

- Tablas: `materialized='iceberg_table'`, nunca `table`.
- Incrementales: `materialized='incremental'` con `incremental_strategy='merge'` (un snapshot por corrida); `delete+insert` queda como alternativa.
- Bronze y las tablas de `ducto_meta` se escriben con PyIceberg.

No hacen falta ni el plan B ni el plan C.

## Consecuencias

**Fase 2 (núcleo `ducto` + conector `file`).**
- El escritor de bronze usa PyIceberg con las propiedades `s3.*` del catálogo y castea timestamps a microsegundos.
- Para cargar varios años, leer el CSV por lotes (streaming) en lugar de entero en memoria.
- La fuente oficial (`datos.energia.gob.ar`) estuvo caída varios días durante la PoC: el conector tiene que reintentar, conservar el último dato bueno y alertar sin romper el pipeline.
- El perfil `local` usa `caudal-minio` como único endpoint; el perfil `aws` no necesita el alias.

**Fase 4 (dbt silver → gold).**
- La materialización `iceberg_table` y el macro `generate_schema_name` pasan de `poc/dbt_poc` a `transform/`.
- `--full-refresh` no funciona sobre incrementales: hay que extender la materialización o sobrescribir la incremental para ese caso, o documentar el procedimiento de reconstrucción.
- Los cambios de columnas en tablas `iceberg_table` no son atómicos: conviene versionar los contratos de los modelos.

**Fase 5 (orquestación).** Los contenedores de Astro tienen que unirse a la red del compose local para resolver `caudal-minio`.

**Fase 6 (sinks).** Los sinks leen gold directo de Iceberg (DuckDB con el mismo attach, o PyIceberg); no hay una copia intermedia en DuckDB o Parquet que mantener. *(Los sinks se retiraron el 2026-12-10: [ADR-006](0006-sinks-por-assets-y-huella.md).)*

**Riesgos que quedan.** El bug de firma de PyIceberg sigue abierto: si en AWS se quiere delegación de credenciales por tabla (vended credentials), hay que volver a probarlo con la versión de PyIceberg de ese momento.
