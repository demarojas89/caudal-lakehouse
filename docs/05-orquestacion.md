# 5. Orquestación

Cómo Airflow decide qué correr y cuándo, sin que nadie escriba un DAG a mano. Lectura: unos 6 minutos.

## Qué hace Airflow acá (y qué no)

Airflow **no mueve datos**. Su trabajo es correr `ducto` y dbt en el orden y en el momento correctos, y mostrar qué pasó. Todo lo que un DAG hace se puede hacer a mano desde la terminal con los mismos comandos (`uv run ducto run source …`, `uv run dbt build …`). Eso es a propósito: se puede desarrollar y depurar sin levantar Airflow, que es lo que más memoria consume.

Airflow corre con [Astro CLI](glosario.md#astro-cli) (Astro Runtime 3.4-1, Airflow 3.4). El proyecto Astro está en `orchestration/`, y sus contenedores se unen a la red del compose de MinIO y Lakekeeper para llegar a `caudal-minio`, `lakekeeper` y `mock-api`.

## Tres tipos de DAG

| DAG | Cuántos | Se dispara | Qué corre |
|---|---|---|---|
| `ducto__source__<nombre>` | Uno por YAML de `pipelines/sources/` (hoy 5) | Por **horario**, el `schedule` del YAML (por ejemplo `0 9 * * 1-5`, las 9 UTC de lunes a viernes, para el BCRA) | `ducto run source <nombre>` |
| `caudal_transform` | Uno | Por **datos**: cualquier tabla bronze nueva | `dbt build` de silver y gold, con [Cosmos](glosario.md#cosmos): una tarea por modelo, seguida de sus tests |
| `ducto__sink__<nombre>` | Uno por YAML de `pipelines/sinks/` (hoy 2) | Por **datos**: las tablas gold que usa el sink | `ducto run sink <nombre>` |

### DAGs generados desde los YAML

Nadie escribe un archivo por DAG. `orchestration/dags/ducto_sources.py` lee `pipelines/sources/*.yaml` y crea un DAG por cada uno; `orchestration/dags/ducto_sinks.py` hace lo mismo con los sinks. Agregar una fuente es escribir su YAML y correr `scripts/orquestacion/preparar.sh`: el DAG aparece solo.

## La cadena por Assets

Un [Asset](glosario.md#asset) de Airflow 3 es un nombre que representa un dato. Una tarea declara que lo **actualiza** (`outlets`) y otro DAG declara que **depende** de él (`schedule`). Cuando la tarea termina bien, Airflow registra un evento sobre el Asset y dispara los DAGs que lo esperan.

```mermaid
sequenceDiagram
    participant S as ducto__source__bcra_tipo_cambio_a3500
    participant A as Airflow (Assets)
    participant T as caudal_transform
    participant K as ducto__sink__reporte_mensual_operadoras

    Note over S: 09:00 UTC, lunes a viernes
    S->>S: ducto run source
    alt hubo filas nuevas
        S->>A: evento bronze.bcra__tipo_cambio_a3500
        A->>T: dispara (cualquier bronze nuevo)
        T->>T: dbt build silver + gold
        T->>A: eventos gold.* (uno por modelo gold)
        A->>K: dispara (cuando llegaron todos sus gold)
        K->>K: ducto run sink
        alt gold cambió
            K->>K: publica y guarda la huella
        else gold igual que la última vez
            K->>K: skipped, no publica
        end
    else sin filas nuevas
        S->>S: skipped, no emite el evento
    end
```

Hay dos detalles que evitan trabajo de más:

- **Un source sin filas nuevas no emite el evento.** `ducto` responde en JSON cuántas filas escribió. Si son cero, la tarea queda `skipped` y dbt no se dispara.
- **Un sink no republica lo mismo.** `caudal_transform` emite los eventos `gold.*` de todos los modelos gold cada vez que corre, cambien o no. El BCRA publica todos los días hábiles, así que sin este control el partner recibiría el mismo reporte todos los días. Por eso `ducto` calcula una [huella](glosario.md#huella) de lo que publicaría y, si es igual a la última, la corrida queda `skipped`.

Un sink que usa varias tablas gold espera a que lleguen **todas**: su `schedule` es la conjunción (`AND`) de sus Assets. `caudal_transform`, en cambio, arranca con **cualquier** bronze nuevo (`OR`).

## Airflow no importa `ducto`

Los DAGs no hacen `import ducto`. Corren el CLI como un proceso aparte (`ducto run source <nombre> --json`) y leen la última línea JSON de la salida (`orchestration/include/caudal_orq/ducto_task.py`). Lo mismo con dbt: Cosmos llama al ejecutable `dbt`.

Ese ejecutable vive en un **entorno virtual propio** dentro de la imagen (`/opt/caudal_venv`, ver `orchestration/Dockerfile`), separado del Python de Airflow:

- **Versiones independientes.** El runtime de Airflow trae Python 3.14 y sus propias dependencias; `ducto` y dbt están probados en 3.12 con las versiones de `uv.lock`. Instalados en el mismo entorno, chocarían.
- **El mismo comportamiento que a mano.** El DAG corre exactamente el comando que se corre en la terminal, con las mismas variables de entorno, y los secretos los resuelve `ducto`, no Airflow.

`scripts/orquestacion/preparar.sh` prepara lo que la imagen necesita: arma el *wheel* de `ducto`, exporta las dependencias fijadas y copia `pipelines/`, `profiles/` y `transform/` a `orchestration/include/caudal/`. Esa carpeta es una **copia generada**: no se edita a mano ni se commitea. Un YAML nuevo se ve con solo correr `preparar.sh`, porque Astro monta `include/`. Un cambio en el código de `ducto` o en las dependencias requiere además `astro dev restart`, para reconstruir la imagen.

## Memoria: una tarea dbt por vez

Cada tarea dbt abre su propio DuckDB, que puede usar hasta 3 GB (`DBT_DUCKDB_MEMORY_LIMIT`). En la primera prueba de punta a punta, Airflow corrió seis tareas dbt en paralelo. La memoria disponible de WSL cayó a ~230 MiB, las tareas murieron con errores engañosos ("Invalid auth token", "Could not resolve hostname") y se cerró el editor ([notas de la fase 6](adr/notas-fase6.md)).

Desde entonces `caudal_transform` corre **una tarea a la vez** (`CAUDAL_DBT_MAX_TASKS=1`) y todos los DAGs tienen `max_active_runs=1`. Así `caudal_transform` tarda unos 90 segundos. En una máquina con más memoria se sube esa variable. Por la misma razón, Airflow se apaga (`bash scripts/dev/bajar.sh`) apenas se termina de usar.

## Tests de los DAGs

`orchestration/tests/test_dags.py` corre dentro del contenedor de Airflow (`cd orchestration && astro dev pytest --env ../.env`). Comprueba, entre otras cosas, que los DAGs se importen sin errores, que haya uno por source y por sink, que el horario sea el del YAML, que `caudal_transform` limite las tareas dbt y que cada sink escuche Assets que `caudal_transform` de verdad publica. La lógica que lee los YAML (`orchestration/include/caudal_orq/`) también se prueba sin Airflow, en `tests/unit/test_orquestacion.py`, que corre en la CI.

## ¿Por qué así?

- Por qué DAGs generados y una cadena por Assets: [decisión 8](06-decisiones-clave.md#8-dags-generados-y-cadena-por-assets).
- Por qué los sinks se disparan por Assets y usan huella: [decisión 9](06-decisiones-clave.md#9-sinks-por-assets-con-huella).
- Por qué el estado vive en el lakehouse y no en Airflow: [decisión 7](06-decisiones-clave.md#7-metadatos-en-iceberg).
