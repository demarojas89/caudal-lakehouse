# 3. Lakehouse y medallion

Cómo se guardan los datos, en qué capas y quién escribe cada una. Lectura: unos 7 minutos.

## Qué es un lakehouse

Un data warehouse clásico (Postgres, Snowflake, BigQuery) guarda los datos en su propio formato, y solo se leen a través de él. Un *data lake* guarda archivos sueltos en almacenamiento de objetos: barato y abierto, pero sin esquema, sin transacciones y sin forma segura de actualizar una fila.

Un [lakehouse](glosario.md#lakehouse) se queda con lo mejor de los dos: los datos son **archivos abiertos en un bucket**, y un **formato de tabla** les agrega lo que tiene una base de datos. Acá ese formato es Apache Iceberg.

## Iceberg en dos minutos

Una tabla [Iceberg](glosario.md#iceberg) son dos tipos de archivos en el bucket `warehouse` de MinIO:

- **Datos:** archivos Parquet (columnar y comprimido) con las filas.
- **Metadata:** archivos JSON y Avro que dicen qué columnas tiene la tabla y qué archivos Parquet la forman **en cada versión**.

Cada escritura confirmada crea un [snapshot](glosario.md#snapshot) nuevo: los archivos viejos no se tocan, y la metadata nueva apunta a la combinación vigente. De ahí salen tres cosas que un junior suele dar por sentadas en una base de datos y que en un lake no existen:

- **Transacciones:** un lector ve el snapshot anterior o el nuevo, nunca una escritura a medias.
- **Historia:** se puede consultar la tabla como estaba en un snapshot anterior (*time travel*).
- **Cambios de esquema** sin reescribir los archivos.

Y como el formato es abierto, las mismas tablas las leen PyIceberg, DuckDB, Spark, Trino o Athena.

## El catálogo

Falta una pieza: saber **cuál** es el archivo de metadata vigente de cada tabla. Eso lo hace el [catálogo](glosario.md#catálogo-rest). Cuando alguien escribe, el catálogo cambia el puntero de forma atómica; si dos escriben a la vez, uno gana y el otro recibe un conflicto en lugar de pisarlo.

Acá el catálogo es **Lakekeeper**, que habla el protocolo estándar Iceberg REST y guarda sus punteros en un Postgres propio. Tiene un *warehouse* llamado `lake` (las tablas viven en el bucket `warehouse`) con cuatro [namespaces](glosario.md#namespace): `bronze`, `silver`, `gold` y `ducto_meta`. Los crea `infra/local/bootstrap.sh`.

Todos los clientes (`ducto` con PyIceberg, dbt y los sinks con DuckDB, la consola SQL) hablan con Lakekeeper por HTTP para saber qué leer, y después leen los Parquet directo de MinIO. En AWS, Lakekeeper se reemplaza por Glue Data Catalog o S3 Tables, que hablan el mismo protocolo.

## Las capas

```mermaid
flowchart LR
    fuente["Fuentes"]
    subgraph ducto_esc["Escribe ducto"]
        landing[("landing<br/>archivo original")]
        bronze[("bronze<br/>texto, append")]
        meta[("ducto_meta<br/>estado, corridas,<br/>dead letter")]
    end
    subgraph dbt_esc["Escribe dbt"]
        silver[("silver<br/>tipado, merge")]
        gold[("gold<br/>dims, hechos, marts<br/>con contrato")]
    end
    consumidores["sinks y dashboard<br/>(solo leen)"]

    fuente --> landing --> bronze --> silver --> gold --> consumidores
```

| Capa | Qué guarda | Quién escribe | Cómo escribe | Por qué |
|---|---|---|---|---|
| **landing** | El archivo o la respuesta HTTP original, sin tocar, en `landing/<source>/<fecha>/<corrida>/` | `ducto` | Un objeto nuevo por corrida; nunca se pisa | Auditar y recargar sin volver a pedirle a la fuente |
| **bronze** | Los registros de la fuente con **todas las columnas como texto**, más `_source`, `_batch_id`, `_ingested_at` y el origen (`_file` o `_request`) | `ducto`, con PyIceberg | *Append*: una transacción por corrida; nunca se borra ni se actualiza | Que la carga no falle por un dato raro, y guardar la historia completa |
| **silver** | Lo mismo, **tipado** (fechas, números), con nombres limpios y **una fila por clave**: la última versión | dbt | Incremental con `merge` por clave, salvo `pozos` y `sitios_renovables`, que se reconstruyen en cada corrida | Una única verdad vigente por entidad, sin duplicados |
| **gold** | Modelo para consumir: dimensiones, hechos y marts, en unidades de negocio | dbt | Se reconstruye entera en cada corrida, con contrato | Tablas estables y fáciles de usar para el dashboard y los sinks |
| **ducto_meta** | `state` (hasta dónde llegó cada source y qué publicó cada sink), `runs` (cada corrida con su resultado) y `dead_letter` (lotes que un sink no pudo entregar) | `ducto` | *Append* | Que el motor no dependa de Airflow ni de archivos locales: su memoria vive en el mismo lakehouse |

La arquitectura por capas se llama [medallion](glosario.md#medallion). Lo importante no son los nombres sino dos reglas: **cada capa tiene un solo escritor** y **cada capa se puede reconstruir desde la anterior**. Si mañana cambia una regla de negocio de silver, se vuelve a correr dbt sobre bronze, sin pedirle nada a la fuente.

## dbt + DuckDB sobre Iceberg

[dbt](glosario.md#dbt) toma los modelos de `transform/models/`, cada uno un `SELECT`, y los ejecuta en orden de dependencias. El adaptador dbt-duckdb hace que ese SQL lo corra [DuckDB](glosario.md#duckdb), dentro del mismo proceso: no hay un servidor de base de datos.

`transform/profiles.yml` arranca un DuckDB en memoria, le carga las extensiones `httpfs` e `iceberg` y **adjunta el catálogo** Lakekeeper con el nombre `lake`. Desde ese momento, `lake.bronze.energia__produccion_pozos` es una tabla más para DuckDB: la lee desde MinIO, y lo que dbt escribe en `lake.silver.*` y `lake.gold.*` termina como tablas Iceberg registradas en el catálogo.

### La materialización `iceberg_table`

La [materialización](glosario.md#materialización) `table` de dbt-duckdb construye una tabla temporal y la **renombra** en la misma transacción. Lakekeeper rechaza ese commit, porque mezcla un cambio de datos con un renombre, y DuckDB no soporta `CREATE OR REPLACE` sobre Iceberg. Por eso el proyecto tiene su propia materialización, `transform/macros/iceberg_table.sql`:

1. Construye el resultado en una tabla temporal **local** de DuckDB.
2. Si la tabla Iceberg no existe, la crea con `CREATE TABLE AS`.
3. Si existe con las mismas columnas, hace `DELETE` + `INSERT` en una sola transacción: un snapshot nuevo, atómico, y el anterior queda en la historia.
4. Si cambiaron las columnas, la borra y la vuelve a crear (en ese caso no es atómico).

Gold entera usa `iceberg_table` (está configurado en `transform/dbt_project.yml`). Por eso en este proyecto **nunca se usa `materialized='table'`**.

### Incrementales con `merge`

Los modelos [incrementales](glosario.md#incremental-y-merge) de silver procesan solo lo que llegó a bronze después de su última corrida (`_ingested_at` mayor al máximo que ya tienen). Se quedan con la última versión de cada clave y hacen `merge`: actualizan las claves que ya existen e insertan las nuevas. En la prueba de concepto, un `merge` de la producción real de 2021 (961.051 filas) sobre sí misma tardó 3,3 s y usó 1,56 GB de memoria ([ADR-001](adr/0001-escritura-iceberg.md), medido el 2026-12-02).

Hay una trampa: `dbt build --full-refresh` **no funciona**, por el mismo problema del renombre. Para reconstruir un incremental desde cero se borra la tabla con PyIceberg (`drop_table`) y se corre dbt de nuevo.

## Calidad

- **Tests de dbt** en los `.yml` de cada capa: `unique`, `not_null`, `accepted_values`, `relationships` (cada `idpozo` de un hecho existe en `dim_pozo`) y tres tests genéricos propios en `transform/tests/generic/`: `positivo`, `no_negativo` y unicidad de una combinación de columnas. Además hay tres tests de negocio en `transform/tests/`. Por ejemplo, que la suma por operadora dé el total del mes y que un mes sin precio quede `NULL`.
- **[Contratos](glosario.md#contrato)** en todo gold: cada modelo declara columnas y tipos en `transform/models/gold/gold.yml`, y `iceberg_table` los verifica **antes** de escribir. Si alguien cambia un `SELECT` y se le escapa una columna, el build falla en lugar de romper el dashboard o un sink.
- **Target `ci`**: el mismo proyecto dbt corre sobre un DuckDB local, con *seeds* (CSV chicos en `transform/seeds/ci/`) que imitan las tablas de bronze. No necesita MinIO ni Lakekeeper ni red, así que corre en GitHub Actions en cada push.

## ¿Por qué así?

- Por qué Iceberg y un catálogo REST: [decisión 2](06-decisiones-clave.md#2-iceberg-con-catálogo-rest).
- Por qué DuckDB de un solo nodo: [decisión 3](06-decisiones-clave.md#3-duckdb-en-un-solo-nodo).
- Por qué dbt escribe Iceberg directo: [decisión 4](06-decisiones-clave.md#4-dbt-escribe-iceberg-directo).
- Por qué bronze guarda texto: [decisión 5](06-decisiones-clave.md#5-bronze-como-texto).
- Por qué el estado vive en tablas Iceberg: [decisión 7](06-decisiones-clave.md#7-metadatos-en-iceberg).
- Por qué la CI corre sin Iceberg: [decisión 11](06-decisiones-clave.md#11-ci-sin-infraestructura).
