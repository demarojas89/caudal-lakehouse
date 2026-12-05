# Glosario

Los términos que aparecen en la documentación, cada uno con lo que significa en general y cómo se usa en este proyecto. Las páginas enlazan acá la primera vez que nombran uno.

## Lakehouse

Un "lago" de archivos baratos en almacenamiento de objetos (S3 o MinIO) al que se le suman garantías de base de datos: tablas con esquema, transacciones y versiones. Acá es MinIO con tablas [Iceberg](#iceberg) registradas en un [catálogo REST](#catálogo-rest).

## Medallion

La forma de ordenar un lakehouse en capas de calidad creciente: **bronze** (el dato tal como llegó), **silver** (limpio y tipado) y **gold** (listo para consumir). Acá se suman **landing**, antes de bronze, y `ducto_meta` para los metadatos del motor. Ver [Lakehouse y medallion](03-lakehouse-medallion.md).

## Landing

El bucket donde `ducto` deja el archivo o la respuesta HTTP **original**, sin tocar, antes de escribir bronze. Sirve para auditar y para volver a cargar sin pedirle de nuevo a la fuente.

## Iceberg

Apache Iceberg, un formato de tabla abierto: los datos van en archivos Parquet y al lado hay archivos de metadata que dicen qué archivos forman la tabla en cada versión. Permite transacciones, cambios de esquema y leer la tabla tal como estaba antes, con cualquier motor (DuckDB, Spark, Trino, Athena).

## Snapshot

En Iceberg, cada versión de una tabla: cada escritura confirmada crea un snapshot nuevo. En el dashboard, en cambio, "snapshot" es el Parquet agregado de gold que se commitea a mano (`scripts/dashboard/snapshot.py`). Son dos cosas distintas con el mismo nombre.

## Catálogo REST

El servicio que sabe qué tablas Iceberg existen y dónde está la metadata vigente de cada una. Los motores le preguntan por HTTP con un protocolo estándar (Iceberg REST). Acá es **Lakekeeper**; en AWS sería Glue Data Catalog o S3 Tables.

## Namespace

La "carpeta" lógica del catálogo donde viven las tablas, como un schema de base de datos. Acá hay cuatro: `bronze`, `silver`, `gold` y `ducto_meta`.

## PyIceberg

La librería de Python para leer y escribir tablas Iceberg. `ducto` la usa para escribir bronze y `ducto_meta`.

## DuckDB

Un motor SQL que corre dentro del proceso (sin servidor), muy rápido sobre Parquet y con soporte para Iceberg. Lo usan dbt (para transformar) y los sinks de `ducto` (para leer gold).

## dbt

Una herramienta para escribir transformaciones como `SELECT` en archivos SQL. dbt arma el orden de ejecución, crea las tablas y corre los tests. Acá usa el adaptador **dbt-duckdb**, así que el SQL lo ejecuta DuckDB.

## Materialización

Cómo dbt convierte un modelo en un objeto: vista, tabla, incremental. El proyecto usa una propia, `iceberg_table`, porque la `table` estándar de dbt-duckdb hace un renombre que el catálogo REST no soporta ([ADR-001](adr/0001-escritura-iceberg.md)).

## Incremental y merge

Un modelo incremental procesa solo lo nuevo en lugar de reconstruir toda la tabla. Con la estrategia **merge** (o *upsert*), las filas cuya clave ya existe se actualizan y las demás se insertan. Silver lo usa para quedarse con la última versión de cada registro.

## Contrato

En dbt, la declaración de las columnas y sus tipos que un modelo **promete**. Si el SQL devuelve otra cosa, el build falla antes de escribir. Los modelos gold tienen contrato porque otros (dashboard y sinks) dependen de ellos.

## Source

En `ducto`, un YAML que describe de dónde se trae un dato (API o archivos), cómo se recorre y a qué tabla de bronze va. Ver `pipelines/sources/`.

## Sink

En `ducto`, un YAML que describe adónde se manda una tabla gold: una API (`rest_api`) o un archivo Parquet o CSV en un bucket (`file`). Ver `pipelines/sinks/`.

## Conexión

En `ducto`, un YAML con **dónde** está un sistema (URL o bucket) y **cómo** autenticarse. Sources y sinks la nombran; los secretos se referencian como `${secret:NOMBRE}` y nunca van en el YAML.

## Perfil

El archivo de `profiles/` que dice dónde está todo en un entorno: almacenamiento, catálogo y de dónde salen los secretos. Hay dos, `local` y `aws`. El código no tiene ni un host ni un puerto: todo sale del perfil y de variables de entorno.

## Estado incremental

Lo que `ducto` recuerda de cada source para la próxima corrida: hasta qué fecha trajo (lo que a veces se llama *watermark*) o qué archivos ya procesó. Se guarda en la tabla `ducto_meta.state`.

## ETag

Un identificador que S3 le da a cada versión de un archivo: si el contenido cambia, cambia el ETag. El conector `file` lo usa para saber si un archivo ya se cargó o si se republicó con correcciones.

## Dead letter

El lugar donde quedan los lotes que un sink no pudo entregar después de los reintentos: la tabla `ducto_meta.dead_letter`. Así un error no se pierde ni frena el resto de la publicación.

## Huella

Un resumen (cantidad de filas más un hash del contenido y de la configuración) de lo que un sink publicaría. Si es igual a la de la última publicación, la corrida queda `skipped` y no se manda nada repetido.

## At-least-once

"Al menos una vez": la garantía de entrega de los sinks. Ningún lote se pierde, pero si algo falla a mitad de camino un lote puede llegar dos veces, así que el receptor tiene que tolerar duplicados.

## DAG

En Airflow, un flujo de tareas con dependencias (*Directed Acyclic Graph*). Acá cada source y cada sink tiene su DAG, generado desde su YAML.

## Asset

En Airflow 3, un nombre que representa un dato (por ejemplo `bronze.energia__produccion_pozos`). Una tarea **publica** un evento sobre el Asset cuando lo actualiza, y los DAGs que lo tienen como `schedule` se disparan solos. Es lo que encadena ingesta, transformación y sinks.

## Cosmos

Astronomer Cosmos, la librería que convierte un proyecto dbt en un DAG de Airflow, con una tarea por modelo. Arma el DAG `caudal_transform`.

## Astro CLI

La herramienta de Astronomer para correr Airflow en local con Docker (`astro dev start`) y desplegarlo en su nube. Arma la imagen desde `orchestration/Dockerfile`.
