# Levantar y testear

Cómo poner el proyecto a andar en Ubuntu, macOS o Windows con WSL2, cargar los datos, mirarlos y correr los tests. Los comandos son los del [README](../../README.md#arranque); acá se explica qué hace cada uno y cómo saber que salió bien.

## 1. Requisitos

| | Ubuntu | macOS | Windows |
|---|---|---|---|
| Docker | Docker Engine (`sudo bash scripts/setup/install-docker-wsl.sh`, que sirve en Ubuntu con o sin WSL) | Docker Desktop u OrbStack | Docker Engine dentro de WSL2, como en Ubuntu |
| Memoria para Docker | La de la máquina | 8 GB en la configuración de recursos | 8 GB en `%UserProfile%\.wslconfig` (`memory=8GB`, se aplica con `wsl --shutdown`) |
| Dónde va el repo | Cualquier carpeta | Cualquier carpeta | Dentro de WSL (`~/projects/...`), **nunca** en `/mnt/c`: el disco de Windows visto desde Linux es lentísimo |

En los tres: [`uv`](https://docs.astral.sh/uv/) (instala Python 3.12 solo), Astro CLI 1.48 para Airflow, y Node 22 si se quiere construir el dashboard en local. En macOS, `brew install uv astro`.

¿Por qué 8 GB? MinIO, Lakekeeper y la API simulada usan poco. Airflow son cinco contenedores, y cada tarea dbt abre un DuckDB que puede llegar a 3 GB.

## 2. Preparar la máquina (una vez)

```bash
sudo bash scripts/setup/configure-hosts.sh
cp .env.example .env
bash scripts/dev/verificar-entorno.sh
uv sync
```

- **`configure-hosts.sh`** agrega `127.0.0.1 caudal-minio` a `/etc/hosts`. El endpoint S3 del proyecto es `http://caudal-minio:9000` desde todos lados. Dentro de Docker ese nombre ya existe; con esta línea también resuelve en tu máquina, así que el mismo `.env` sirve para los dos lados. El script detecta el sistema operativo. En WSL además pone `generateHosts = false` en `/etc/wsl.conf`, porque si no, WSL reescribe `/etc/hosts` en cada arranque. Correrlo dos veces no hace nada nuevo.
- **`.env`** tiene las credenciales locales. Los valores de `.env.example` sirven tal cual, salvo `EIA_API_KEY`: es una [clave gratuita](https://www.eia.gov/opendata/register.php) para los precios. Sin ella todo funciona menos la valorización; en ese caso, dejar `CAUDAL_DBT_EXCLUDE=tag:eia+` para que dbt y Airflow salteen los modelos que la usan. `.env` nunca se commitea.
- **`verificar-entorno.sh`** revisa todo lo anterior sin cambiar nada: Docker y su memoria, `uv`, Astro, Node, que `caudal-minio` resuelva, que `.env` tenga todas las claves y que los puertos estén libres. Cada línea empieza con `OK`, `AVISO` (funciona, pero conviene mirarlo) o `FALTA` (hay que resolverlo). Termina con "Listo para bash scripts/dev/levantar.sh" si no falta nada.
- **`uv sync`** crea el entorno de Python con las versiones fijadas en `uv.lock`.

## 3. Levantar

```bash
bash scripts/dev/levantar.sh
```

Hace cuatro cosas, y se puede correr las veces que haga falta:

1. **Compose local** (`infra/local/docker-compose.yml`): MinIO en los puertos 9000 y 9001, Lakekeeper en el 8181 con su Postgres, y la API simulada en el 8090. Espera a que los cuatro estén `healthy`.
2. **Bootstrap** (`infra/local/bootstrap.sh`): crea los buckets (`landing`, `landing-drop`, `warehouse`, `partner-exports`), el warehouse `lake` en Lakekeeper y los namespaces `bronze`, `silver`, `gold` y `ducto_meta`. Si ya existen, no los toca.
3. **Preparar Airflow** (`scripts/orquestacion/preparar.sh`): copia `ducto`, sus dependencias, `pipelines/`, `profiles/` y `transform/` a `orchestration/include/caudal/`.
4. **Airflow** con Astro CLI: `astro dev start`, o `restart` si ya estaba corriendo. La UI queda en la URL que imprime Astro (http://localhost:8080).

**Para trabajar sin Airflow**, que es lo que más memoria usa, alcanza con los dos primeros pasos:

```bash
docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build --wait
bash infra/local/bootstrap.sh
```

**Para apagar:** `bash scripts/dev/bajar.sh` apaga Airflow y el compose, y los datos quedan. Con `--borrar-datos` borra también los volúmenes, o sea el lakehouse entero, y pide confirmación.

## 4. Cargar los datos

Con el compose arriba y el `.env` cargado en la terminal (`set -a && . ./.env && set +a`), se sigue la sección [De punta a punta, a mano](../../README.md#de-punta-a-punta-a-mano) del README: bajar los CSV de producción, correr los cinco sources, `dbt build` y los sinks. Como referencia (WSL2 con 8 GB):

- La descarga de la producción 2020-2023 trae 4 CSV de entre 268 y 292 MiB cada uno. Lo que más tarda es la red.
- `ducto run source energia_produccion_pozos` es rápido: en la fase 2, tres años (2,8 millones de filas) entraron a bronze en 14,8 s, con 1 GB de memoria ([notas de la fase 2](../adr/notas-fase2.md)).
- `dbt build` con la EIA cargada corre 77 nodos, entre modelos y tests. El 2026-12-04 terminó con 74 PASS, 3 avisos (WARN) y 0 errores.

Si algo falla a mitad de camino, se corre de nuevo: los sources retoman desde su estado y silver no duplica.

## 5. Mirar los datos

Tres formas, todas con el catálogo adjunto como `lake` (por ejemplo `lake.gold.dim_pozo`):

| Herramienta | Comando | Para qué |
|---|---|---|
| Consola SQL | `uv run python -m scripts.dev.consultar "select ..."` | Una consulta rápida. Sin argumentos abre un modo interactivo |
| Harlequin | `bash scripts/dev/harlequin.sh` | Un IDE SQL en la terminal, con el árbol de tablas y autocompletado |
| UI de DuckDB | `bash scripts/dev/duckdb_ui.sh` | Una UI web en http://localhost:4213. Usa DuckDB 1.5.6 aparte, porque la UI no funciona con la 2.0.1 del proyecto |

Además, la consola web de MinIO (http://localhost:9001, usuario y clave `S3_ACCESS_KEY` y `S3_SECRET_KEY` del `.env`) muestra los buckets, con landing y los Parquet de Iceberg. Para empezar, la página [Recorrido de un dato](../02-recorrido-de-un-dato.md) tiene consultas listas.

## 6. Tests

| Nivel | Comando | Necesita | Qué prueba |
|---|---|---|---|
| Unitarios | `uv run pytest -q` | Nada | El motor con dobles de prueba, los generadores de DAGs, los scripts de shell, la documentación (rutas y enlaces) y que no haya hosts ni puertos en el código |
| dbt con datos de prueba | `uv run dbt seed --project-dir transform --profiles-dir transform --target ci` y después `uv run dbt build ... --target ci` | Nada | Todos los modelos y tests de dbt sobre CSV chicos en un DuckDB local |
| Integración | `uv run pytest -m integration -q` | El compose arriba | Escritura y lectura real de Iceberg, conectores contra la API simulada, sinks, estado y dead letter. Cada test crea sus propios namespaces y los borra al terminar, así que no toca las tablas reales |
| DAGs | `cd orchestration && astro dev pytest --env ../.env` | Docker (corre en un contenedor de Airflow) | Que los DAGs se importen y se encadenen como deben |
| Lint | `uv run ruff check . && uv run ruff format --check .` | Nada | Estilo y errores comunes de Python |

La CI de GitHub (`.github/workflows/ci.yml`) corre en cada push los que no necesitan nada: lint, unitarios, `ducto validate`, `ducto schema --check` y dbt con el target `ci`. Los de integración y los de DAGs se corren en local.

**Ojo con la memoria:** no conviene correr a la vez dbt, Airflow, los tests de integración y el build del dashboard (`npm run build:strict`, unos 3 GB).

## 7. Problemas comunes

| Síntoma | Causa | Qué hacer |
|---|---|---|
| `Could not resolve host: caudal-minio`, o `verificar-entorno.sh` dice `FALTA caudal-minio` | Falta la línea en `/etc/hosts`, o WSL la borró al reiniciar | `sudo bash scripts/setup/configure-hosts.sh`. En WSL, después `wsl --shutdown` desde Windows para que tome `generateHosts = false` |
| La PC se pone lentísima o se cuelga con Airflow arriba; tareas que fallan con "Invalid auth token" o "Could not resolve hostname" | Memoria agotada: varias tareas dbt en paralelo, o Airflow más otro proceso pesado | Dejar `CAUDAL_DBT_MAX_TASKS=1`, darle 8 GB a Docker y apagar Airflow (`bash scripts/dev/bajar.sh`) cuando no se usa |
| `dbt build` falla en los modelos de valorización o precios | No hay datos de la EIA (falta `EIA_API_KEY`) | Cargar la clave y correr los sources `eia_*`, o agregar `--exclude tag:eia+` (y dejar `CAUDAL_DBT_EXCLUDE=tag:eia+` para Airflow) |
| Airflow no muestra un DAG nuevo, o corre una versión vieja de un modelo | `orchestration/include/caudal/` es una copia y está desactualizada | `bash scripts/orquestacion/preparar.sh`. Si cambió el código de `ducto` o una dependencia, además `cd orchestration && astro dev restart --env ../.env` |
| El contenedor de la API simulada queda `unhealthy` | Una dependencia nueva rompió FastAPI al reconstruir la imagen | Las dependencias ya están fijadas en `mock_api/requirements.txt`. Si se toca ese archivo, tienen que coincidir con `uv.lock` (lo verifica un test) |
| `astro dev start` falla con "port is already allocated" | Otro proceso o contenedor usa el 8080 o el 5432 | `verificar-entorno.sh` dice cuál. Liberarlo: esos puertos quedan para Astro |
| `dbt build --full-refresh` falla | La materialización de Iceberg no soporta el renombre que hace `--full-refresh` | Para reconstruir un incremental, borrar la tabla con PyIceberg (`catalog.drop_table`) y correr dbt de nuevo ([Lakehouse y medallion](../03-lakehouse-medallion.md#incrementales-con-merge)) |
