# Parte A — Sin sinks: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Quitar del proyecto los sinks y todo lo que cuelga de ellos (dead letter, huella, `run sink`, DAGs de sink, receptor de la API simulada, guía de destinos), para que `ducto` quede como motor de ingesta y el proyecto termine en gold y el dashboard.

**Architecture:** Borrado de arriba hacia abajo para que cada commit quede en verde: primero lo que consume sinks (orquestación, CLI y motor), después el modelo del spec y los YAML, después la API simulada y el dashboard, y al final la documentación. No se agrega funcionalidad, salvo un error explícito si queda una carpeta `pipelines/sinks/` con YAML. El stack local (MinIO, Lakekeeper, DuckDB) **no se toca**: se retira en la parte C.

**Tech Stack:** Python 3.12 con `uv`, Typer, Pydantic, PyIceberg, DuckDB (solo snapshot), Airflow 3 (Astro CLI), Evidence, pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-10-aws-athena-terraform-design.md` (aprobado el 2026-12-10), secciones 2 (objetivo 1), 4.4, 10 (parte A) y 11.

## Global Constraints

- Rama `migracion-aws` (sale de `main`). Commits chicos, uno por tarea, en español, con `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` al final.
- TDD donde haya comportamiento nuevo o cambiado; para borrados, el test que se borra va en el mismo commit que el código.
- Línea base antes de empezar: `uv run pytest -q` → **350 passed**. Cada tarea termina con `uv run pytest -q` y `uv run ruff check . && uv run ruff format --check .` en verde.
- **No se editan los registros históricos:** `docs/adr/notas-*.md`, los planes y specs anteriores en `docs/superpowers/` (salvo la nota de una línea en el diseño original, Task 6). Cuentan lo que pasó.
- El ADR-006 **no se borra**: queda con estado "Retirado (2026-12-10)" y una línea que apunta al spec nuevo.
- `.vscode/` no está versionado y es del autor: no se toca (su `launch.json` menciona sinks; se le avisa al final).
- Los datos que ya están en el lakehouse local (`ducto_meta.dead_letter`, claves `sink:*` en `ducto_meta.state`, corridas `kind='sink'` en `ducto_meta.runs`) **no se borran**: el lakehouse local se retira en la parte C. El código tiene que tolerarlos (ver Review Focus).
- Memoria: nada de Airflow ni build de Evidence en paralelo con dbt; `astro dev pytest` y los tests de integración se corren de a uno (Task 7).
- Documentación de cara al lector (`README.md`, `docs/`, `CLAUDE.md`) se actualiza en el mismo commit que el cambio que la contradice; `tests/unit/test_docs.py` verifica rutas, enlaces y anclas.

## Review Focus

1. **Una carpeta `pipelines/sinks/` con YAML que quedó de antes** (un merge viejo, una copia): `ducto validate` tiene que fallar con un mensaje que diga que los sinks se retiraron, no ignorarla en silencio → test en Task 3.
2. **`ducto run sink <x>` o `ducto dead-letter show` por costumbre:** la CLI tiene que salir con código distinto de 0 (comando inexistente), no hacer nada y salir 0 → test en Task 2.
3. **`ducto state show|reset <nombre-de-un-sink-viejo>`:** tiene que fallar listando los sources disponibles, sin buscar una clave `sink:*` → test en Task 2.
4. **Corridas viejas `kind='sink'` / `status='skipped'` en `ducto_meta.runs`:** el snapshot del dashboard no las exporta, y la página *Salud* no las muestra (el parquet commiteado se filtra) → test en Task 5.
5. **Un DAG `ducto__sink__*` que sobreviva** en el DagBag (por el archivo de DAG o por un YAML copiado en `orchestration/include/caudal/`): el test de DAGs lo detecta; `preparar.sh` ya usa `rsync --delete` → test en Task 1 y verificación en Task 7.

---

### Task 1: Orquestación sin DAGs de sink

**Files:**
- Delete: `orchestration/dags/ducto_sinks.py`
- Modify: `orchestration/include/caudal_orq/plan.py` (quitar `SinkDag` y `sink_dags`)
- Modify: `orchestration/include/caudal_orq/ducto_task.py` (quitar `comando_sink` y `correr_sink`; docstrings sin sinks: el módulo corre `ducto run source`)
- Modify: `orchestration/dags/caudal_transform.py` (docstring: los Assets `gold.*` se publican como linaje, sin consumidores)
- Modify: `orchestration/README.md` (sin DAGs de sink)
- Test: `tests/unit/test_orquestacion.py`, `orchestration/tests/test_dags.py`

**Interfaces:**
- Consumes: nada de otras tareas.
- Produces: `plan.py` exporta solo `PlanError`, `SourceDag`, `source_dags`; `ducto_task.py` exporta `comando_source`, `correr_source` y la excepción de "sin novedades" (sin cambios de firma).

- [ ] **Step 1: Ajustar los tests.** En `tests/unit/test_orquestacion.py` borrar la sección `# --- sinks ---` (de `_sink` a `test_correr_sink_falla`) y los imports `comando_sink`, `correr_sink`, `SinkDag`, `sink_dags`. Agregar:

```python
def test_plan_no_expone_sinks():
    import include.caudal_orq.ducto_task as ducto_task
    import include.caudal_orq.plan as plan

    assert not hasattr(plan, "sink_dags") and not hasattr(plan, "SinkDag")
    assert not hasattr(ducto_task, "correr_sink") and not hasattr(ducto_task, "comando_sink")
```

En `orchestration/tests/test_dags.py` borrar `SINKS` y los cuatro tests de sinks, y agregar:

```python
def test_no_hay_dags_de_sink(dagbag):
    assert not [d for d in dagbag.dag_ids if d.startswith("ducto__sink__")]
```

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/unit/test_orquestacion.py -q` → FAIL en `test_plan_no_expone_sinks`.
- [ ] **Step 3: Borrar** `ducto_sinks.py`, `SinkDag`/`sink_dags` y `comando_sink`/`correr_sink`; ajustar docstrings y `orchestration/README.md`.
- [ ] **Step 4: Verificar.** `uv run pytest tests/unit/test_orquestacion.py -q` → PASS. `grep -rn -i sink orchestration --include=*.py --include=*.md | grep -v include/caudal/` → sin resultados. (`astro dev pytest` se corre en Task 7.)
- [ ] **Step 5: Commit** `refactor(orquestacion): quitar los DAGs de sink`.

### Task 2: CLI y motor sin sinks ni dead letter

**Files:**
- Delete: `ducto/sinks/` (todo el paquete), `ducto/state/dead_letter.py`
- Modify: `ducto/engine.py` (quitar `run_sink`, `sink_fingerprint`, imports de `GoldReader`, `connect_lake`, `get_sink`, `SinkContext`, `Sink`, `DeadLetter`, `hashlib` y la constante de lote de gold; docstring del módulo solo con sources; `state_key` solo sources)
- Modify: `ducto/io/gold.py` (quitar `Selection`, `GoldReader` y helpers que solo usan ellos; quedan `CATALOG_ALIAS`, `lake_attach_sql`, `connect_lake`; docstring: "Conexión DuckDB al lakehouse; la usa el snapshot del dashboard")
- Modify: `ducto/cli.py` (quitar `run sink`, el grupo `dead-letter`, `_dead_letter`; textos de ayuda de `run` y `state` sin sinks; docstring de `main`: "ducto: ingesta declarativa.")
- Modify: `ducto/state/runs.py` (`RunRecord.kind: Literal["source"]`, `status: Literal["success", "failed"]`; el esquema de la tabla **no cambia**)
- Modify: `ducto/io/http.py`, `ducto/__init__.py` (docstrings: "sources `rest_api`", "motor declarativo de ingesta")
- Modify: `CLAUDE.md` (sección Comandos: borrar `ducto run sink` y `ducto dead-letter show`; `ducto state show|reset <name>` → "# estado incremental de un source")
- Delete tests: `tests/unit/test_sink_file.py`, `tests/unit/test_sink_rest.py`, `tests/unit/test_gold.py`, `tests/integration/test_sinks.py`, `tests/integration/test_dead_letter.py`, `tests/integration/test_gold_reader.py`
- Modify tests: `tests/unit/test_cli.py`, `tests/integration/conftest.py` (quitar `sink_project`, `EXPORTS_BUCKET` y lo que solo usan ellos)

**Interfaces:**
- Consumes: nada de Task 1.
- Produces: `ducto.engine.state_key(project: Project, name: str) -> str` devuelve `name` si es un source y si no lanza `SpecError(["no existe el source {name!r}; disponibles: <sources ordenados o 'ninguno'>"])`. `ducto.engine` no expone `run_sink` ni `sink_fingerprint`. `ducto.io.gold` expone `CATALOG_ALIAS`, `lake_attach_sql(profile) -> tuple[list[str], list]`, `connect_lake(profile) -> duckdb.DuckDBPyConnection` (firmas sin cambio). `project.sinks` **sigue existiendo** hasta Task 3.

- [ ] **Step 1: Ajustar `tests/unit/test_cli.py`.** Borrar `test_run_sink_json`, `test_run_sink_skipped_sale_0`, `test_run_sink_falla_sale_1`, `test_run_sink_texto`, `test_dead_letter_show` y `test_state_de_un_sink_usa_su_clave` (este importa de `test_spec_sinks`, que se borra en Task 3). Agregar:

```python
@pytest.mark.parametrize("args", [["run", "sink", "x"], ["dead-letter", "show"]])
def test_comandos_de_sinks_ya_no_existen(args):
    r = CliRunner().invoke(app, args)
    assert r.exit_code != 0


def test_state_key_solo_sources():
    from ducto.engine import state_key
    from ducto.errors import SpecError
    from ducto.spec import load_project

    project = load_project(REPO)  # todavía tiene pipelines/sinks/: no importa
    assert state_key(project, "energia_produccion_pozos") == "energia_produccion_pozos"
    with pytest.raises(
        SpecError,
        match=r"no existe el source 'reporte_mensual_operadoras'; disponibles: bcra_tipo_cambio_a3500",
    ):
        state_key(project, "reporte_mensual_operadoras")
```

(Agregar `import pytest` arriba si el archivo no lo tiene a nivel de módulo.)

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/unit/test_cli.py -q` → FAIL en `test_comandos_de_sinks_ya_no_existen` y `test_state_key_solo_sources`.
- [ ] **Step 3: Borrar y ajustar** según **Files**. Borrar los tests de sinks, dead letter y `GoldReader`, y `sink_project` del `conftest` de integración.
- [ ] **Step 4: Verificar.** `uv run pytest -q` → PASS. `uv run ruff check .` → sin errores (imports sin uso). `uv run python -c "import ducto.engine, ducto.cli"` → sin error. `grep -rn -iE "sink|dead.?letter|huella|fingerprint" ducto/ --include=*.py | grep -v "spec/"` → sin resultados (el spec se limpia en Task 3).
- [ ] **Step 5: Commit** `refactor(ducto): quitar run sink, dead letter y la lectura de gold para sinks`.

### Task 3: Spec y YAML sin sinks

**Files:**
- Modify: `ducto/spec/models.py` (borrar la sección `# --- sinks ---`, `SINK_TYPES` y `Sink`)
- Modify: `ducto/spec/__init__.py` (quitar `SINK_TYPES`, `FileSink`, `RestSink`, `FilterAll`, `FilterLatest`, `Sink`, `SinkFilter`, `SinkRequest` de imports y `__all__`)
- Modify: `ducto/spec/loader.py` (quitar `"sinks"` de `_FOLDERS`, `Project.sinks` y el recorrido de sinks al chequear conexiones; agregar el error de carpeta retirada)
- Modify: `ducto/spec/jsonschema.py` (sin `SINK_TYPES`; título `"ducto: connection | source"`)
- Regenerate: `schemas/ducto.schema.json` con `uv run ducto schema`
- Modify: `ducto/cli.py` (`validate` imprime `OK: N conexiones, M sources`; `list` solo sources; docstring de `list`: "Lista los sources declarados.")
- Delete: `pipelines/sinks/` (los dos YAML), `pipelines/connections/partner_api.yaml`, `pipelines/connections/partner_exports.yaml`
- Delete: `docs/guias/agregar-un-destino.md`; quitar sus enlaces en `docs/README.md` (fila de la tabla de guías) y `README.md` (línea "Un YAML en `pipelines/sources/` o en `pipelines/sinks/`…": queda solo la guía de fuentes)
- Modify: `tests/unit/hardcoding.py` y `tests/unit/test_sin_hardcoding.py` (quitar el patrón y el caso `partner-exports`)
- Modify: `infra/local/bootstrap.sh` (`BUCKETS=(landing landing-drop warehouse)`) y `docs/guias/levantar-y-testear.md` línea 40 (lista de buckets)
- Modify: `pyproject.toml` (`description = "Framework de datos de punta a punta: ingesta declarativa, lakehouse Iceberg, dbt + DuckDB."`)
- Test: `tests/unit/test_spec.py`, borrar `tests/unit/test_spec_sinks.py`, ajustar `tests/unit/test_docs.py` y `tests/unit/test_cli.py` (`test_cli_validate_ok`, `test_cli_list` si comparan el texto)

**Interfaces:**
- Consumes: Task 2 (ya nada fuera del spec importa tipos de sink).
- Produces: `Project` con `root`, `connections`, `sources` (sin `sinks`). `load_project` lanza `SpecError` con el problema `"pipelines/sinks/: los sinks se retiraron (2026-12-10); borrá esta carpeta"` si existe algún `pipelines/sinks/*.yaml`; una carpeta `sinks/` vacía o inexistente no es error.

- [ ] **Step 1: Tests nuevos en `tests/unit/test_spec.py`** (con el helper `proyecto(...)` que ya usa el archivo):

```python
def test_carpeta_de_sinks_retirada_es_error(tmp_path):
    root = proyecto(tmp_path)
    (root / "pipelines" / "sinks").mkdir()
    (root / "pipelines" / "sinks" / "x.yaml").write_text("kind: sink\nname: x\n")
    with pytest.raises(SpecError, match="los sinks se retiraron"):
        load_project(root)


def test_carpeta_de_sinks_vacia_no_molesta(tmp_path):
    root = proyecto(tmp_path)
    (root / "pipelines" / "sinks").mkdir()
    assert set(load_project(root).sources) == {"s1"}


def test_project_no_tiene_sinks(tmp_path):
    assert not hasattr(load_project(proyecto(tmp_path)), "sinks")
```

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/unit/test_spec.py -q` → FAIL en los tres.
- [ ] **Step 3: Implementar** según **Files**. En `test_docs.py`: `GUIAS = {"agregar-una-fuente.md": 2}`, `CARPETA_POR_KIND` sin `"sink"`, y la aserción final contra `{**proyecto.connections, **proyecto.sources}`. Borrar `test_spec_sinks.py`. Regenerar el JSON Schema.
- [ ] **Step 4: Verificar.** `uv run pytest -q` → PASS. `uv run ducto validate` → `OK: 4 conexiones, 5 sources`. `uv run ducto schema --check` → `OK`. `grep -c -i sink schemas/ducto.schema.json` → `0`.
- [ ] **Step 5: Commit** `refactor(spec): quitar kind sink, sus YAML y la guía de destinos`.

### Task 4: API simulada sin receptor

**Files:**
- Modify: `mock_api/app.py` (borrar `POST|PUT /v1/reportes/{nombre}` y `GET /v1/reportes/{nombre}`, el `defaultdict` de reportes y su limpieza en `/v1/reset`; docstring: `/v1/reset` reinicia los contadores)
- Test: `tests/unit/test_mock_api.py` (borrar la sección `# --- receptor de reportes (sinks) ---`)

**Interfaces:**
- Consumes: nada.
- Produces: los endpoints GET de datos, `/health` y `POST /v1/reset` sin cambios (los usan los tests del conector REST).

- [ ] **Step 1: Test nuevo en `tests/unit/test_mock_api.py`** (con el fixture `api` del archivo). Borrar la sección de receptores (desde `AUTH = …`, salvo que otro test use `AUTH`) y agregar:

```python
def test_sin_receptor_de_reportes(api):
    assert api.post("/v1/reportes/x", json=[]).status_code == 404
    assert api.get("/v1/reportes/x").status_code == 404
```

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/unit/test_mock_api.py -q` → FAIL.
- [ ] **Step 3: Borrar** los endpoints.
- [ ] **Step 4: Verificar.** `uv run pytest tests/unit/test_mock_api.py tests/unit/test_mock_api_requirements.py -q` → PASS.
- [ ] **Step 5: Commit** `refactor(mock_api): quitar el receptor de reportes de los sinks`.

### Task 5: Dashboard sin sinks ni dead letter

**Files:**
- Modify: `scripts/dashboard/snapshot.py` (borrar la consulta `dead_letter` de `CONSULTAS` y su entrada en `_SI_FALTA` (si `_SI_FALTA` queda vacío, borrarlo junto con su uso); la consulta `corridas` agrega `where kind = 'source'`; docstring sin sinks)
- Delete: `dashboard/sources/caudal/dead_letter.sql`, `dashboard/sources/caudal/data/dead_letter.parquet`
- Modify (datos): `dashboard/sources/caudal/data/corridas.parquet` filtrado a `kind == 'source'` (ver Step 3)
- Modify: `dashboard/pages/salud.md` (texto: corridas de ingesta de los sources; sin `skipped`; quitar las columnas *Sin cambios*/`salteadas`/`sin_cambios` y *Tipo*; la sección "Por source y sink" pasa a "Por source"; borrar la sección "Dead letter" completa)
- Modify: `dashboard/pages/index.md` (línea 35: "últimas corridas de ingesta")
- Test: `tests/scripts/test_snapshot.py`, `tests/scripts/test_dashboard.py` (este último no cambia: verifica que `CONSULTAS`, los `.sql` y los `.parquet` coincidan)

**Interfaces:**
- Consumes: nada.
- Produces: `CONSULTAS` sin `"dead_letter"`; `corridas.parquet` con el mismo esquema (`run_id, kind, name, started_at, finished_at, status, rows, units, error`).

- [ ] **Step 1: Ajustar `tests/scripts/test_snapshot.py`.** Borrar `test_dead_letter_ausente_lista_los_sinks_en_cero` y `test_dead_letter_sin_payload`, y `"dead_letter"` del loop de `test_tabla_vacia_lleva_una_fila_de_nulos`. En `test_corridas_ultimas_500`, la aserción `filas[0]["run_id"] == "r2"` apunta a la corrida de sink del fixture: pasa a ser la corrida `source` más reciente del fixture. Agregar:

```python
def test_corridas_excluye_las_de_sinks(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    assert {f["kind"] for f in leer(tmp_path, "corridas")} == {"source"}


def test_no_exporta_dead_letter(con, tmp_path):
    exportar(con, tmp_path, "ducto_meta", generado=GENERADO)
    assert not (tmp_path / "dead_letter.parquet").exists()
```

- [ ] **Step 2: Correr y ver fallar.** `uv run pytest tests/scripts -q` → FAIL en los dos nuevos.
- [ ] **Step 3: Implementar** según **Files**. El parquet commiteado se filtra sin levantar el lakehouse (no se regenera el snapshot):

```bash
uv run python -c "
import pyarrow.compute as pc, pyarrow.parquet as pq
p = 'dashboard/sources/caudal/data/corridas.parquet'
t = pq.read_table(p)
pq.write_table(t.filter(pc.equal(t['kind'], 'source')), p)
"
```

- [ ] **Step 4: Verificar.** `uv run pytest tests/scripts -q` → PASS. `uv run python -c "import pyarrow.parquet as pq; print(set(pq.read_table('dashboard/sources/caudal/data/corridas.parquet')['kind'].to_pylist()))"` → `{'source'}`. `grep -rn -iE "sink|dead|skipped|salteadas" dashboard/pages dashboard/sources` → sin resultados. (El build de Evidence se corre en Task 7.)
- [ ] **Step 5: Commit** `refactor(dashboard): página de salud sin sinks ni dead letter`.

### Task 6: Documentación y ADRs

**Files:**
- Modify: `README.md`, `docs/01-panorama.md`, `docs/02-recorrido-de-un-dato.md`, `docs/03-lakehouse-medallion.md`, `docs/04-modelo-de-datos.md`, `docs/05-orquestacion.md`, `docs/06-decisiones-clave.md`, `docs/glosario.md`, `docs/README.md`, `docs/guias/levantar-y-testear.md`
- Modify: `docs/adr/README.md`, `docs/adr/0001-escritura-iceberg.md`, `docs/adr/0002-motor-propio-ducto.md`, `docs/adr/0004-metadatos-en-iceberg.md`, `docs/adr/0005-orquestacion-astro-y-assets.md`, `docs/adr/0006-sinks-por-assets-y-huella.md`, `docs/adr/0007-dashboard-con-snapshot-manual.md`
- Modify: `docs/PLAN.md`, `CLAUDE.md`, `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (solo una nota al principio)

**Interfaces:**
- Consumes: Tasks 1-5 (la documentación describe lo que quedó).
- Produces: nada que use código.

Criterios, por archivo:
- **Docs para lectores** (`README.md`, `docs/0*.md`, `glosario.md`, `docs/README.md`, `levantar-y-testear.md`): `ducto` es un motor de **ingesta**; el recorrido termina en gold y el dashboard; sin sinks, egreso, dead letter, huella, `partner-*` ni `run sink`. En el glosario se borran las entradas de sink, dead letter y huella (y los enlaces a ellas). En `06-decisiones-clave.md` la decisión de sinks se reemplaza por un párrafo corto "Retirada: los sinks" que explica por qué (el proyecto termina en gold y el dashboard; ver ADR-006) — no se renumeran las otras decisiones si eso rompe anclas que otras páginas enlazan. El diagrama Mermaid del README pierde los nodos de sink.
- **ADR-006:** encabezado `Estado: Retirado (2026-12-10)` y un párrafo: los sinks se quitaron porque el proyecto termina en gold y el dashboard; ver `docs/superpowers/specs/2026-12-10-aws-athena-terraform-design.md`. El resto del ADR queda como estaba.
- **ADR-002:** motor de ingesta (el egreso se retiró; enlace al ADR-006). **ADR-004:** `ducto_meta` con `state` y `runs`; dead letter retirado. **ADR-001, 005, 007:** quitar o reescribir la línea que menciona sinks. **`docs/adr/README.md`:** la fila del 006 dice "(retirado)".
- **`docs/PLAN.md`:** fila 6 con `~~Sinks~~ retirado (2026-12-10)` y enlace al spec nuevo; fila 10 apunta al spec nuevo; filas nuevas **A–E** con el contenido de la tabla de la sección 10 del spec (A con enlace a este plan y ◐ en curso; B–E pendientes).
- **`CLAUDE.md`:** en "Leer primero" sumar el spec nuevo; en "Estado actual" una línea "Migración a AWS aprobada (2026-12-10): spec … ; parte A (sin sinks) completa" y marcar las líneas de Fase 6 y de `export_valorizacion_partner` como retiradas (`(retirado el 2026-12-10)`); "Siguiente: parte B". En "Reglas fijas" nada cambia en esta parte.
- **Diseño original:** debajo del título, `> **Nota (2026-12-10):** el egreso (sinks) se retiró y el lakehouse migra a AWS; ver 2026-12-10-aws-athena-terraform-design.md.`

- [ ] **Step 1: Editar** según los criterios.
- [ ] **Step 2: Verificar enlaces.** `uv run pytest tests/unit/test_docs.py -q` → PASS.
- [ ] **Step 3: Verificar que no queden rastros fuera de los históricos.**

```bash
grep -rIl -iE 'sink|dead.?letter|partner|huella|egreso' . \
  --exclude-dir={.git,node_modules,.venv,target,build,dbt_packages,__pycache__,.evidence,logs,.vscode} \
  | grep -vE '^\./docs/(superpowers|adr/notas-)|^\./orchestration/include/caudal/'
```

Esperado: solo `docs/adr/0006-sinks-por-assets-y-huella.md`, `docs/adr/0002-motor-propio-ducto.md`, `docs/adr/0004-metadatos-en-iceberg.md`, `docs/adr/README.md`, `docs/06-decisiones-clave.md`, `docs/PLAN.md` y `CLAUDE.md`, y en cada uno solo como "retirado". Revisar cada coincidencia a mano.
- [ ] **Step 4: Commit** `docs: el proyecto termina en gold; sinks retirados (ADR-006)`.

### Task 7: Verificación de punta a punta

Sin archivos nuevos; si algo falla, se corrige en un commit `fix:` y se repite el paso.

- [ ] **Step 1: Suite sin infraestructura.** `uv run ruff check . && uv run ruff format --check . && uv run pytest -q && uv run ducto validate && uv run ducto schema --check` → todo OK; `pytest` con **350 − (borrados) + (nuevos)** passed y 0 failed.
- [ ] **Step 2: dbt en el target `ci`.** `uv run dbt seed --project-dir transform --profiles-dir transform --target ci && uv run dbt build --project-dir transform --profiles-dir transform --target ci` → PASS (no debería cambiar nada: confirma que no se tocó transform).
- [ ] **Step 3: DAGs.** `bash scripts/orquestacion/preparar.sh` y después `test ! -e orchestration/include/caudal/pipelines/sinks` (el `rsync --delete` borró la copia vieja). `cd orchestration && astro dev pytest --env ../.env` → PASS, incluido `test_no_hay_dags_de_sink`. Solo eso: no levantar Airflow.
- [ ] **Step 4: Integración** (con el compose local arriba, sin Airflow): `docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build && bash infra/local/bootstrap.sh && uv run pytest -m integration -q` → PASS.
- [ ] **Step 5: Dashboard** (sin dbt ni Airflow corriendo; ~3 GB de RAM): `cd dashboard && npm ci && npm run sources && npm run build:strict` → build sin errores; la página `/salud` no tiene sección de dead letter.
- [ ] **Step 6: Revisión independiente** de la rama (subagente revisor, como al cierre de cada fase) contra este plan y el spec; aplicar lo importante.
- [ ] **Step 7: Avisar al autor** que `.vscode/launch.json` (no versionado) tiene configuraciones de sinks que ya no van a funcionar.
