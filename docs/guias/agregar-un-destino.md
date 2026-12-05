# Agregar un destino en 5 minutos

Un destino nuevo, un **sink**, es un archivo YAML: `ducto` lee la tabla gold, la publica, guarda una [huella](../glosario.md#huella) para no mandar dos veces lo mismo, registra la corrida y deja en `dead_letter` lo que no pudo entregar. Airflow genera su DAG solo. No hace falta tocar Python.

Hay dos tipos de sink:

- **`file`**: escribe la tabla como Parquet o CSV en un bucket (como `export_valorizacion_partner`).
- **`rest_api`**: la manda por POST o PUT a una API, en lotes y con reintentos (como `reporte_mensual_operadoras`, que publica a la API simulada).

El ejemplo es un sink `file`: deja en un bucket, como CSV, la producción del último mes por cuenca (`gold.mart_produccion_cuenca`). No necesita claves ni Internet.

## 0. Antes de empezar

El entorno local arriba (ver [Levantar y testear](levantar-y-testear.md)), gold cargado (`dbt build`) y las variables de `.env` cargadas:

```bash
set -a && . ./.env && set +a
```

## 1. La conexión

Una conexión dice **dónde** publicar. Para un sink `file` es un bucket y un prefijo; para un sink `rest_api`, una URL base con su autenticación (ver `pipelines/connections/partner_api.yaml`). Si ya existe la conexión que se necesita, este paso se saltea.

`pipelines/connections/demo_exports.yaml`:

```yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: connection
name: demo_exports
type: s3
bucket: partner-exports
prefix: demo/
```

El bucket `partner-exports` ya existe: lo crea `infra/local/bootstrap.sh`.

## 2. El sink

El sink dice **qué** tabla publicar, **qué parte** de ella y **en qué formato**.

`pipelines/sinks/demo_export_cuenca.yaml`:

```yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: sink
name: demo_export_cuenca
type: file
connection: demo_exports
model: gold.mart_produccion_cuenca
filter: { type: latest, field: mes }
format: csv
```

Qué hace cada campo:

- `model`: la tabla gold que se publica. Los sinks leen **solo gold**, que tiene [contrato](../glosario.md#contrato): si alguien cambia sus columnas, dbt falla antes de que el cambio llegue al destino.
- `filter`: `{ type: all }` (por defecto) publica la tabla entera; `{ type: latest, field: mes }` publica solo las filas del valor más alto de `mes`, o sea el último período.
- `format`: `parquet` (por defecto) o `csv`.
- `depends_on` (opcional): las tablas gold que disparan el sink en Airflow. Si no se pone, lo dispara el propio `model`. Un sink **no tiene `schedule`**: siempre lo disparan los datos.
- Para un sink `rest_api` se agregan `request` (método y ruta), `batch_size` (filas por lote, 500 por defecto), `records_key` (si la API espera `{"records": [...]}` en lugar de un arreglo) y `fields` (renombrar columnas). Ver `pipelines/sinks/reporte_mensual_operadoras.yaml`.

## 3. Validar

```bash
uv run ducto validate
uv run ducto list            # aparece "demo_export_cuenca  sink:file  gold.mart_produccion_cuenca"
```

`ducto validate` revisa tipos y campos, y que la conexión exista. Los errores nombran el archivo y el campo.

## 4. Correr

```bash
uv run ducto run sink demo_export_cuenca
```

```
demo_export_cuenca: 9 filas en 1 lotes/archivos (run 20261205T185738Z-f14e1c1a)
```

El archivo queda en `s3://partner-exports/demo/<fecha de corrida>/demo_export_cuenca.csv`. Se puede leer con la consola SQL:

```bash
uv run python -m scripts.dev.consultar "select * from read_csv('s3://partner-exports/demo/*/demo_export_cuenca.csv') limit 5"
```

o verlo en la consola web de MinIO (http://localhost:9001, con el usuario y la clave `S3_ACCESS_KEY` y `S3_SECRET_KEY` del `.env`).

### La huella: correr de nuevo no publica nada

```bash
uv run ducto run sink demo_export_cuenca
```

```
demo_export_cuenca: sin cambios desde la última publicación (run 20261205T185739Z-2459dbfa)
```

`ducto` calculó la huella de lo que publicaría (cantidad de filas, un hash del contenido y otro de la configuración del sink y su conexión) y es igual a la última. La corrida queda `skipped`. Para publicar igual:

```bash
uv run ducto run sink demo_export_cuenca --force
uv run ducto state show demo_export_cuenca      # la huella, el período y las filas de la última publicación
```

Una corrida con `--force` el mismo día pisa el archivo, porque la ruta lleva la fecha de corrida.

### Las corridas en `ducto_meta.runs`

```bash
uv run python -m scripts.dev.consultar "select name, status, rows, started_at from lake.ducto_meta.runs where name = 'demo_export_cuenca' order by started_at"
```

| name | status | rows |
|---|---|---|
| demo_export_cuenca | success | 9 |
| demo_export_cuenca | skipped | 0 |
| demo_export_cuenca | success | 9 |

Si un sink `rest_api` no logra entregar un lote después de los reintentos, el lote va a `ducto_meta.dead_letter`, la corrida queda `failed` y la huella no se guarda: el próximo disparo reenvía todo ([entrega al menos una vez](../glosario.md#at-least-once)). Los lotes rechazados se ven con `uv run ducto dead-letter show demo_export_cuenca`.

## 5. Orquestar

```bash
bash scripts/orquestacion/preparar.sh
```

Airflow muestra el DAG `ducto__sink__demo_export_cuenca` (pausado, como todos los nuevos), con una tarea, `publish`. Su `schedule` es el Asset `gold.mart_produccion_cuenca`: cada vez que `caudal_transform` termina, el sink corre, y si gold no cambió queda `skipped` por la huella. Ver [Orquestación](../05-orquestacion.md#la-cadena-por-assets).

## 6. Limpiar el ejemplo

```bash
uv run ducto state reset demo_export_cuenca --yes    # antes de borrar el YAML: el motor lo necesita
rm pipelines/sinks/demo_export_cuenca.yaml pipelines/connections/demo_exports.yaml
bash scripts/orquestacion/preparar.sh                # el DAG queda inactivo en Airflow
```

El CSV queda en el bucket. Se puede borrar desde la consola web de MinIO (carpeta `demo/` de `partner-exports`). Las corridas quedan en `ducto_meta.runs` como historia.
