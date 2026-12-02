# Fases 0 y 1 — Entorno local y prueba de concepto Iceberg — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dejar el entorno local funcionando (WSL2, Docker, `uv`, Astro CLI, MinIO y Lakekeeper) y responder con evidencia si dbt-duckdb puede leer bronze Iceberg y materializar silver en Iceberg, incluido un incremental con rectificaciones. Todo termina en el ADR-001.

**Architecture:** MinIO (S3) y Lakekeeper (catálogo Iceberg REST con Postgres propio) en un `docker compose` local. Bronze se escribe con PyIceberg. Un proyecto dbt de prueba (`poc/dbt_poc`) adjunta el catálogo REST desde DuckDB y materializa silver. Tests de integración con pytest, marcados como `integration`, verifican cada criterio.

**Tech Stack:** WSL2 Ubuntu, Docker Desktop, `uv`, Python 3.12, PyIceberg (`pyarrow`, `s3fs`), DuckDB (extensiones `iceberg` y `httpfs`), dbt-core + dbt-duckdb, pytest, MinIO, Lakekeeper, Postgres, Astro CLI.

**Spec:** `docs/superpowers/specs/2026-12-02-data-mini-framework-design.md` (secciones 3, 5, 11 y 12). Roadmap: `docs/PLAN.md`.

## Global Constraints

- Todos los comandos se ejecutan **dentro de Ubuntu (WSL2)**, con el repo en el filesystem Linux (`~/projects/data-mini-framework`). Nunca en `/mnt/c/...`.
- No se instala Python en Windows. Python lo maneja `uv` (versión fijada en `.python-version`: `3.12`).
- Puertos reservados para Astro CLI: **8080** (UI de Airflow) y **5432** (base de metadata). Ningún servicio del compose local los publica en el host.
- Puertos del compose local: MinIO API `9000`, consola MinIO `9001`, Lakekeeper `8181`. El Postgres de Lakekeeper **no** se publica.
- Buckets: `landing`, `landing-drop`, `warehouse`, `partner-exports`. Warehouse de Lakekeeper: `lake`, sobre `s3://warehouse/`.
- Namespaces Iceberg: `bronze`, `silver`, `gold`, `dmf_meta`.
- Ningún secreto en el repo. Credenciales locales en `.env` (ignorado por git). `.env.example` lleva solo valores de desarrollo local, generados para este proyecto.
- Las variables de entorno son la única fuente de endpoints y credenciales: `S3_ENDPOINT`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION`, `ICEBERG_CATALOG_URI`, `ICEBERG_WAREHOUSE`. El código no embebe hosts ni puertos.
- Las versiones de imágenes y librerías se fijan, nunca se usa `latest`. El implementador elige las versiones estables vigentes y las anota en el ADR-001.

## Review Focus

1. **Re-ejecutar la escritura de bronze con el mismo lote:** bronze acumula (append) y silver no duplica. → Task 5 (`test_silver_idempotente_ante_lote_repetido`).
2. **Mes rectificado:** el mismo (pozo, año, mes) llega con otro valor en un lote posterior; silver debe quedar con el valor nuevo y una sola fila. → Task 5 (`test_silver_aplica_rectificacion`).
3. **Texto no ASCII** (operadoras y yacimientos con tildes y Ñ) ida y vuelta por Iceberg y DuckDB sin corromperse. → Task 3 (`test_bronze_preserva_texto_no_ascii`).
4. **Valores nulos de producción** (pozos sin producción de gas) se conservan como NULL; no se convierten en 0 ni hacen fallar el modelo. → Task 4 (`test_silver_conserva_nulos`).
5. **Servicios caídos:** si MinIO o Lakekeeper no responden, el smoke test sale con código ≠ 0 y un mensaje que nombra el servicio, sin stack trace críptico. → Task 2 (`test_smoke_falla_claro_sin_catalogo`).

---

### Task 1: Entorno WSL2 y repo

Tarea manual con verificación. No lleva TDD.

**Files:**
- Create: `.gitignore`, `.python-version`, `README.md` (mínimo: requisitos y arranque)
- Move: el contenido actual de `C:\Users\david\Desktop\Projects\data-mini-framework` (solo `docs/`) a `~/projects/data-mini-framework` en Ubuntu

**Interfaces:**
- Produces: repo git en `~/projects/data-mini-framework`, y las herramientas `docker`, `uv` y `astro` disponibles en el shell de Ubuntu.

- [ ] **Step 1: Docker Desktop.** Instalarlo en Windows con "Use WSL 2 based engine" y activar *Settings → Resources → WSL integration → Ubuntu*.
  Verificar en Ubuntu: `docker run --rm hello-world` → imprime "Hello from Docker!".
- [ ] **Step 2: Memoria de WSL.** Crear `%UserProfile%\.wslconfig` con `[wsl2]` y `memory=` en la mitad de la RAM física (mínimo 8GB), y luego `wsl --shutdown` desde PowerShell.
  Verificar en Ubuntu: `free -g` muestra el total configurado.
- [ ] **Step 3: uv.** `curl -LsSf https://astral.sh/uv/install.sh | sh` y después `uv python install 3.12`.
  Verificar: `uv --version` y `uv run --python 3.12 python --version` → `Python 3.12.x`.
- [ ] **Step 4: Astro CLI** (build Linux). Seguir la guía oficial de instalación para Linux.
  Verificar: `astro version` imprime una versión.
- [ ] **Step 5: Repo.** Crear `~/projects/data-mini-framework` y copiar `docs/` desde `/mnt/c/Users/david/Desktop/Projects/data-mini-framework/docs`. Después `git init -b main`, más `.python-version` (`3.12`) y un `.gitignore` que incluya `.env`, `.venv/`, `__pycache__/`, `target/`, `dbt_packages/`, `logs/`, `*.duckdb` y `.pytest_cache/`.
  Verificar: `git status` lista `docs/`, `.gitignore` y `.python-version`.
- [ ] **Step 6: Commit.**

```bash
git add .
git commit -m "chore: inicializa repo con diseño y roadmap"
```

> Para seguir trabajando con Claude Code: abrir la carpeta `\\wsl.localhost\Ubuntu\home\<usuario>\projects\data-mini-framework`, o lanzar la sesión desde Ubuntu.

---

### Task 2: Infra local (MinIO + Lakekeeper) y smoke test

**Files:**
- Create: `infra/local/docker-compose.yml`
- Create: `infra/local/bootstrap.sh` (crea buckets, hace el bootstrap de Lakekeeper, crea el warehouse `lake` y los namespaces)
- Create: `.env.example`
- Create: `pyproject.toml` (proyecto `data-mini-framework`, `requires-python = ">=3.12"`; dependencias `pyiceberg[pyarrow,s3fs]`, `duckdb`; dev: `pytest`, `ruff`; marker `integration` registrado)
- Create: `poc/__init__.py`, `poc/settings.py`, `poc/smoke.py`
- Test: `tests/poc/test_smoke.py`

**Interfaces:**
- Produces:
  - `poc.settings.Settings`: dataclass con `s3_endpoint`, `s3_access_key`, `s3_secret_key`, `s3_region`, `catalog_uri` y `warehouse`, todos `str`. Se carga con `Settings.from_env() -> Settings`, que lanza `KeyError` con el nombre de la variable faltante.
  - `poc.settings.load_catalog(settings: Settings) -> pyiceberg.catalog.Catalog`: catálogo REST con las propiedades `s3.endpoint`, `s3.access-key-id`, `s3.secret-access-key`, `s3.region` y `s3.path-style-access=true`.
  - `poc.smoke.main() -> int`: devuelve 0 si puede listar los namespaces y encuentra `bronze`, `silver`, `gold` y `dmf_meta`; devuelve 1 si no. Ejecutable con `uv run python -m poc.smoke`.

- [ ] **Step 1: Compose.** Escribir `docker-compose.yml` con los servicios:
  - `minio`: puertos 9000 y 9001.
  - `lakekeeper-db`: Postgres, sin puertos publicados.
  - `lakekeeper-migrate`: el contenedor de Lakekeeper ejecutando `migrate` y terminando.
  - `lakekeeper`: `serve` en el puerto 8181, con `depends_on` sobre la migración completada.

  Las credenciales salen de `.env`. Seguir la documentación de Lakekeeper de la versión fijada para las variables de conexión a Postgres y la clave de cifrado.
- [ ] **Step 2: Bootstrap.** En `bootstrap.sh`:
  1. Crear con `mc` los buckets de Global Constraints.
  2. `POST /management/v1/bootstrap`.
  3. `POST /management/v1/warehouse` con nombre `lake` y un storage profile S3: bucket `warehouse`, endpoint MinIO **visto desde la red de Docker** (`http://minio:9000`), `path-style-access: true`, región de `.env` y credenciales estáticas.
  4. Crear los cuatro namespaces.

  El script es idempotente: si algo ya existe, continúa.
  Verificar: `docker compose -f infra/local/docker-compose.yml --env-file .env up -d && bash infra/local/bootstrap.sh`, y ejecutarlo dos veces sin error.
- [ ] **Step 3: Escribir los tests que fallan.**

```python
@pytest.mark.integration
def test_smoke_ok():
    assert smoke.main() == 0

@pytest.mark.integration
def test_smoke_falla_claro_sin_catalogo(monkeypatch, capsys):
    monkeypatch.setenv("ICEBERG_CATALOG_URI", "http://127.0.0.1:1/catalog")
    assert smoke.main() == 1
    err = capsys.readouterr().err
    assert "Lakekeeper" in err and "ICEBERG_CATALOG_URI" in err
    assert "Traceback" not in err
```

- [ ] **Step 4: Correr y verificar que fallan.** `uv run pytest tests/poc/test_smoke.py -m integration -v` → FAIL (`ModuleNotFoundError: poc.smoke`).
- [ ] **Step 5: Implementar** `Settings.from_env`, `load_catalog` y `smoke.main`. `main` atrapa los errores de conexión, escribe en stderr qué servicio falló y qué variable revisar, y devuelve 1.
- [ ] **Step 6: Correr y verificar que pasan.** El mismo comando → 2 passed.
- [ ] **Step 7: Verificar la convivencia con Astro.** `astro dev init` en una carpeta temporal fuera del repo, `astro dev start` con el compose local arriba: las dos cosas levantan sin conflicto de puertos. Anotar el resultado; va al ADR-001 en la Task 6. Después `astro dev kill` y borrar la carpeta temporal.
- [ ] **Step 8: Commit.**

```bash
git add infra/ .env.example pyproject.toml uv.lock poc/ tests/poc/test_smoke.py
git commit -m "feat(infra): MinIO + Lakekeeper locales con smoke test"
```

---

### Task 3: Escritura de bronze con PyIceberg

**Files:**
- Create: `tests/fixtures/produccion_lote1.csv`, `tests/fixtures/produccion_lote2.csv`
- Create: `poc/bronze.py`
- Test: `tests/poc/test_bronze.py`
- Create: `tests/poc/conftest.py` (fixture `catalog` que usa `load_catalog(Settings.from_env())` y borra `bronze.poc_produccion`, `silver.poc_produccion` y `silver.poc_produccion_full` si existen, antes de cada test; en el plan B también borra `target/poc.duckdb`)

**Fixtures de datos** (CSV con separador `,`, UTF-8, columnas `idpozo,anio,mes,empresa,yacimiento,cuenca,prod_pet,prod_gas,prod_agua`):
- `produccion_lote1.csv`: 4 filas.
  - Pozos `1001` y `1002`, meses 2024-01 y 2024-02.
  - Empresa `"YPF S.A."` en un pozo y `"Compañía Neuquina Ñandú"` en el otro (texto no ASCII).
  - Yacimiento `"Loma Campana"`, cuenca `"NEUQUINA"`.
  - Pozo `1002` con `prod_gas` vacío (NULL) en 2024-01.
  - Pozo `1001` 2024-02 con `prod_pet = 120.5`.
- `produccion_lote2.csv`: 2 filas.
  - Pozo `1001` 2024-02 con `prod_pet = 130.0` (rectificación).
  - Pozo `1001` 2024-03 nuevo.

**Interfaces:**
- Consumes: `poc.settings.load_catalog`, `Settings` (Task 2).
- Produces: `poc.bronze.append_csv(catalog: Catalog, table: str, csv_path: Path, batch_id: str) -> int`.
  - Lee el CSV con pyarrow.
  - Agrega `_batch_id` (string) y `_ingested_at` (timestamp UTC).
  - Crea la tabla si no existe (esquema inferido del primer lote) y hace append.
  - Devuelve las filas escritas.

- [ ] **Step 1: Escribir los tests que fallan.**

```python
@pytest.mark.integration
def test_bronze_append_acumula(catalog):
    assert append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1") == 4
    assert append_csv(catalog, "bronze.poc_produccion", LOTE1, "b2") == 4
    t = catalog.load_table("bronze.poc_produccion").scan().to_arrow()
    assert t.num_rows == 8
    assert set(t["_batch_id"].to_pylist()) == {"b1", "b2"}

@pytest.mark.integration
def test_bronze_preserva_texto_no_ascii(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    t = catalog.load_table("bronze.poc_produccion").scan().to_arrow()
    assert "Compañía Neuquina Ñandú" in t["empresa"].to_pylist()
```

- [ ] **Step 2: Correr y verificar que fallan.** `uv run pytest tests/poc/test_bronze.py -m integration -v` → FAIL (`ImportError: append_csv`).
- [ ] **Step 3: Implementar** `append_csv` en `poc/bronze.py`.
- [ ] **Step 4: Correr y verificar que pasan.** El mismo comando → 2 passed.
- [ ] **Step 5: Commit.**

```bash
git add poc/bronze.py tests/fixtures/ tests/poc/test_bronze.py tests/poc/conftest.py
git commit -m "feat(poc): escritura de bronze Iceberg con PyIceberg"
```

---

### Task 4: dbt-duckdb lee bronze Iceberg (silver como tabla)

**Files:**
- Modify: `pyproject.toml` (agregar `dbt-core` y `dbt-duckdb`)
- Create: `poc/dbt_poc/dbt_project.yml`, `poc/dbt_poc/profiles.yml`
- Create: `poc/dbt_poc/models/sources.yml` (source `bronze.poc_produccion` en la base adjunta `lake`)
- Create: `poc/dbt_poc/models/silver/poc_produccion_full.sql` (materialized `table`, destino `lake.silver`)
- Create: `poc/dbt_runner.py`
- Test: `tests/poc/test_dbt_iceberg.py`

**Interfaces:**
- Consumes: `append_csv` (Task 3), fixture `catalog`.
- Produces:
  - `poc.dbt_runner.dbt(*args: str) -> dbt.cli.main.dbtRunnerResult`: invoca dbt programáticamente con `--project-dir poc/dbt_poc --profiles-dir poc/dbt_poc` y falla el test si `success` es `False`.
  - Perfil dbt `poc`, target `local`: DuckDB en memoria o en `target/poc.duckdb`, con las extensiones `iceberg` y `httpfs`, un secreto S3 y el catálogo REST adjunto con alias `lake`. Todos los valores se leen con `env_var()` desde las variables de Global Constraints.

El mecanismo para adjuntar (bloque `attach` del perfil de dbt-duckdb o macro en `on-run-start` con `ATTACH ... (TYPE iceberg, ...)`) lo elige el implementador según la versión fijada. Hay que documentarlo en el ADR-001.

- [ ] **Step 1: Escribir los tests que fallan.**

```python
@pytest.mark.integration
def test_dbt_lee_bronze_y_escribe_silver_iceberg(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    dbt("run", "--select", "poc_produccion_full")
    t = catalog.load_table("silver.poc_produccion_full").scan().to_arrow()  # leído con PyIceberg: prueba interoperabilidad
    assert t.num_rows == 4

@pytest.mark.integration
def test_silver_conserva_nulos(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1")
    dbt("run", "--select", "poc_produccion_full")
    rows = catalog.load_table("silver.poc_produccion_full").scan(
        row_filter="idpozo == 1002 and mes == 1").to_arrow().to_pylist()
    assert rows[0]["prod_gas"] is None
```

- [ ] **Step 2: Correr y verificar que fallan.** `uv run pytest tests/poc/test_dbt_iceberg.py -m integration -v` → FAIL.
- [ ] **Step 3: Implementar** el perfil, el source y el modelo (selecciona las columnas de negocio con tipos explícitos: `idpozo` BIGINT, `anio` y `mes` INTEGER, `prod_*` DOUBLE, texto VARCHAR), más `dbt_runner.dbt`.
- [ ] **Step 4: Correr y verificar que pasan.** El mismo comando → 2 passed.
  **Si no se pueden hacer pasar** porque DuckDB no puede escribir en el catálogo adjunto: anotar el error exacto y la versión, marcar el plan A de escritura como fallido para el ADR-001 y continuar con la Task 5 (que intenta el plan B).
- [ ] **Step 5: Commit.**

```bash
git add pyproject.toml uv.lock poc/dbt_poc/ poc/dbt_runner.py tests/poc/test_dbt_iceberg.py
git commit -m "feat(poc): dbt-duckdb lee bronze y materializa silver en Iceberg"
```

---

### Task 5: Silver incremental con rectificaciones (plan A y, si hace falta, plan B)

**Files:**
- Create: `poc/dbt_poc/models/silver/poc_produccion.sql` (incremental, `unique_key = ['idpozo','anio','mes']`; ante duplicados de clave gana el `_ingested_at` más reciente)
- Create (solo plan B): `poc/register.py`
- Test: `tests/poc/test_silver_incremental.py`

**Interfaces:**
- Consumes: `append_csv`, `dbt` (Tasks 3 y 4).
- Produces (solo plan B): `poc.register.overwrite_from_duckdb(catalog: Catalog, duckdb_path: Path, source_relation: str, table: str) -> int`. Lee la relación materializada en DuckDB local como Arrow, hace `overwrite` de la tabla Iceberg (la crea si no existe) y devuelve las filas.

- [ ] **Step 1: Escribir los tests que fallan.** Usan un helper `run_silver()` que en el plan A ejecuta `dbt("run", "--select", "poc_produccion")` y en el plan B además llama a `overwrite_from_duckdb`.

```python
@pytest.mark.integration
def test_silver_aplica_rectificacion(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1"); run_silver()
    append_csv(catalog, "bronze.poc_produccion", LOTE2, "b2"); run_silver()
    t = catalog.load_table("silver.poc_produccion").scan().to_arrow().to_pylist()
    feb = [r for r in t if r["idpozo"] == 1001 and r["anio"] == 2024 and r["mes"] == 2]
    assert len(feb) == 1 and feb[0]["prod_pet"] == 130.0
    assert len(t) == 5

@pytest.mark.integration
def test_silver_idempotente_ante_lote_repetido(catalog):
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1"); run_silver()
    append_csv(catalog, "bronze.poc_produccion", LOTE1, "b1-retry"); run_silver()
    assert catalog.load_table("silver.poc_produccion").scan().to_arrow().num_rows == 4
```

- [ ] **Step 2: Correr y verificar que fallan.** `uv run pytest tests/poc/test_silver_incremental.py -m integration -v` → FAIL.
- [ ] **Step 3: Plan A.** Implementar el modelo incremental escribiendo directo en `lake.silver`. Probar la estrategia `delete+insert` y, si la versión lo soporta, `merge`. Correr los tests.
  Si pasan: plan A confirmado; saltar al Step 5.
- [ ] **Step 4: Plan B (solo si el Step 3 falló).** Materializar el modelo en el DuckDB local (`target/poc.duckdb`, esquema `silver`) e implementar `overwrite_from_duckdb`. `run_silver()` llama a dbt y después registra en Iceberg. Correr los tests.
  Si pasan: plan B confirmado. Si tampoco pasan: anotar los errores; el ADR-001 decide el plan C.
- [ ] **Step 5: Medición.** Con el dataset real de **un año** (descargado a mano desde datos.gob.ar y cargado con `append_csv`), medir y anotar en el ADR-001:
  - Tiempo de append a bronze.
  - Tiempo de `run_silver()`.
  - Memoria pico (`/usr/bin/time -v`).

  No hay umbral de aprobación: es evidencia para dimensionar.
- [ ] **Step 6: Commit.**

```bash
git add poc/ tests/poc/test_silver_incremental.py
git commit -m "feat(poc): silver incremental con rectificaciones sobre Iceberg"
```

---

### Task 6: ADR-001 y cierre de la PoC

**Files:**
- Create: `docs/adr/0001-escritura-iceberg.md`
- Modify: `docs/superpowers/specs/2026-12-02-data-mini-framework-design.md` (sección 11, fila "Escritura Iceberg": se reemplaza la mitigación por el resultado y un link al ADR)
- Modify: `docs/PLAN.md` (marcar las fases 0 y 1 como hechas y anotar el plan elegido)

- [ ] **Step 1: Escribir el ADR-001** con:
  - **Contexto.**
  - **Versiones fijadas:** imágenes, DuckDB, dbt-duckdb y PyIceberg.
  - **Resultado de cada criterio:** escritura de tabla, lectura cruzada con PyIceberg, incremental con rectificación, idempotencia.
  - **Mecanismo de attach elegido.**
  - **Mediciones del Step 5.**
  - **Convivencia con Astro** (Task 2, Step 7).
  - **Decisión:** plan A, B o C, y consecuencias para las fases 2, 4 y 6.
- [ ] **Step 2: Verificación final.** `uv run pytest -m integration -v` → todos pasan (o los del plan descartado figuran como `skip`, con el motivo y un link al ADR). `uv run ruff check .` → sin errores.
- [ ] **Step 3: Commit.**

```bash
git add docs/
git commit -m "docs: ADR-001 resultado de la PoC de escritura Iceberg"
```
