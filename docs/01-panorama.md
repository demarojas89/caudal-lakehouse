# 1. Panorama

Qué problema resuelve el proyecto, con qué piezas y dónde corre cada una. Lectura: unos 6 minutos.

## El caso de uso

Argentina publica todos los meses la producción de petróleo y gas de cada pozo: un CSV por año de la Secretaría de Energía, con unas 950.000 filas por año. Esos volúmenes están en metros cúbicos y no dicen cuánto valen. El proyecto los cruza con precios internacionales (Brent para el petróleo, Henry Hub para el gas, de la API de la EIA de Estados Unidos) y con el tipo de cambio oficial (la Comunicación A 3500 del BCRA) para **valorizar la producción en dólares y en pesos** por pozo, operadora, cuenca y mes. Una cuarta fuente, el clima diario de Open-Meteo en zonas de parques eólicos y solares, alimenta un análisis del recurso renovable.

El resultado se consume de tres formas: un [dashboard público](https://demarojas89.github.io/caudal-lakehouse/), un reporte mensual que se manda a una API (simulada) de un partner y un archivo Parquet que se deja en un bucket para partners.

La valorización es **indicativa**: usa precios de referencia, no los precios que cobró cada empresa, y no descuenta regalías.

## Arquitectura

```mermaid
flowchart LR
    sen["CSV Secretaría de Energía"]
    apis["APIs BCRA, EIA y Open-Meteo"]
    src["ducto<br/>sources (YAML)"]
    subgraph lake["Lakehouse: MinIO + Lakekeeper"]
        landing[("landing")]
        bronze[("bronze")]
        silver[("silver")]
        gold[("gold")]
        meta[("ducto_meta")]
    end
    sinks["ducto<br/>sinks (YAML)"]
    partner["API partner"]
    bucket["bucket partner-exports"]
    evidence["Evidence<br/>GitHub Pages"]

    sen & apis --> src --> landing --> bronze
    bronze -- "dbt + DuckDB" --> silver -- "dbt + DuckDB" --> gold
    gold --> sinks --> partner & bucket
    gold -- "snapshot manual" --> evidence
    src -. "estado y corridas" .-> meta
    sinks -. "corridas y dead letter" .-> meta
```

Airflow orquesta todo esto, pero no aparece en el diagrama porque no toca los datos: dispara `ducto` y dbt en el momento justo. Cómo lo hace está en [Orquestación](05-orquestacion.md).

Tres ideas para leer el diagrama:

- **`ducto` es el motor propio del proyecto.** Lee YAML de `pipelines/` y se encarga de pedir los datos, paginar, reintentar, recordar hasta dónde llegó y escribir. Para sumar una fuente o un destino no se escribe Python, solo un YAML (ver las [guías](guias/agregar-una-fuente.md)).
- **El lakehouse son archivos en un bucket más un catálogo.** Las tablas son [Iceberg](glosario.md#iceberg): Parquet con metadata de versiones. [Lakekeeper](glosario.md#catálogo-rest) sabe qué tablas existen. Cualquier motor que hable Iceberg puede leerlas.
- **Cada capa tiene un solo escritor.** `ducto` escribe landing, bronze y `ducto_meta`; dbt escribe silver y gold. Los consumidores (sinks y dashboard) solo leen gold. Las capas se explican en [Lakehouse y medallion](03-lakehouse-medallion.md).

## Servicios

| Servicio | Qué es | Para qué se usa acá | Dónde corre en local | En AWS |
|---|---|---|---|---|
| **MinIO** (imagen `pgsty/silo`) | Almacenamiento de objetos compatible con S3 | Buckets `landing`, `landing-drop` (donde se dejan los CSV a cargar), `warehouse` (las tablas Iceberg) y `partner-exports` | Contenedor `caudal-local-minio-1`, puertos 9000 (API S3) y 9001 (consola web) | S3 |
| **Lakekeeper** 0.15.1 | Catálogo Iceberg REST | Registra las tablas de los namespaces `bronze`, `silver`, `gold` y `ducto_meta` del warehouse `lake` | Contenedor `caudal-local-lakekeeper-1`, puerto 8181 | Glue Data Catalog o S3 Tables (endpoint Iceberg REST) |
| **Postgres** 17 | Base de datos | Guarda el estado interno de Lakekeeper (no los datos) | Contenedor `caudal-local-lakekeeper-db-1`, sin puerto publicado | Lo administra AWS |
| **API simulada** (FastAPI) | Una API de juguete, en `mock_api/` | Prueba las paginaciones `page`, `offset` y `cursor` y recibe lo que publica el sink `reporte_mensual_operadoras` | Contenedor `caudal-local-mock-api-1`, puerto 8090 | No se despliega |
| **`ducto`** | El motor propio (Python) | Ingesta (sources) y egreso (sinks), con estado, corridas y dead letter | En el host con `uv run ducto …`, o en Airflow desde un venv propio de la imagen | Igual, en el worker |
| **PyIceberg** 0.12.0 | Librería Iceberg para Python | `ducto` escribe bronze y `ducto_meta` | Dentro de `ducto` | Igual |
| **dbt** 1.12 + **dbt-duckdb** 1.11 | Transformaciones en SQL | Modelos silver y gold, tests y contratos (`transform/`) | En el host con `uv run dbt …`, o en Airflow | Igual, contra Glue |
| **DuckDB** 2.0.1 | Motor SQL embebido | Ejecuta el SQL de dbt y la lectura de gold en los sinks | Dentro del proceso de dbt o de `ducto` | Igual |
| **Airflow** 3.4 (Astro Runtime 3.4-1) | Orquestador | Un DAG por source y por sink, y `caudal_transform` para dbt, encadenados por [Assets](glosario.md#asset) | Contenedores de [Astro CLI](glosario.md#astro-cli) (`api-server`, `scheduler`, `dag-processor`, `triggerer` y su `postgres`), puertos 8080 (UI) y 5432 | Astro (pago), o MWAA o ECS |
| **Cosmos** 1.16.0 | Librería que convierte dbt en tareas de Airflow | Arma `caudal_transform`, una tarea por modelo | Dentro de Airflow | Igual |
| **Evidence** 40.1.8 | Framework de dashboards con SQL y Markdown | Las páginas del dashboard (`dashboard/`), generadas como sitio estático | En el host con Node 22 (`npm run dev`) | GitHub Pages (ya publicado) |
| **GitHub Actions** | CI | Lint, tests unitarios, validación de YAML y dbt con datos de prueba; build y publicación del dashboard | En GitHub | Igual |

MinIO, Lakekeeper, su Postgres y la API simulada viven en un compose propio (`infra/local/docker-compose.yml`). Airflow vive en el de Astro, y sus contenedores se unen a la red del primero (`orchestration/docker-compose.override.yml`).

El endpoint S3 es `http://caudal-minio:9000` desde todos lados. En la red de Docker, `caudal-minio` es un alias del contenedor de MinIO; en el host, `scripts/setup/configure-hosts.sh` lo hace apuntar a `127.0.0.1`. Así el mismo valor sirve para el código del host y para el de los contenedores, y las rutas que guarda Iceberg son válidas desde los dos lados.

El paso de local a AWS se hace cambiando de [perfil](glosario.md#perfil) (`profiles/local.yaml` → `profiles/aws.yaml`), no de código. El código para AWS ya está escrito pero todavía no se probó contra una cuenta real ([notas de la fase 10](adr/notas-fase10.md)).

## Dónde está cada cosa

| Si querés ver… | Mirá |
|---|---|
| Qué datos entran y salen | `pipelines/` (conexiones, sources y sinks en YAML) |
| Cómo funciona el motor | `ducto/` (`connectors/` para sources, `sinks/`, `io/` para bronze y gold, `state/` para `ducto_meta`) |
| Las transformaciones | `transform/models/silver/` y `transform/models/gold/` |
| Los DAGs | `orchestration/dags/` |
| El dashboard | `dashboard/pages/` |
| Cómo se levanta todo | `scripts/dev/levantar.sh` y la guía [Levantar y testear](guias/levantar-y-testear.md) |

El detalle carpeta por carpeta está en el [README](../README.md#estructura).

## ¿Por qué así?

- Por qué un motor propio y no una herramienta existente: [decisión 1](06-decisiones-clave.md#1-motor-propio-ducto).
- Por qué Iceberg con un catálogo REST: [decisión 2](06-decisiones-clave.md#2-iceberg-con-catálogo-rest).
- Por qué DuckDB y no Spark: [decisión 3](06-decisiones-clave.md#3-duckdb-en-un-solo-nodo).
- Por qué perfiles en lugar de hosts en el código: [decisión 12](06-decisiones-clave.md#12-perfiles-y-cero-hosts-en-el-código).
