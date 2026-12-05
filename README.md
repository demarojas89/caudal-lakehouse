# caudal-lakehouse

Framework de datos de punta a punta, como proyecto de aprendizaje y portfolio. Caso de uso: **producción de petróleo y gas de Argentina valorizada en USD y ARS**.

- **Ingesta y egreso declarativos en YAML** con un motor propio, `ducto`: conexiones, sources y sinks se describen en `pipelines/` y el motor hace el resto (paginación, incremental, reintentos, estado, dead letter).
- **Lakehouse Iceberg** sobre almacenamiento S3 (MinIO local) con catálogo REST (Lakekeeper).
- **Transformaciones dbt + DuckDB** que leen y escriben Iceberg (silver → gold), con tests y contratos.
- **Orquestación Airflow 3** (Astro CLI): un DAG por source y por sink, generados desde los YAML y encadenados por Assets.
- **Dashboard Evidence** publicado en GitHub Pages desde un snapshot agregado de gold: **[demarojas89.github.io/caudal-lakehouse](https://demarojas89.github.io/caudal-lakehouse/)**.

```mermaid
flowchart LR
    subgraph fuentes["Fuentes"]
        sen["CSV Secretaría de Energía"]
        bcra["API BCRA (A 3500)"]
        eia["API EIA (Brent, Henry Hub)"]
        om["API Open-Meteo (clima)"]
    end
    ingesta["ducto<br/>(YAML)"]
    landing[("landing<br/>archivo original")]
    subgraph lake["Lakehouse Iceberg"]
        bronze[("bronze<br/>texto")]
        silver[("silver<br/>tipado")]
        gold[("gold<br/>dims, hechos, marts")]
    end
    egreso["ducto<br/>(sinks)"]
    partner["API partner"]
    parquet["Parquet para partners"]
    dashboard["snapshot → Evidence<br/>(GitHub Pages)"]

    sen & bcra & eia & om --> ingesta --> landing --> bronze
    bronze -- dbt --> silver -- dbt --> gold
    gold --> egreso
    egreso --> partner
    egreso --> parquet
    gold --> dashboard
```

En Airflow la cadena se arma sola con Assets: cada carga nueva en bronze dispara la transformación, y cada tabla gold actualizada dispara los sinks que la usan.

```mermaid
flowchart LR
    source["DAG por source<br/>ducto__source__*"] -- "Asset bronze.*" --> transform["caudal_transform<br/>(dbt con Cosmos)"]
    transform -- "Assets gold.*" --> sink["DAG por sink<br/>ducto__sink__*"]
```

## Requisitos

Corre en **Ubuntu**, **macOS** (Intel o Apple Silicon: todas las imágenes tienen versión arm64) y **Windows con WSL2**. Lo que cambia entre sistemas es cómo se instala Docker y dónde se le asigna memoria: hacen falta unos **8 GB para Docker**.

| Sistema | Docker y memoria |
|---|---|
| Ubuntu | Docker Engine: `sudo bash scripts/setup/install-docker-wsl.sh` (sirve en Ubuntu, con o sin WSL; requiere systemd) o la [guía oficial](https://docs.docker.com/engine/install/ubuntu/). Después, reabrir la terminal para quedar en el grupo `docker`. Docker usa la memoria de la máquina |
| macOS | [Docker Desktop](https://www.docker.com/products/docker-desktop/) u [OrbStack](https://orbstack.dev/), con 8 GB en la configuración de recursos. `brew install uv astro` instala las otras dos herramientas |
| Windows | WSL2 con Ubuntu y **8 GB** asignados (`%UserProfile%\.wslconfig`, `memory=8GB`; se aplica después de `wsl --shutdown`). Todo corre dentro de WSL, en el filesystem de Linux (`~/projects/caudal-lakehouse`), nunca bajo `/mnt/c`. Docker Engine dentro de WSL, como en Ubuntu |

En todos:

- [`uv`](https://docs.astral.sh/uv/) (Python 3.12 lo instala `uv` según `.python-version`).
- [Astro CLI](https://www.astronomer.io/docs/astro/cli/install-cli) 1.48 para Airflow.
- Node 22 para el dashboard (solo si se quiere construirlo en local).
- Una clave gratuita de la [API de la EIA](https://www.eia.gov/opendata/register.php) para los precios (sin ella, todo funciona menos la valorización).

Puertos usados: 8080 y 5432 quedan para Astro (Airflow y su Postgres), MinIO 9000/9001, Lakekeeper 8181, API simulada 8090.

## Arranque

```bash
sudo bash scripts/setup/configure-hosts.sh       # una vez: `caudal-minio` resuelve también desde el host (Linux, macOS o WSL)
cp .env.example .env                              # y completar EIA_API_KEY (si falta, dejar CAUDAL_DBT_EXCLUDE=tag:eia+)
bash scripts/dev/verificar-entorno.sh             # revisa Docker, memoria, uv, Astro, caudal-minio, .env y puertos
uv sync
bash scripts/dev/levantar.sh                      # compose + bootstrap del lakehouse + Airflow
bash scripts/dev/bajar.sh                         # apaga todo y libera memoria (los datos quedan)
```

`levantar.sh` es idempotente: levanta MinIO, Lakekeeper y la API simulada (`infra/local/docker-compose.yml`), crea buckets, warehouse y namespaces (`infra/local/bootstrap.sh`), copia el proyecto a la imagen de Airflow (`scripts/orquestacion/preparar.sh`) y arranca Astro. La UI de Airflow queda en la URL que imprime Astro al arrancar. Para apagar todo: `bash scripts/dev/bajar.sh` (conserva el lakehouse); con `--borrar-datos` borra también los volúmenes y pide confirmación.

MinIO, Lakekeeper y la API simulada viven en un compose **separado** del de Astro (`infra/local/`); los contenedores de Airflow se unen a su red (`caudal-local_default`) con `orchestration/docker-compose.override.yml`, que además apunta `ICEBERG_CATALOG_URI` y `MOCK_API_URL` a los nombres de servicio. Para trabajar sin Airflow alcanza con el compose: `docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build` y `bash infra/local/bootstrap.sh`.

## De punta a punta, a mano

Con el `.env` cargado (`set -a && . ./.env && set +a`). **Sin `EIA_API_KEY`:** saltear los dos `eia_*` y `export_valorizacion_partner`, y agregar `--exclude tag:eia+` al `dbt build`.

```bash
uv run python -m scripts.energia.descargar_produccion --desde 2018   # CSV de producción a s3://landing-drop
uv run ducto run source energia_produccion_pozos                     # → bronze.energia__produccion_pozos
uv run ducto run source bcra_tipo_cambio_a3500
uv run ducto run source eia_brent_spot
uv run ducto run source eia_henry_hub_spot
uv run dbt build --project-dir transform --profiles-dir transform    # silver + gold
uv run ducto run sink reporte_mensual_operadoras                     # POST a la API simulada
uv run ducto run sink export_valorizacion_partner                    # Parquet a s3://partner-exports
uv run python -m scripts.dashboard.snapshot                          # snapshot para el dashboard
cd dashboard && npm ci && npm run sources && npm run dev             # Evidence en local
```

En Airflow la cadena es automática: cada source tiene su DAG (`ducto__source__<nombre>`, con el `schedule` del YAML), una carga nueva en bronze dispara `caudal_transform` (dbt con Cosmos) y los Assets `gold.*` disparan los DAGs de los sinks (`ducto__sink__<nombre>`).

## Agregar una fuente o un destino

Un YAML en `pipelines/sources/` o en `pipelines/sinks/` y listo: ver las guías [Agregar una fuente](docs/guias/agregar-una-fuente.md) y [Agregar un destino](docs/guias/agregar-un-destino.md). Los YAML tienen JSON Schema (`schemas/ducto.schema.json`) para autocompletar en el editor.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `ducto/` | El motor: spec Pydantic de los YAML, conectores (`file`, `rest_api`), sinks (`rest_api`, `file`), escritura de bronze con PyIceberg, lectura de gold con DuckDB, estado, corridas y dead letter en `ducto_meta`, CLI |
| `pipelines/` | Conexiones, sources y sinks del caso de uso |
| `profiles/` | Perfiles de configuración `local` y `aws` (hosts, buckets y catálogo salen de acá, nunca del código) |
| `transform/` | Proyecto dbt `caudal_transform` (silver y gold sobre Iceberg; target `ci` con fixtures) |
| `orchestration/` | Proyecto Astro: DAGs generados desde `pipelines/` y dbt con Cosmos |
| `dashboard/` | Proyecto Evidence y snapshot versionado ([README](dashboard/README.md)) |
| `mock_api/` | API simulada: paginaciones `page`/`offset`/`cursor` y receptor de los sinks |
| `scripts/` | Utilidades fuera del framework: descarga de la producción, snapshot del dashboard, consola SQL, arranque |
| `infra/local/` | Compose local (MinIO, Lakekeeper, API simulada) y bootstrap |
| `tests/` | Unitarios e integración |
| `docs/` | Diseño, roadmap, planes por fase, ADRs y notas de cada fase |

## Desarrollo

```bash
uv run pytest -q                                  # unitarios (los de integración quedan fuera por defecto)
uv run pytest -m integration -q                   # integración (requiere el compose arriba)
uv run ruff check . && uv run ruff format --check .
uv run ducto validate && uv run ducto schema --check
uv run dbt seed --project-dir transform --profiles-dir transform --target ci    # fixtures de bronze (antes del build)
uv run dbt build --project-dir transform --profiles-dir transform --target ci   # dbt con fixtures, sin red
cd orchestration && astro dev pytest --env ../.env                              # tests de los DAGs
uv run python -m scripts.dev.consultar "select * from lake.gold.dim_empresa limit 5"   # SQL sobre el lakehouse
bash scripts/dev/harlequin.sh                     # IDE SQL en la terminal
```

La CI (`.github/workflows/ci.yml`) corre en cada PR todo lo que no necesita infraestructura: ruff, tests unitarios (incluye un test que rechaza hosts, puertos y rutas locales en el código del motor), `ducto validate`, `ducto schema --check` y dbt con el target `ci`. El dashboard se publica con `.github/workflows/dashboard.yml`.

**Memoria:** con 8 GB para Docker no conviene correr a la vez dbt, Airflow, los tests de integración y el build de Evidence (~3 GB). `caudal_transform` corre una tarea dbt por vez (`CAUDAL_DBT_MAX_TASKS`).

## Estado y limitaciones

- Fases 0 a 9 completas; ver el [roadmap](docs/PLAN.md). La fuente de renovables (Open-Meteo) se agregó solo con YAML. Sigue la fase de nube (AWS).
- La valorización es **indicativa**: precios de referencia internacionales (Brent, Henry Hub), no precios realizados ni regalías.
- La producción se cargó desde Internet Archive porque el portal de datos de la Secretaría estaba caído; diciembre de 2023 está incompleto.
- El perfil `aws` ya tiene su código (Secrets Manager, SigV4 contra Glue o S3 Tables, target `aws` de dbt), pero falta probarlo con una cuenta real; Terraform y el despliegue quedan para entonces ([notas](docs/adr/notas-fase10.md)).

## Documentación

**Para entender el proyecto, empezá por [docs/README.md](docs/README.md):** un recorrido de seis páginas (panorama, recorrido de un dato, lakehouse y medallion, modelo de datos, orquestación y decisiones clave), un glosario y guías para levantarlo, testearlo y agregar fuentes o destinos.

- Decisiones: [docs/adr/README.md](docs/adr/README.md) (ADRs y notas de cada fase)
- Roadmap: [docs/PLAN.md](docs/PLAN.md)
- Diseño original: [docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md](docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md)
