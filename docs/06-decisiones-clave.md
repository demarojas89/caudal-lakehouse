# 6. Decisiones clave

Las doce decisiones que más condicionan el proyecto, cada una con el problema, las alternativas, lo que se eligió y lo que cuesta. Lectura: unos 11 minutos.

El detalle está en los [ADR](adr/README.md) (registros de decisiones de arquitectura) y en las notas de cada fase. Esta página los resume para leerlos de corrido.

| # | Decisión | En una línea |
|---|---|---|
| 1 | [Motor propio `ducto`](#1-motor-propio-ducto) | Construir el núcleo de ingesta en lugar de configurar dlt o Airbyte |
| 2 | [Iceberg con catálogo REST](#2-iceberg-con-catálogo-rest) | Formato abierto y la misma interfaz en local y en AWS |
| 3 | [DuckDB en un solo nodo](#3-duckdb-en-un-solo-nodo) | El volumen entra en una máquina; Spark sería infraestructura de más |
| 4 | [dbt escribe Iceberg directo](#4-dbt-escribe-iceberg-directo) | Con una materialización propia, probada antes de construir lo demás |
| 5 | [Bronze como texto](#5-bronze-como-texto) | La carga no falla por un dato raro; los tipos se deciden en silver |
| 6 | [Landing guarda el original](#6-landing-guarda-el-original) | Recargar sin volver a pedirle a la fuente |
| 7 | [Metadatos en Iceberg](#7-metadatos-en-iceberg) | Estado, corridas y dead letter en el mismo lakehouse |
| 8 | [DAGs generados y cadena por Assets](#8-dags-generados-y-cadena-por-assets) | Un YAML crea su DAG; los datos disparan lo que sigue |
| 9 | [Sinks por Assets, con huella](#9-sinks-por-assets-con-huella) | Publicar solo cuando gold cambió; al menos una vez |
| 10 | [Dashboard desde un snapshot manual](#10-dashboard-desde-un-snapshot-manual) | Sitio estático y público, sin servidor ni tokens |
| 11 | [CI sin infraestructura](#11-ci-sin-infraestructura) | dbt sobre datos de prueba; minutos y sin secretos |
| 12 | [Perfiles y cero hosts en el código](#12-perfiles-y-cero-hosts-en-el-código) | Pasar a AWS cambiando configuración, no código |

## 1. Motor propio `ducto`

**Problema.** La ingesta y el egreso tenían que ser declarativos: agregar una fuente debería ser escribir un YAML, no código.

**Alternativas.** Usar dlt por debajo de YAML propios; Airbyte o Meltano; un motor propio con dlt como plugin para el conector REST.

**Elección.** Un motor propio y chico, con tres tipos de recurso (conexión, source y sink) validados con Pydantic y un **alcance de conectores fijo**: `file` y `rest_api` para entrar, `rest_api` y `file` para salir. La prueba de que funciona fue la fuente de Open-Meteo: se agregó solo con YAML, sin tocar una línea de `ducto/` ([notas de la fase 9](adr/notas-fase9.md)).

**Costo aceptado.** Hay que mantenerlo. Por eso el alcance está cerrado, y un conector nuevo (una base de datos, Kafka) es trabajo de verdad, no configuración. dlt habría sido más rápido, pero el objetivo de aprendizaje era construir ese núcleo. Airbyte, además, es demasiado pesado para 8 GB. Fuente: [ADR-002](adr/0002-motor-propio-ducto.md).

## 2. Iceberg con catálogo REST

**Problema.** Las tablas tenían que ser transaccionales, legibles por cualquier motor y portables a la nube.

**Alternativas.** Parquet suelto (sin transacciones ni versiones); un catálogo SQL de PyIceberg, Hive Metastore o Nessie.

**Elección.** Tablas [Iceberg](glosario.md#iceberg) con **Lakekeeper**, un catálogo que habla el protocolo estándar Iceberg REST. PyIceberg, DuckDB y Airflow usan el mismo endpoint. En AWS, Glue Data Catalog y S3 Tables hablan el mismo protocolo, así que cambia la configuración y no el código.

**Costo aceptado.** Dos servicios más en el compose (Lakekeeper y su Postgres, unos 250 MB). Y un ajuste: el warehouse va sin *remote signing* porque PyIceberg 0.12 tiene un bug con eso, así que cada cliente usa sus propias credenciales de S3. Fuente: [ADR-003](adr/0003-catalogo-rest-lakekeeper.md).

## 3. DuckDB en un solo nodo

**Problema.** Hacía falta un motor de cómputo para transformar unas 950.000 filas por año de producción (3,8 millones en 2020-2023) en una máquina con 8 GB para Docker.

**Alternativas.** Spark o Trino, que distribuyen el trabajo en varios nodos.

**Elección.** [DuckDB](glosario.md#duckdb), embebido en dbt y en los sinks. Sin servidor y sin clúster. En la prueba de concepto, un año completo (961.051 filas) se cargó a bronze en 1,7 s y el `merge` incremental de silver tardó 3,3 s, sin pasar de 1,6 GB de memoria.

**Costo aceptado.** El tope es la memoria de una máquina: varias tareas dbt en paralelo la agotan, y por eso corren de a una ([orquestación](05-orquestacion.md#memoria-una-tarea-dbt-por-vez)). Como el formato es abierto, si el volumen crece se puede poner Trino o Spark sobre las mismas tablas. Fuente: diseño, sección 3, y [ADR-001](adr/0001-escritura-iceberg.md).

## 4. dbt escribe Iceberg directo

**Problema.** El mayor riesgo técnico del diseño: que DuckDB y dbt no pudieran escribir Iceberg de forma confiable.

**Alternativas.** Se definieron tres planes antes de escribir el resto del proyecto. Plan A: dbt-duckdb escribe Iceberg directo. Plan B: DuckDB materializa y PyIceberg registra la tabla. Plan C: Iceberg solo en bronze y silver, y gold en Parquet o DuckDB.

**Elección.** **Plan A**, probado con datos reales en una prueba de concepto (fases 0 y 1). La materialización `table` de dbt-duckdb no servía, porque hace un renombre que el catálogo REST rechaza, así que se escribió una propia: [`iceberg_table`](03-lakehouse-medallion.md#la-materialización-iceberg_table).

**Costo aceptado.** Una materialización propia que mantener, y `--full-refresh` no funciona: un incremental se reconstruye borrando la tabla. Cuando las columnas cambian, el reemplazo no es atómico. Fuente: [ADR-001](adr/0001-escritura-iceberg.md).

## 5. Bronze como texto

**Problema.** Los CSV de producción traen 38 columnas. Si `ducto` infiere los tipos, un valor raro en una columna numérica rompe la carga, y la inferencia puede dar tipos distintos entre años. En una API pasa lo mismo: una página donde todos los valores son enteros cambiaría una columna decimal a entera.

**Alternativas.** Inferir los tipos en la ingesta, o declararlos en el YAML del source.

**Elección.** Bronze guarda **todas las columnas como texto**, tanto de CSV como de APIs, y el tipado se hace en silver con `cast` y `try_cast`. Así bronze es de verdad "el crudo como tabla".

**Costo aceptado.** Bronze no sirve para consultar directo sin castear, y los errores de tipo aparecen en silver y no en la carga. A cambio, ninguna carga falla por un dato de la fuente, y una regla de tipado nueva se aplica corriendo dbt de nuevo, sin volver a pedir los datos. Fuente: notas de las fases [2](adr/notas-fase2.md) y [3](adr/notas-fase3.md).

## 6. Landing guarda el original

**Problema.** Si una regla de bronze o silver estaba mal, o hay que auditar qué mandó la fuente un día, hace falta el dato tal cual llegó. Muchas fuentes no permiten pedir de nuevo el pasado: el portal de datos de la Secretaría estaba caído cuando se construyó el proyecto.

**Alternativas.** Escribir bronze directo desde la respuesta, sin guardar el crudo.

**Elección.** `ducto` copia cada archivo o respuesta HTTP **sin tocar** al bucket `landing`, con una ruta por source, fecha y corrida, y recién después escribe bronze desde esa copia.

**Costo aceptado.** Almacenamiento duplicado: los CSV de producción 2020-2023 ocupan unos 1,1 GiB en landing, además de lo que ocupa bronze. En S3, ese costo se baja con reglas de ciclo de vida. Fuente: diseño, sección 5.1.

## 7. Metadatos en Iceberg

**Problema.** El motor tiene que recordar hasta dónde llegó cada source, registrar cada corrida y guardar los lotes que no pudo entregar.

**Alternativas.** Archivos JSON en S3, una base relacional aparte, o la base de Airflow.

**Elección.** Tres tablas Iceberg en `ducto_meta`: `state` (solo *append*; el estado vigente es la fila más nueva), `runs` y `dead_letter`. El estado se guarda **después** de confirmar los datos: si la escritura falla, el estado no avanza y la próxima corrida reintenta.

**Costo aceptado.** Escribir en Iceberg es más lento que en una base relacional, y para un estado de pocas filas parece exagerado. A cambio, `ducto` no depende de Airflow ni de otra base de datos, y sus metadatos se consultan con el mismo SQL que los datos: la página de salud del dashboard lee `runs`. Fuente: [ADR-004](adr/0004-metadatos-en-iceberg.md).

## 8. DAGs generados y cadena por Assets

**Problema.** Los pipelines se declaran en YAML, así que escribir los DAGs a mano duplicaría la información. Y encadenar por horario (dbt a las 10, por si la ingesta ya terminó) es frágil.

**Alternativas.** DAGs escritos a mano; un DAG único con todo; disparar dbt por horario.

**Elección.** Un DAG por source y por sink, **generados** leyendo `pipelines/`. Las cadenas van por **Assets**: un bronze nuevo dispara `caudal_transform`, y gold dispara los sinks. Airflow no importa `ducto`: lo corre por CLI desde un entorno virtual propio de la imagen. Ver [Orquestación](05-orquestacion.md).

**Costo aceptado.** Hay que copiar el proyecto a la imagen (`preparar.sh`), y un cambio en `ducto` exige reconstruirla. Además, `caudal_transform` reconstruye todo gold con cualquier bronze nuevo, aunque el cambio afecte a un solo modelo. Fuente: [ADR-005](adr/0005-orquestacion-astro-y-assets.md).

## 9. Sinks por Assets, con huella

**Problema.** Gold se reconstruye cada vez que llega un tipo de cambio nuevo, o sea todos los días hábiles, aunque lo que publica un sink no haya cambiado. Mandarle al partner el mismo reporte todos los días es ruido.

**Alternativas.** Sinks por horario (cron); comparar contra lo que tiene el receptor; entrega *exactly-once* con transacciones distribuidas.

**Elección.** Los sinks se disparan **solo por Assets**: su YAML no tiene horario. Antes de publicar, `ducto` calcula una [huella](glosario.md#huella) y, si es igual a la última, la corrida queda `skipped`. La entrega es **al menos una vez**: un lote que falla va a `dead_letter`, la huella no se guarda y el próximo disparo reenvía todo.

**Costo aceptado.** El receptor puede recibir duplicados después de una falla parcial y tiene que deduplicar por clave. Un partner que espere un envío diario aunque no haya cambios no lo recibe. Que gold tenga [contratos](glosario.md#contrato) protege a estos consumidores: un cambio de columnas rompe el build de dbt antes de llegar al partner. Fuente: [ADR-006](adr/0006-sinks-por-assets-y-huella.md).

## 10. Dashboard desde un snapshot manual

**Problema.** El dashboard tenía que ser público y sin servidor, y GitHub Pages no llega al lakehouse local.

**Alternativas.** Metabase o Superset en Docker (sin link público y pesados); solo SQL y dbt docs (nadie ve nada sin clonar); un pipeline que escriba el snapshot en git.

**Elección.** **Evidence** genera un sitio estático desde un snapshot **agregado** de gold y de `ducto_meta.runs` (Parquet, unos 170 KiB). El snapshot lo genera `scripts/dashboard/snapshot.py`, se actualiza **a mano** y se commitea. GitHub Actions publica el sitio.

**Costo aceptado.** El sitio muestra el estado del último snapshot, no el de ahora. No se publica nada a nivel pozo y mes, y cada tabla tiene un tope de 50.000 filas. Ningún proceso automático escribe en git ni guarda un token de GitHub. Fuente: [ADR-007](adr/0007-dashboard-con-snapshot-manual.md).

## 11. CI sin infraestructura

**Problema.** La CI corre en cada push, y levantar MinIO, Lakekeeper y la API simulada en cada corrida sería lento y frágil.

**Alternativas.** Levantar el compose en GitHub Actions; no probar dbt en la CI.

**Elección.** La CI corre lo que no necesita servicios: lint, tests unitarios, validación de los YAML y `dbt build --target ci`. Ese target lee datos de prueba (`transform/seeds/ci/`) en un DuckDB local; `iceberg_table` funciona igual. La lectura y escritura real de Iceberg la cubren los tests de integración, que corren en local con el compose arriba.

**Costo aceptado.** Un problema que solo aparece con Iceberg real, por ejemplo del catálogo, no lo detecta la CI. Y una fuente nueva que use dbt necesita su archivo de datos de prueba. Fuente: [ADR-008](adr/0008-ci-sin-iceberg.md).

## 12. Perfiles y cero hosts en el código

**Problema.** Todo corre en local, pero el destino es AWS, y migrar no debería significar buscar `localhost` por todo el código.

**Alternativas.** Variables sueltas en el código con valores por defecto locales; ramas de código por entorno.

**Elección.** Todo lo que depende del entorno (almacenamiento, catálogo, proveedor de secretos) vive en un [perfil](glosario.md#perfil): `profiles/local.yaml` o `profiles/aws.yaml`. Los secretos se referencian como `${secret:NOMBRE}`: en local salen de `.env`, y en AWS, de Secrets Manager. Un test (`tests/unit/test_sin_hardcoding.py`) falla si aparece un host, un puerto, un bucket o una ruta local en el código de `ducto/`.

**Costo aceptado.** Una capa de indirección más para leer. El código de AWS está escrito y probado hasta el error 403 de Glue con claves falsas, pero no contra una cuenta real. Fuente: diseño, sección 2, y [notas de la fase 10](adr/notas-fase10.md).

## Qué haría distinto con más escala

Ninguna de estas cosas hace falta con el volumen actual. Son el próximo paso si el proyecto creciera:

- **Mantenimiento de Iceberg.** Bronze solo crece, y cada corrida de gold deja un snapshot nuevo. Con más volumen o en AWS hay que compactar archivos chicos y borrar snapshots viejos de forma periódica. Glue no lo hace solo ([notas de la fase 10](adr/notas-fase10.md)).
- **Más de un nodo.** Si los datos dejan de entrar en una máquina, Trino o Spark pueden leer y escribir las mismas tablas, gracias al formato abierto y al catálogo REST. En una máquina más grande, el primer paso es más simple: subir `CAUDAL_DBT_MAX_TASKS`.
- **Transformaciones más selectivas.** Hoy cualquier bronze nuevo reconstruye todo gold. Con más modelos convendría que cada bronze dispare solo los modelos que dependen de él.
- **Desplegar en la nube.** La fase 10b del [roadmap](PLAN.md): Terraform para S3, Glue y Secrets Manager, la primera corrida real y `astro deploy`. Crea recursos con costo, así que queda para cuando haya una cuenta de AWS.
