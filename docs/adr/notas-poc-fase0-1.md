# Notas de la PoC (fases 0-1) — insumo para el ADR-001

Registro de decisiones y resultados a medida que avanzan las tasks. Se consolida en el ADR-001 (Task 6).

## Versiones fijadas (Task 2, 2026-12-02)

| Componente | Versión |
|---|---|
| Docker Engine (WSL) | 29.10.1, Compose 5.8.1 |
| Astro CLI | 1.48.0 |
| Almacenamiento S3 | `pgsty/silo:RELEASE.2026-11-12T00-00-00Z` |
| Lakekeeper | `quay.io/lakekeeper/catalog:v0.15.1` |
| Postgres de Lakekeeper | `postgres:17.7-alpine` |
| Python | 3.12 (vía `uv`) |
| pyiceberg[pyarrow,s3fs] | 0.12.0 |
| duckdb | 2.0.1 |
| pytest / ruff | 9.2.0 / 0.17.6 |

## Imagen de MinIO: Silo en lugar de `minio/minio`

MinIO dejó de publicar imágenes Docker de la edición comunitaria en octubre de 2025 y el repo open source quedó archivado. La última imagen oficial (`RELEASE.2025-09-07T16-13-09Z`) ya no se puede descargar de los registries consultados y además tiene CVEs sin parchear (p. ej. CVE-2025-62506).

Se usa **Silo** (`pgsty/silo`), fork mantenido de MinIO: mismo binario, misma API S3, mismas variables `MINIO_ROOT_*` e incluye `mc`. Es además lo que usa el ejemplo oficial de Lakekeeper 0.15 y contra lo que Lakekeeper prueba STS. El servicio del compose se sigue llamando `minio`, así que el diseño no cambia: es solo la elección de imagen.

Fuentes: [Dokploy/templates#1012](https://github.com/Dokploy/templates/pull/1012), [Chainguard sobre el cambio de MinIO](https://www.chainguard.dev/unchained/secure-and-free-minio-chainguard-containers), [vonng.com: Silo](https://vonng.com/en/db/silo-is-coming/).

## Convivencia con Astro CLI (Task 2, paso 7)

Resultado: **sin conflicto.** Con el compose local arriba, `astro dev start` (Astro CLI 1.48, proyecto vacío) levantó todo:

- Astro publica `127.0.0.1:8080` (api-server de Airflow 3) y `127.0.0.1:5432` (Postgres de metadata). Además expone la UI vía proxy en `http://<proyecto>.localhost:6563`.
- El compose publica `9000`, `9001` y `8181`. El Postgres de Lakekeeper no publica puertos.
- Con los dos stacks arriba, `python -m poc.smoke` devolvió OK y WSL quedó con ~5 GB disponibles (de 7,5 GB).

## Endpoint S3 único: `caudal-minio` (Task 3, 2026-12-02)

**Problema.** El riesgo anotado en la Task 2 se confirmó. Lakekeeper devuelve en la config de cada tabla el `s3.endpoint` del storage profile del warehouse (con cualquier valor de `X-Iceberg-Access-Delegation`), y PyIceberg lo aplica por encima de la config del cliente (`{**config del cliente, **config del servidor}`). Con el endpoint `http://minio:9000`, los clientes que corren en WSL fallaban con `EndpointConnectionError`, porque ese nombre solo existe en la red de Docker.

**Opciones evaluadas.**

| Opción | WSL | Compose | Airflow en contenedores | Comentario |
|---|---|---|---|---|
| A. Nombre único resoluble en WSL y en Docker | ✅ | ✅ | ✅ | Requiere un setup con sudo, una vez |
| B. Lakekeeper en la red de MinIO, endpoint `localhost:9000` | ✅ | ✅ | ❌ | Se rompe en la fase de orquestación |
| C. Pisar `s3.endpoint` en cada cliente | ✅ | ✅ | ✅ | Lógica de entorno en el código, un parche por cliente |
| D. Desarrollo dentro de un contenedor | ✅ | ✅ | ✅ | Cambia el flujo de trabajo (loop más lento) |

**Decisión: A.**
- El servicio MinIO tiene el alias de red `caudal-minio`.
- En WSL, `scripts/setup/configure-hosts-wsl.sh` agrega `127.0.0.1 caudal-minio` a `/etc/hosts` y pone `generateHosts=false` en `/etc/wsl.conf`.
- `S3_ENDPOINT=http://caudal-minio:9000` es el único endpoint: lo usan los clientes y también el storage profile del warehouse. Desaparece `LAKEKEEPER_S3_ENDPOINT`.
- El catálogo sigue siendo la fuente de verdad sobre dónde viven los datos, igual que en AWS, donde el endpoint de S3 es un DNS público y el problema no existe.
- Para la fase de orquestación, los contenedores de Astro tienen que unirse a la red del compose para resolver `caudal-minio`.

Nota: `signer.uri` sale del `Host` del request (`http://localhost:8181/catalog/` desde WSL), así que no tiene el mismo problema.

## Sin remote signing ni STS: credenciales S3 propias en cada cliente (Task 4, 2026-12-02)

**Problema.** Con el warehouse en remote signing (el modo por defecto cuando no hay STS), la suite de integración fallaba de forma intermitente (≈1 de cada 2-4 corridas) con `403 Forbidden` en `HeadObject`. Trazando los pedidos con hooks de botocore, se vio que el `HEAD` que falla sale **sin headers de autorización**, en paralelo con otro que sí está firmado.

**Causa (bug de PyIceberg 0.12.0, `pyiceberg/io/fsspec.py`).** fsspec cachea las instancias de `S3FileSystem` por sus kwargs, y la config del firmador (que incluye el `tabular-id` de cada tabla) no forma parte de ellos, así que todas las tablas comparten la misma instancia. Cada vez que se crea un FileIO, PyIceberg hace `unregister` + `register_last` del hook `before-sign.s3` sobre esa instancia compartida. Un pedido asíncrono en vuelo entre esas dos llamadas sale sin firmar. Hay además un riesgo latente: con varias tablas abiertas, una puede firmar con el endpoint de otra.

**Decisión.** El storage profile va con `sts-enabled: false` y `remote-signing-enabled: false`. Los clientes usan sus propias credenciales S3 (`S3_*` del entorno): PyIceberg con las propiedades `s3.*` del catálogo y DuckDB con su `SECRET` y `ACCESS_DELEGATION_MODE 'none'`. Es el mismo modelo que el diseño prevé para AWS (credenciales del worker o rol IAM vía credential chain). Se pierde el control de acceso por tabla desde el catálogo, que en un entorno local de un solo usuario no aporta. Verificación: 10 corridas seguidas de la suite completa sin fallas.

`bootstrap.sh` ahora reaplica el storage profile si el warehouse ya existe (`POST /management/v1/warehouse/{id}/storage`), para que los cambios de configuración tomen efecto al re-ejecutarlo.

## dbt-duckdb sobre Lakekeeper: plan A de escritura confirmado para tablas (Task 4, 2026-12-02)

**Versiones:** DuckDB 2.0.1 (extensiones `iceberg` y `httpfs`), dbt-core 1.12.8, dbt-duckdb 1.11.1.

**Cómo se adjunta.** Con el bloque `attach` del perfil de dbt-duckdb (`type: iceberg`, `options` con `endpoint`, `authorization_type: none` y `access_delegation_mode: none`) más un `secret` S3 en `secrets`. No hace falta un macro en `on-run-start`. Sin `access_delegation_mode: none`, DuckDB lee la metadata pero falla al leer los datos (403, "No credentials are provided"): Lakekeeper ofrecía remote signing y DuckDB no lo usa.

**Qué soporta DuckDB-Iceberg contra Lakekeeper** (spike con SQL directo):

| Operación | Resultado |
|---|---|
| Leer tablas escritas por PyIceberg | ✅ (NULL preservado) |
| `CREATE TABLE AS` | ✅ (PyIceberg lee lo que escribe DuckDB) |
| `DELETE`, `UPDATE`, `MERGE INTO` | ✅ (`DELETE` genera position deletes y PyIceberg los aplica) |
| `DELETE` + `INSERT` sobre la misma tabla en una transacción | ✅ atómico |
| Tabla temporal local, y después `DELETE`/`INSERT` en Iceberg | ✅ |
| `CREATE OR REPLACE TABLE` | ❌ "not supported in DuckDB-Iceberg" |
| Crear o escribir una tabla y renombrar o borrar otra en la misma transacción | ❌ "cannot commit this transaction atomically because it mixes table updates with rename/drop requests" |

**Consecuencia para dbt.** La materialización `table` de dbt-duckdb (crea `__dbt_tmp` y la renombra en la misma transacción) falla con el segundo error. Se reemplaza por una materialización propia, **`iceberg_table`** (`poc/dbt_poc/macros/iceberg_table.sql`):
1. Construye el resultado en una tabla temporal local.
2. Si la tabla no existe: `CREATE TABLE AS`.
3. Si existe con las mismas columnas: `DELETE` + `INSERT` en una transacción (un snapshot nuevo y atómico, con historial para time travel).
4. Si las columnas cambiaron: `DROP` y `CREATE` en commits separados (no atómico, con aviso en el log).

**Otro ajuste:** un macro `generate_schema_name` que usa el schema tal cual. El de dbt por defecto escribía en `main_silver` y además creaba ese namespace en Lakekeeper.

**Pendiente para la Task 5:** el incremental `delete+insert` de dbt-duckdb sigue el patrón "temporal local + `DELETE`/`INSERT`", que el spike mostró que funciona. `MERGE INTO` también funciona en SQL directo.

## Silver incremental con rectificaciones: plan A confirmado (Task 5, 2026-12-02)

El modelo `poc/dbt_poc/models/silver/poc_produccion.sql` es `materialized='incremental'` con `unique_key = ['idpozo', 'anio', 'mes']`. Procesa solo lo ingerido en bronze después de la última corrida (`_ingested_at > max(_ingested_at)` de silver) y, ante duplicados de clave, gana el `_ingested_at` más reciente. dbt-duckdb escribe directo en `lake.silver`: **no hace falta el plan B** (registro vía PyIceberg).

| Estrategia | Rectificación | Lote repetido | Snapshots por corrida incremental |
|---|---|---|---|
| `merge` (por defecto, como dice el diseño) | ✅ | ✅ | 1 (`overwrite`) |
| `delete+insert` | ✅ | ✅ | 2 (`delete` + `append`) |

La estrategia se elige con la variable dbt `silver_incremental_strategy`.

**Limitación:** `dbt run --full-refresh` falla con el mismo error de la Task 4 ("mixes table updates with rename/drop requests"), porque la materialización incremental de dbt-duckdb reconstruye con tabla intermedia + rename. Mientras tanto, para reconstruir: borrar la tabla en el catálogo y correr dbt (la primera corrida hace `CREATE TABLE AS` directo). Si hace falta, se puede extender `iceberg_table` o sobrescribir la incremental para el caso full-refresh.

## Medición con datos reales (Task 5, Step 5, 2026-12-02)

**Dataset.** "Producción de Pozos de Gas y Petróleo – 2021" (Capítulo IV, Secretaría de Energía, CC BY 4.0): 961.051 filas, 38 columnas, 290 MB en CSV UTF-8 con BOM. `datos.energia.gob.ar` estaba caído (también desde la red del usuario), así que se usó la captura del archivo oficial en Internet Archive del 2022-06-08 (`web.archive.org/web/20220608205736id_/…/produccin-de-pozos-de-gas-y-petrleo-2021.csv`), cuando el año ya estaba cerrado. Las capturas de 2024 y 2025 están en el índice pero no se pueden descargar.

**Preparación.** Solo se renombra `areayacimiento` → `yacimiento`. Bronze recibe las 38 columnas, con el ancho real del dataset. Script: `poc/medicion.py`. Cada fase corre en su propio proceso con `/usr/bin/time -v`.

**Máquina.** WSL2 con 8 GB y 16 vCPU; MinIO y Lakekeeper locales.

| Fase | Filas | Tiempo de la operación | Tiempo total del proceso | Memoria pico (RSS) |
|---|---|---|---|---|
| Append a bronze (`append_csv`) | 961.051 | 1,7 s | 3,3 s | 1,49 GB |
| Silver, primera corrida (`CREATE TABLE AS`) | 961.051 | 2,6 s | 4,6 s | 1,19 GB |
| Append a bronze del mismo año otra vez (republicación) | 961.051 | 1,7 s | 3,2 s | 1,50 GB |
| Silver incremental (`merge` 961k sobre 961k) | 961.051 | 3,3 s | 5,8 s | 1,56 GB |

La memoria de las fases de silver incluye releer silver completo con PyIceberg para contar filas. En 2021 no hay claves (pozo, año, mes) duplicadas: silver queda con las mismas filas que bronze, y el merge del año repetido deja un solo snapshot `overwrite`.

**Lectura.** Un año entero de producción por pozo entra holgado en un solo nodo con DuckDB, en segundos y con menos de 2 GB. Esto confirma la elección de un solo nodo del diseño. La memoria de bronze está dominada por leer el CSV entero en memoria con pyarrow. Para cargar varios años juntos conviene leer por lotes (`open_csv` en streaming), pero queda para la Fase 2.

**Hallazgo.** pyarrow infiere los timestamps del CSV (`fechaingreso`) como `timestamp[ns]` y PyIceberg los rechaza, porque Iceberg v2 solo admite microsegundos. `append_csv` ahora los castea a `timestamp[us]`. Test: `test_bronze_admite_timestamps_del_csv`.

**Riesgo para la ingesta (Fase 2).** La fuente oficial puede estar caída varios días. El motor de ingesta tiene que reintentar, conservar el último dato bueno y alertar, sin romper el pipeline.
