# CLAUDE.md — caudal-lakehouse

Proyecto personal de **aprendizaje y portfolio**: framework de datos de punta a punta. Ingesta **declarativa en YAML** con un motor propio (`ducto`); lakehouse **Iceberg** (MinIO + Lakekeeper); transformaciones **dbt + DuckDB**; orquestación **Airflow 3 vía Astro CLI**; dashboard **Evidence** en GitHub Pages. Caso de uso: producción de petróleo y gas de Argentina valorizada en USD/ARS. Nube futura: AWS.

**Respondé siempre en español.**

## Leer primero

1. Diseño aprobado: `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md`, y el de la **migración a AWS** (2026-12-10), que lo reemplaza en parte: `docs/superpowers/specs/2026-12-10-aws-athena-terraform-design.md`
2. Roadmap por fases: `docs/PLAN.md`
3. Plan detallado de la fase en curso: `docs/superpowers/plans/` (el de fecha más reciente)
4. Decisiones tomadas después del diseño: `docs/adr/`
5. Documentación para lectores (recorrido, glosario y guías): `docs/README.md`. Si un cambio la contradice, se actualiza en el mismo commit.

No reabras decisiones del diseño ni de los ADR sin que el usuario lo pida.

## Estado actual

<!-- Actualizar al cerrar cada tarea o fase. -->
- Diseño y plan de las Fases 0-1 aprobados (2026-12-02).
- Fase 0, Task 1 completa (2026-12-02): repo en `~/projects/caudal-lakehouse`, `uv` + Python 3.12, Astro CLI 1.48, Docker Engine 29.10 en WSL (usuario en grupo `docker`), `.wslconfig` con `memory=8GB` (requiere `wsl --shutdown` para aplicar).
- Fase 0, Task 2 completa: compose local (Silo como MinIO, Lakekeeper 0.15.1), bootstrap idempotente y smoke test. Notas para el ADR-001 en `docs/adr/notas-poc-fase0-1.md`.
- Fase 1, Task 3 completa: bronze con PyIceberg (`poc/bronze.py`). Endpoint S3 único `caudal-minio` (alias en Docker + `/etc/hosts` en WSL); ver notas del ADR.
- Fase 1, Task 4 completa: dbt-duckdb lee bronze y escribe silver en Iceberg (plan A para tablas) con la materialización propia `iceberg_table`. Warehouse sin remote signing ni STS (bug de PyIceberg). Detalle en las notas del ADR.
- Fase 1, Task 5 completa: silver incremental con `merge` (plan A confirmado) y medición con 2021 real (961k filas, segundos, <1,6 GB).
- Proyecto renombrado (2026-12-02): **caudal-lakehouse** (antes `data-mini-framework`), motor y CLI **`ducto`** (antes `dmf`), proyecto dbt en `transform/` (`caudal_transform`), namespace `ducto_meta`, endpoint `caudal-minio`. La PoC (`poc/dbt_poc`) conserva su nombre.
- Fase 1, Task 6 completa: **ADR-001 aceptado, plan A** (`docs/adr/0001-escritura-iceberg.md`). Fases 0 y 1 cerradas.
- Fase 2 completa (2026-12-03): núcleo `ducto` (perfiles, spec, CLI, landing, bronze, `ducto_meta`), conector `file`, `transform/` con `silver.produccion_pozo_mensual` y producción real cargada desde Internet Archive (el portal estaba caído). Decisiones y mediciones en `docs/adr/notas-fase2.md`.
- Fase 3 completa salvo la EIA (2026-12-03): conector `rest_api`, API simulada (`mock_api/`, puerto 8090) y BCRA A 3500 cargado. **La EIA espera `EIA_API_KEY` en `.env`** (ver `docs/adr/notas-fase3.md`).
- Fase 4 completa (2026-12-03): silver (cotizaciones, precios, pozos), gold (dimensiones, `fct_produccion_mensual`, `fct_valorizacion_mensual`, marts de operadora, cuenca y declinación) con contratos, y target `ci` sin infraestructura. Producción real 2018-2023 en el lakehouse (diciembre de 2023 incompleto). En local se corre `--exclude tag:eia+` hasta tener la clave de la EIA. Ver `docs/adr/notas-fase4.md`.
- Fase 5 completa (2026-12-03): proyecto Astro en `orchestration/` (runtime 3.4-1, Airflow 3.4), un DAG por source generado desde los YAML, `caudal_transform` con Cosmos disparado por Assets de bronze y Assets `gold.*` publicados. `ducto` y dbt corren en un venv propio de la imagen. Ver `docs/adr/notas-fase5.md`.
- Fase 6 completa (2026-12-03; **retirada el 2026-12-10**): sinks `rest_api` (lotes, mapeo, reintentos, dead letter en `ducto_meta.dead_letter`) y `file` (Parquet/CSV a `partner-exports`), `kind: sink` en `pipelines/sinks/`, huella para no republicar lo mismo (corrida `skipped`) y un DAG por sink disparado por los Assets `gold.*`. Ver `docs/adr/notas-fase6.md`.
- EIA cargada (2026-12-03): Brent y Henry Hub en bronze, `dbt build` completo sin exclusiones y `export_valorizacion_partner` probado (sink retirado el 2026-12-10). En `.env`, `CAUDAL_DBT_EXCLUDE` quedó vacío.
- Fase 7 completa (2026-12-03): dashboard Evidence 40.1.8 en `dashboard/` (producción, valorización, declinación, salud) desde un snapshot Parquet versionado (`scripts/dashboard/snapshot.py`) y workflow de GitHub Pages. Node 22.23.5 en `~/.local`. Ver `docs/adr/notas-fase7.md`.
- Fase 8 completa (2026-12-03): CI en `.github/workflows/ci.yml` (sin infraestructura), README completo, guía `docs/guias/agregar-una-fuente.md` y ADRs 002–008 (`docs/adr/README.md`). `pytest` excluye la integración por defecto. Ver `docs/adr/notas-fase8.md`.
- Las fases 2 a 8 se ejecutaron de forma autónoma: las decisiones tomadas sin el usuario están listadas en las notas de cada fase, para revisar.
- Fase 9 completa (2026-12-03): fuente Open-Meteo solo con YAML (`git diff` vacío en `ducto/`), silver y gold de clima (`mart_renovables_mensual`) y página *Recurso renovable*. Cadena verificada en Airflow, incluida la EIA. Ver `docs/adr/notas-fase9.md`.
- Fase 10a completa (2026-12-03, sin cuenta de AWS): resolver de Secrets Manager, SigV4 en PyIceberg y DuckDB (Glue o S3 Tables) y target `aws` de dbt; probados hasta el 403 de Glue con claves falsas. Ver `docs/adr/notas-fase10.md`.
- Portabilidad (2026-12-04): `configure-hosts.sh` (Linux, macOS, WSL), `verificar-entorno.sh`, README por sistema y API simulada con dependencias fijadas. Ver `docs/adr/notas-portabilidad.md`.
- Publicado en GitHub (2026-12-05): https://github.com/demarojas89/caudal-lakehouse (público, `origin`), dashboard en https://demarojas89.github.io/caudal-lakehouse/. CI y dashboard en verde en la primera corrida. Falta la prueba en la Mac (Task 6 del plan de portabilidad).
- Migración a AWS aprobada (2026-12-10): S3 + Glue + **Athena v3** (dbt-athena), Terraform para todo, Airflow local contra AWS y Astro solo durante la prueba gratuita, SSM Parameter Store para secretos. Partes A–E en `docs/PLAN.md`. Rama `migracion-aws`.
- Parte A completa (2026-12-11): sinks, dead letter, huella, `run sink` y DAGs de sink borrados; ADR-006 retirado.
- La documentación de `ducto` por dentro (rama `docs-ducto`) quedó **postergada** hasta terminar la migración.
- Siguiente: parte B (herramientas y MCP de AWS en WSL, base de Terraform). Qué se hace solo y qué no en AWS: sección 6 del spec de la migración (`terraform apply`/`destroy`, Airflow y Astro **solo con el usuario**).
- Ejecución: directa con `superpowers:executing-plans`.

## Reglas fijas

- El proyecto corre en Linux, macOS y Windows con WSL2. En la PC con Windows del usuario todo corre **dentro de WSL2 Ubuntu**, en `~/projects/caudal-lakehouse`, nunca bajo `/mnt/c/...`. Los scripts `.sh` son compatibles con bash 3.2 y sin comandos exclusivos de GNU (`tests/unit/test_scripts_portables.py`).
- Python solo vía `uv`, versión fijada en `.python-version` (3.12). Nada de `pip` global.
- **Puertos 8080 y 5432 reservados para Astro CLI.** El compose local usa MinIO `9000`/`9001` y Lakekeeper `8181`. El Postgres de Lakekeeper no se publica.
- **Cero secretos en el repo.** Credenciales en `.env` (ignorado por git). En los YAML, los secretos se referencian como `${secret:NOMBRE}`.
- El endpoint S3 local es `http://caudal-minio:9000` desde todos lados (host y contenedores). No usar `localhost:9000` ni `minio:9000`.
- En dbt sobre Iceberg usar `materialized='iceberg_table'`, no `table`: la de dbt-duckdb renombra dentro de una transacción y el catálogo REST no lo soporta. Tampoco sirve `--full-refresh`: para reconstruir un incremental se borra la tabla (PyIceberg `drop_table`) y se corre de nuevo.
- Los modelos que dependen de la EIA llevan `tags: ['eia']`.
- **Memoria (~8 GB para Docker; en esta PC, WSL):** no correr a la vez dbt, Airflow, tests de integración y el build de Evidence (~3,2 GB). `caudal_transform` usa `CAUDAL_DBT_MAX_TASKS=1`, y aun así Airflow + una tarea dbt + VS Code colgaron la PC: no dispararlo sin que el usuario esté presente, y bajar Airflow (`astro dev stop`) apenas se termine de usar.
- El snapshot del dashboard se actualiza a mano y se commitea; el pipeline nunca escribe en git.
- Airflow no importa `ducto`: lo invoca por CLI desde su venv (`$CAUDAL_VENV`). `orchestration/include/caudal/` es una copia generada por `scripts/orquestacion/preparar.sh`: no se edita a mano.
- **Nada de hosts, puertos ni rutas locales en el código.** Todo sale de variables de entorno o de perfiles de configuración (`local` / `aws`).
- Versiones de imágenes y librerías **fijadas**, nunca `latest`.
- TDD: el test primero, y commits chicos por tarea, como indica el plan.
- No agrandar el alcance de los conectores más allá de la sección 6.3 del diseño.
- Bronze guarda el crudo como texto (CSV y REST); el tipado se hace en silver.
- Un tipo nuevo de conexión/source se registra en `CONNECTION_TYPES`/`SOURCE_TYPES` (`ducto/spec/models.py`) y con `@register("<tipo>")` en `ducto/connectors/`.

## Comandos

```bash
uv sync                                   # instalar dependencias
uv run pytest -v                          # tests unitarios (addopts excluye integration)
uv run pytest -m integration -v           # integración (requiere el compose local arriba)
uv run ruff check .                       # lint
docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build   # MinIO + Lakekeeper + API simulada
bash infra/local/bootstrap.sh             # buckets, warehouse "lake" y namespaces (idempotente)

uv run ducto validate                     # valida pipelines/
uv run ducto list
uv run ducto schema --check               # JSON Schema de los YAML al día
uv run ducto run source <name> [--from AAAA-MM-DD --to AAAA-MM-DD]
uv run ducto state show|reset <name>       # estado incremental de un source
uv run python -m scripts.energia.descargar_produccion --desde 2018   # CSV de producción a landing-drop
uv run dbt build --project-dir transform --profiles-dir transform --exclude tag:eia+   # silver + gold en local (requiere .env)
uv run dbt seed --project-dir transform --profiles-dir transform --target ci && uv run dbt build --project-dir transform --profiles-dir transform --target ci   # fixtures en DuckDB, sin red (seed primero)

bash scripts/dev/levantar.sh              # todo: compose + bootstrap + preparar + Airflow (Astro)
bash scripts/dev/verificar-entorno.sh    # revisa Docker, memoria, uv, Astro, caudal-minio, .env y puertos (no cambia nada)
sudo bash scripts/setup/configure-hosts.sh   # una vez por máquina: caudal-minio → 127.0.0.1 (Linux, macOS o WSL)
bash scripts/dev/bajar.sh                 # apaga Airflow y el compose (datos quedan); --borrar-datos borra volúmenes (pide confirmación)
bash scripts/orquestacion/preparar.sh     # recopia pipelines/profiles/transform/ducto a orchestration/include/caudal
cd orchestration && astro dev pytest --env ../.env   # tests de los DAGs (en el contenedor)

uv run python -m scripts.dev.consultar "select ..."   # SQL sobre el lakehouse (catálogo `lake`)
bash scripts/dev/harlequin.sh             # IDE SQL en la terminal sobre el lakehouse
uv run python -m scripts.dashboard.snapshot   # snapshot agregado de gold para el dashboard (requiere .env)
cd dashboard && npm ci && npm run sources && npm run dev   # Evidence en local (Node 22)
cd dashboard && npm run build:strict      # sitio estático en dashboard/build (~3 GB de RAM)
bash scripts/dev/duckdb_ui.sh             # UI web de DuckDB en http://localhost:4213 (DuckDB 1.5.6: la UI no anda con 2.0.1)
```
