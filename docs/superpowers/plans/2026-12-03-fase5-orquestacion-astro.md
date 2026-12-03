# Fase 5 — Orquestación con Astro — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un proyecto Astro en `orchestration/` que genera un DAG por source desde los YAML, encadena source → dbt (Cosmos) → gold por Assets y se levanta con un comando.

**Architecture:** La lógica que no necesita Airflow (leer los YAML, invocar la CLI `ducto`, decidir si hubo datos nuevos) vive en `orchestration/include/caudal_orq/` como Python puro y se prueba con `uv run pytest`. Los archivos de `orchestration/dags/` solo arman DAGs con esa lógica y se prueban dentro del contenedor con `astro dev pytest`. `ducto` y dbt corren en un venv propio de la imagen (Python 3.12, versiones del `uv.lock`), separado del entorno de Airflow (Python 3.14): Airflow los invoca por CLI, nunca los importa.

**Tech Stack:** Astro CLI 1.48.0, Astro Runtime `3.4-1` (Airflow 3.4.0, Python 3.14), astronomer-cosmos 1.16.0, uv 0.13.12 (imagen `ghcr.io/astral-sh/uv:0.13.12`), dbt-core 1.12.8 + dbt-duckdb 1.11.1 en el venv.

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 4.4, 5.2, 6.1, 8, 11). Base: `docs/adr/notas-poc-fase0-1.md` (convivencia con Astro, endpoint `caudal-minio`), `docs/adr/notas-fase4.md`.

## Global Constraints

- Las de las fases anteriores (`CLAUDE.md`): versiones fijadas, cero secretos en el repo, nada de hosts/puertos/rutas en el código Python (salen de variables de entorno), TDD, commits chicos.
- Puertos 8080 y 5432 son de Astro; el compose local sigue con 9000/9001/8181/8090.
- `max_active_runs=1` por source (spec 8).
- Cada DAG de source publica un Asset con el nombre de su tabla bronze (`bronze.<tabla>`); el DAG de transformación se dispara por esos Assets y publica Assets `gold.<modelo>` (spec 8).
- Credenciales: Airflow pasa variables de entorno; `ducto` resuelve `${secret:...}`. **No se usan Connections de Airflow** (spec 8).
- El motor no depende de Airflow: nada en `ducto/` importa Airflow ni conoce DAGs.
- MinIO, Lakekeeper y la API simulada siguen en el compose de `infra/local/` (Fase 0: conviven sin conflicto). Los contenedores de Astro se unen a la red `caudal-local_default` para resolver `caudal-minio`, `lakekeeper` y `mock-api`.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Dos entornos en la imagen.** El runtime trae Python 3.14; el proyecto está probado en 3.12. `ducto` + dbt van en `/usr/local/airflow/caudal_venv` (3.12, instalado con `uv` desde un lock exportado). Airflow los llama por subprocess. Cosmos usa el `dbt` de ese venv (`dbt_executable_path`).
2. **El código del repo entra a la imagen con un script de preparación.** El contexto de build de Astro es `orchestration/`, y `ducto/`, `pipelines/`, `profiles/` y `transform/` están en la raíz. `scripts/orquestacion/preparar.sh` construye el wheel de `ducto`, exporta el lock y copia esos directorios a `orchestration/include/caudal/` (ignorado por git). En desarrollo, Astro monta `include/` como volumen: un YAML nuevo + `preparar.sh` crea un DAG sin reconstruir la imagen.
3. **Sin datos nuevos, no hay Asset.** Si `ducto run source` termina con 0 filas, la tarea termina en `skipped` y no emite el evento del Asset: dbt no corre de gusto todos los días por el CSV anual. `ducto run source` suma `--json` para que la tarea lea el resultado sin parsear texto.
4. **Assets por nombre.** `Asset(name="bronze.energia__produccion_pozos")`. Los Assets de gold los publica una tarea final `publicar_gold` con la lista de modelos gold que Cosmos realmente renderizó (respeta los `--exclude`); se apaga la emisión automática de Cosmos (`emit_datasets=False`), cuyas URIs dependen del perfil (`:memory:` en DuckDB).
5. **Exclusión de la EIA por variable de entorno.** `CAUDAL_DBT_EXCLUDE` (en `.env`, por ejemplo `tag:eia+`) se pasa a `RenderConfig(exclude=...)`. Los DAGs de las sources de la EIA existen igual; quedan pausados (Astro crea los DAGs pausados) hasta tener la clave.
6. **Un comando para levantar todo:** `scripts/dev/levantar.sh` (compose + bootstrap + preparar + `astro dev start --env ../.env`). Es el fallback que la spec 5.2 ya preveía (servicios en compose aparte).

## Review Focus

1. **Source sin datos nuevos** (el CSV anual sin cambios, la mayoría de los días): la tarea queda `skipped`, no hay evento de Asset y dbt no corre. → Task 2 (`test_sin_filas_nuevas_no_publica`) y Task 4 (test del DAG).
2. **`ducto` falla** (catálogo caído, 403 de la EIA): la tarea falla con el mensaje de `ducto` en el log, sin evento de Asset. → Task 2 (`test_falla_de_ducto_levanta_error_con_el_mensaje`).
3. **Dos corridas del mismo source a la vez** (trigger manual sobre una programada): no se pisan el estado. → Task 4 (`max_active_runs == 1` en cada DAG de source; también en el de transformación).
4. **YAML roto o nombre repetido en `pipelines/sources/`**: el error nombra el archivo, no un traceback genérico. → Task 2 (`test_yaml_invalido_nombra_el_archivo`, `test_nombre_repetido_falla`).
5. **Secretos en los logs**: la línea de comando y el error que la tarea registra no contienen valores de `.env`. → Task 2 (`test_el_comando_no_lleva_secretos`: el comando armado solo tiene nombre de source y rutas; los secretos viajan por el entorno heredado).

---

### Task 1: `ducto run source --json`

**Files:** Modify `ducto/cli.py` (`run_source_cmd`); Test `tests/unit/test_cli.py`.

**Interfaces:**
- Produces: con `--json`, `ducto run source NAME --json` imprime en stdout **una sola línea** JSON: `{"name": str, "run_id": str, "status": "success"|"failed", "rows": int, "units": int, "error": str|null}`. Código de salida: 0 si `success`, 1 si `failed` (la línea JSON se imprime igual, en stdout). Sin `--json`, la salida actual no cambia. Errores previos a la corrida (`DuctoError` vía `_guard`) siguen igual: mensaje en stderr y código 1, sin JSON.

- [ ] **Step 1:** Tests con `monkeypatch` sobre `ducto.engine.run_source` devolviendo un `RunRecord`: `test_run_source_json_exito` (exit 0, `json.loads(stdout) == {...}` con rows/units), `test_run_source_json_falla` (status `failed` → exit 1, `error` en el JSON), `test_run_source_sin_json_mantiene_el_resumen`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_cli.py -q` → FAIL (opción desconocida).
- [ ] **Step 3:** Implementar la opción `--json` (`json_out: bool = typer.Option(False, "--json")`).
- [ ] **Step 4:** → PASS; `uv run ruff check .`.
- [ ] **Step 5:** Commit `feat(ducto): salida --json en run source`.

### Task 2: Lógica de orquestación sin Airflow (`caudal_orq`)

**Files:** Create `orchestration/include/caudal_orq/__init__.py`, `plan.py`, `ducto_task.py`; Test `tests/unit/test_orquestacion.py`; Modify `pyproject.toml` (`[tool.pytest.ini_options] pythonpath = [".", "orchestration"]`), `tests/unit/test_sin_hardcoding.py` (escanear también `orchestration/**/*.py`, salvo `orchestration/tests/`).

**Interfaces:**
- Produces (`include.caudal_orq.plan`):
  - `@dataclass(frozen=True) class SourceDag: dag_id: str; source: str; schedule: str | None; asset: str`
  - `source_dags(pipelines_dir: Path) -> list[SourceDag]`: lee `pipelines_dir/sources/*.yaml` con `yaml.safe_load` (solo PyYAML: corre en el entorno de Airflow, sin `ducto`). `dag_id = f"ducto__source__{name}"`, `asset = target["table"]`, `schedule` = el del YAML o `None`. Ordenado por `name`. Ignora documentos con `kind != "source"`. Errores → `PlanError(f"{archivo}: {problema}")` (YAML inválido, falta `name` o `target.table`, nombre repetido: nombra los dos archivos).
- Produces (`include.caudal_orq.ducto_task`):
  - `class SinDatosNuevos(Exception)` y `class DuctoFallo(Exception)`.
  - `comando_source(ducto_bin: str, project_dir: str, source: str) -> list[str]` → `[ducto_bin, "run", "source", source, "--json", "--project-dir", project_dir]`.
  - `correr_source(source: str, *, ducto_bin: str, project_dir: str, runner=subprocess.run) -> dict`: corre el comando (`capture_output=True, text=True`, entorno heredado), toma la última línea JSON de stdout. Exit ≠ 0 → `DuctoFallo` con el `error` del JSON o, si no hay JSON, las últimas 20 líneas de stderr. `rows == 0` → `SinDatosNuevos(resultado)`. Si no, devuelve el dict.

- [ ] **Step 1:** Tests en `tests/unit/test_orquestacion.py` (los YAML en `tmp_path`; el runner es un fake que devuelve `subprocess.CompletedProcess`):
  - `test_source_dags_del_repo`: sobre `pipelines/` real → 4 DAGs; `ducto__source__energia_produccion_pozos` con `schedule == "0 6 * * *"` y `asset == "bronze.energia__produccion_pozos"`.
  - `test_agregar_un_yaml_agrega_un_dag` (criterio de aceptación de la fase).
  - `test_yaml_invalido_nombra_el_archivo`, `test_nombre_repetido_falla`, `test_source_sin_schedule_queda_manual` (`schedule is None`).
  - `test_correr_source_devuelve_el_resultado`, `test_sin_filas_nuevas_no_publica` (`SinDatosNuevos`), `test_falla_de_ducto_levanta_error_con_el_mensaje` (exit 1 con JSON → mensaje del JSON; exit 1 sin JSON → cola de stderr), `test_el_comando_no_lleva_secretos` (el comando es exactamente la lista de arriba y no se pasa `env=` al runner).
- [ ] **Step 2:** `uv run pytest tests/unit/test_orquestacion.py -q` → FAIL (módulo inexistente).
- [ ] **Step 3:** Implementar. Sin rutas ni hosts literales (el test anti-hardcoding ahora escanea `orchestration/`).
- [ ] **Step 4:** → PASS; suite unitaria completa y `ruff`.
- [ ] **Step 5:** Commit `feat(orchestration): plan de DAGs y tarea de source sin Airflow`.

### Task 3: Proyecto Astro, imagen y red

**Files:** Create `orchestration/` desde `astro dev init` (Astro CLI 1.48.0) y luego: `Dockerfile`, `requirements.txt`, `.dockerignore`, `.gitignore` (agrega `include/caudal/`), `docker-compose.override.yml`, borrar `dags/exampledag.py` y `tests/dags/test_dag_example.py`; Create `scripts/orquestacion/preparar.sh`, `scripts/dev/levantar.sh`; Modify `.env.example` (`CAUDAL_DBT_EXCLUDE`), `.gitignore` raíz si hace falta.

**Interfaces:**
- Produces (en la imagen y en los contenedores):
  - `ENV CAUDAL_VENV=/usr/local/airflow/caudal_venv` y `ENV CAUDAL_PROJECT_DIR=/usr/local/airflow/include/caudal` (en el Dockerfile: es config de la imagen, no código).
  - `$CAUDAL_VENV/bin/ducto` y `$CAUDAL_VENV/bin/dbt` funcionando; `$CAUDAL_PROJECT_DIR/{pipelines,profiles,transform}`.
  - Contenedores `scheduler`, `dag-processor`, `api-server` y `triggerer` en la red externa `caudal-local_default`, con `ICEBERG_CATALOG_URI=http://lakekeeper:8181/catalog` y `MOCK_API_URL=http://mock-api:8000` (overrides en `docker-compose.override.yml`; el resto sale de `.env` vía `astro dev start --env ../.env`).
- `preparar.sh` (idempotente, desde la raíz del repo): `uv build --wheel -o orchestration/include/caudal/dist`, `uv export --frozen --no-dev --no-hashes --no-emit-project -o orchestration/include/caudal/requirements.lock`, copia (`rsync --delete`) `pipelines/`, `profiles/`, `transform/` (sin `target/`, `logs/`, `dbt_packages/`).
- `Dockerfile`: `FROM astrocrpublic.azurecr.io/runtime:3.4-1`; `COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /bin/uv`; `uv venv $CAUDAL_VENV --python 3.12` + `uv pip install --python $CAUDAL_VENV -r include/caudal/requirements.lock include/caudal/dist/*.whl`. `requirements.txt`: `astronomer-cosmos==1.16.0`.
- `levantar.sh`: `docker compose ... up -d --build`, `bootstrap.sh`, `preparar.sh`, `cd orchestration && astro dev start --env ../.env`.

- [ ] **Step 1: Verificación que falla** (no hay test de pytest posible antes de que exista la imagen): `bash scripts/dev/levantar.sh` → FAIL (no existe).
- [ ] **Step 2:** Implementar los archivos.
- [ ] **Step 3: Verificar** (anotar salidas para las notas):
  - `bash scripts/dev/levantar.sh` → Airflow arriba (`astro dev ps`).
  - `cd orchestration && astro dev bash -s -c '$CAUDAL_VENV/bin/ducto validate --project-dir $CAUDAL_PROJECT_DIR'` → `OK: 3 conexiones, 4 sources`.
  - `astro dev bash -s -c '$CAUDAL_VENV/bin/ducto state show bcra_tipo_cambio_a3500 --project-dir $CAUDAL_PROJECT_DIR'` → JSON del estado (prueba catálogo + S3 desde el contenedor).
  - `astro dev bash -s -c 'cd $CAUDAL_PROJECT_DIR/transform && $CAUDAL_VENV/bin/dbt debug --profiles-dir .'` → `All checks passed!`.
  - `free -h` en WSL con todo arriba: anotar memoria disponible.
- [ ] **Step 4:** Commit `feat(orchestration): proyecto Astro con ducto y dbt en un venv propio`.

### Task 4: DAGs de sources

**Files:** Create `orchestration/dags/ducto_sources.py`, `orchestration/tests/test_dags.py`.

**Interfaces:**
- Consumes: `source_dags`, `correr_source`, `SinDatosNuevos`, `DuctoFallo` (Task 2); `CAUDAL_VENV`, `CAUDAL_PROJECT_DIR` (Task 3).
- Produces: por cada `SourceDag`, un DAG `dag_id` con `schedule`, `catchup=False`, `max_active_runs=1`, `tags=["ducto", "source"]` y una tarea `ingest` con `outlets=[Asset(name=asset)]`. `ingest` llama a `correr_source` con `ducto_bin=f"{CAUDAL_VENV}/bin/ducto"`; `SinDatosNuevos` → `AirflowSkipException`; `DuctoFallo` → la tarea falla con ese mensaje. Devuelve el dict (XCom).

- [ ] **Step 1:** `orchestration/tests/test_dags.py` (corre con `astro dev pytest`): `test_sin_errores_de_import` (DagBag sin `import_errors`), `test_un_dag_por_source` (los 4 `dag_id`), `test_dags_de_source_no_se_pisan` (`max_active_runs == 1`, `catchup is False`), `test_ingest_publica_el_asset_bronze` (outlets de `ingest` == `[Asset(name="bronze.<tabla>")]`).
- [ ] **Step 2:** `cd orchestration && astro dev pytest tests/test_dags.py` → FAIL.
- [ ] **Step 3:** Implementar `ducto_sources.py` (un loop sobre `source_dags(Path(CAUDAL_PROJECT_DIR) / "pipelines")` que registra cada DAG en `globals()`).
- [ ] **Step 4:** → PASS. Prueba manual: `astro dev run dags unpause ducto__source__bcra_tipo_cambio_a3500 && astro dev run dags test ducto__source__bcra_tipo_cambio_a3500` → `success` y filas > 0 en el log.
- [ ] **Step 5:** Commit `feat(orchestration): un DAG por source con Asset de bronze`.

### Task 5: DAG de transformación con Cosmos

**Files:** Create `orchestration/dags/caudal_transform.py`; Modify `orchestration/tests/test_dags.py`.

**Interfaces:**
- Consumes: los nombres de Asset de bronze (`source_dags`); `CAUDAL_VENV`, `CAUDAL_PROJECT_DIR`, `CAUDAL_DBT_EXCLUDE`.
- Produces: DAG `caudal_transform` con `schedule` = OR (`|`) de todos los `Asset(name=<bronze>)`, `catchup=False`, `max_active_runs=1`; un `DbtTaskGroup` (`group_id="dbt"`) con `ProjectConfig($CAUDAL_PROJECT_DIR/transform)`, `ProfileConfig(profile_name="caudal", target_name="local", profiles_yml_filepath=.../transform/profiles.yml)`, `ExecutionConfig(dbt_executable_path=$CAUDAL_VENV/bin/dbt)`, `RenderConfig(load_method=LoadMode.DBT_LS, exclude=<CAUDAL_DBT_EXCLUDE separado por espacios>, emit_datasets=False)`; después del grupo, `publicar_gold` (`EmptyOperator`) con `outlets=[Asset(name=f"gold.{n}")]` para cada modelo de `dbt_graph.filtered_nodes` cuyo fqn está en `gold`. Los Assets de gold son los que la Fase 6 usa en `depends_on` de los sinks.

- [ ] **Step 1:** Tests en `orchestration/tests/test_dags.py`: `test_transform_se_dispara_por_bronze` (los 4 nombres de Asset en el schedule), `test_transform_publica_gold` (`gold.fct_produccion_mensual` y `gold.mart_produccion_operadora` en los outlets de `publicar_gold`), `test_transform_respeta_la_exclusion_de_la_eia` (con `CAUDAL_DBT_EXCLUDE=tag:eia+`, `gold.fct_valorizacion_mensual` no está en los outlets ni hay tarea de ese modelo), `max_active_runs == 1`.
- [ ] **Step 2:** `astro dev pytest tests/test_dags.py` → FAIL. Si `astro dev pytest` no recibe las variables de `.env` que `dbt ls` necesita, pasarlas con `--env ../.env` o dejar la ruling en el ledger.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(orchestration): DAG de transformación con Cosmos disparado por Assets`.

### Task 6: Cadena de punta a punta y cierre

**Files:** Create `docs/adr/notas-fase5.md`; Modify `docs/PLAN.md` (fila 5), `CLAUDE.md` (estado y comandos).

- [ ] **Step 1: Cadena sola** (criterio de aceptación): con todo arriba y los DAGs de BCRA y `caudal_transform` despausados, `astro dev run dags trigger ducto__source__bcra_tipo_cambio_a3500`. Esperado: la corrida del source termina `success`; aparece una corrida de `caudal_transform` con `run_type = asset_triggered` que termina `success`; `publicar_gold` emite los eventos `gold.*` (`astro dev run assets list` o la UI). Anotar tiempos y memoria (`docker stats --no-stream`).
- [ ] **Step 2: Sin datos nuevos:** `astro dev run dags test ducto__source__energia_produccion_pozos` (los CSV ya están cargados) → `ingest` `skipped` y ninguna corrida nueva de `caudal_transform`.
- [ ] **Step 3: Un YAML nuevo crea un DAG:** copiar `pipelines/sources/bcra_tipo_cambio_a3500.yaml` a un `bcra_demo.yaml` con `name: bcra_demo` y otra tabla, `preparar.sh`, esperar el parseo → `astro dev run dags list` muestra `ducto__source__bcra_demo`. Borrar el YAML, `preparar.sh`, confirmar que desaparece. No se commitea.
- [ ] **Step 4:** `notas-fase5.md` (versiones, decisiones con lo que cuesta cada una si es incorrecta, mediciones, cómo levantar), `PLAN.md` fila 5 ✅, `CLAUDE.md`. Verificación final: `uv run pytest -q`, `uv run pytest -m integration -q`, `uv run ruff check .`, `cd orchestration && astro dev pytest`.
- [ ] **Step 5:** Commit `docs: cierre de la Fase 5`.
