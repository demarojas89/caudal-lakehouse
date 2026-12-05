# Agregar una fuente en 5 minutos

Una fuente nueva es un archivo YAML: `ducto` se encarga de la paginación, el incremental, los reintentos, la escritura en bronze (Iceberg), el estado y el registro de corridas, y Airflow genera su DAG solo. No hace falta tocar Python.

El ejemplo usa la API simulada del repo (`mock_api/`, endpoint `/v1/precios`): pide una API key en un header, pagina con `offset`/`limit` y filtra por fecha. Funciona sin claves reales ni Internet. Para una API de verdad cambian la URL, la autenticación y la ruta a los registros.

## 0. Antes de empezar

El entorno local arriba (ver el [README](../../README.md#arranque)) y las variables de `.env` cargadas:

```bash
set -a && . ./.env && set +a
```

## 1. La conexión

Una conexión dice **dónde** está la API y **cómo** autenticarse. Los secretos nunca van en el YAML: se referencian con `${secret:NOMBRE}` (en local salen de `.env`) y los valores que cambian por entorno con `${env:NOMBRE}`. Si la API ya tiene conexión en `pipelines/connections/`, este paso se saltea.

`pipelines/connections/demo_mock.yaml`:

```yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: connection
name: demo_mock
type: rest_api
base_url: ${env:MOCK_API_URL}
auth: { type: api_key, in: header, name: X-Api-Key, value: "${secret:MOCK_API_KEY}" }
retry: { max_attempts: 3, backoff_s: 1 }
```

La primera línea activa el autocompletado y la validación en VS Code (extensión YAML de Red Hat) con el JSON Schema del repo.

## 2. El source

El source dice **qué** pedir, **cómo** recorrer las páginas, **dónde** están los registros en la respuesta y **a qué tabla** de bronze van.

`pipelines/sources/demo_precios.yaml`:

```yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: source
name: demo_precios
type: rest_api
connection: demo_mock
request:
  path: /v1/precios
  params:
    desde: "{{ incremental.start }}"
    hasta: "{{ incremental.end }}"
pagination: { type: offset, offset_param: offset, limit_param: limit, page_size: 10 }
records_path: "$.data[*]"
incremental: { field: fecha, initial: 2024-01-01, lookback: 2d }
primary_key: [fecha]
schedule: "0 8 * * *"
target: { table: bronze.demo__precios }
```

Qué hace cada campo:

- `request`: ruta y parámetros. `{{ incremental.start }}` y `{{ incremental.end }}` los completa el motor: la primera vez desde `initial` y después desde la última fecha cargada menos el `lookback` (para tomar correcciones de días recientes).
- `pagination`: `offset` (como acá), `page` (número de página) o `cursor` (un campo de la respuesta, o el header `Link` con `link_header: true`).
- `records_path`: JSONPath a la lista de registros dentro de la respuesta.
- `primary_key`: clave natural del registro. Es documental (el motor no la usa); el modelo de silver deduplica por ella.
- `schedule`: cron del DAG de Airflow.
- Los sources de archivos (`type: file`) no tienen `request` ni paginación: leen CSV, JSON o JSONL de un bucket de llegada (ver `pipelines/sources/energia_produccion_pozos.yaml`).
- `target`: tabla de bronze. Bronze guarda el crudo como texto; el tipado se hace en silver con dbt.

## 3. Validar

```bash
uv run ducto validate        # valida todos los YAML: tipos, conexiones que existen, secretos como ${secret:...} (que el valor exista se verifica al correr)
uv run ducto list            # la fuente nueva aparece en la lista
```

Los errores nombran el archivo y el campo (por ejemplo, una conexión inexistente o un `pagination.type` desconocido).

## 4. Correr

```bash
uv run ducto run source demo_precios
uv run ducto state show demo_precios     # hasta qué fecha se cargó
uv run python -m scripts.dev.consultar "select * from lake.bronze.demo__precios limit 5"
```

Volver a correrla trae solo lo nuevo (más el `lookback`). Para cargar un rango puntual: `--from AAAA-MM-DD --to AAAA-MM-DD`. Para empezar de cero: `uv run ducto state reset demo_precios`.

## 5. Orquestar

```bash
bash scripts/orquestacion/preparar.sh
```

En unos segundos Airflow muestra el DAG `ducto__source__demo_precios` (pausado, como todos los nuevos). Al despausarlo corre con su `schedule`, y cada carga con filas nuevas emite el Asset `bronze.demo__precios`.

## 6. Usarla en dbt (opcional)

Para que los datos lleguen a silver y gold:

1. Agregar la tabla (`demo__precios`) a la lista `tables` del source `bronze` en `transform/models/sources.yml`.
2. Escribir el modelo de silver que tipa las columnas y deduplica por la clave (ver `transform/models/silver/` como referencia), con `materialized='iceberg_table'` o un incremental.
3. Agregar un fixture chico con las mismas columnas en `transform/seeds/ci/demo__precios.csv`: el target `ci` (el de la CI) lee bronze desde esos CSV.
4. `uv run dbt build --project-dir transform --profiles-dir transform --select <modelo>+`, y para el target `ci`: `uv run dbt seed ... --target ci` y después `uv run dbt build ... --target ci`.

`caudal_transform` se dispara con cualquier bronze nuevo, así que no hay que tocar Airflow.

## 7. Limpiar el ejemplo

```bash
uv run ducto state reset demo_precios --yes    # antes de borrar el YAML: el motor lo necesita
rm pipelines/sources/demo_precios.yaml pipelines/connections/demo_mock.yaml
bash scripts/orquestacion/preparar.sh          # el DAG queda inactivo en Airflow
```

Si se hizo el paso 6, sacar también la entrada de `transform/models/sources.yml`, el modelo de silver y `transform/seeds/ci/demo__precios.csv`. La tabla `bronze.demo__precios` queda en el lakehouse; se puede borrar con PyIceberg (`catalog.drop_table`).
