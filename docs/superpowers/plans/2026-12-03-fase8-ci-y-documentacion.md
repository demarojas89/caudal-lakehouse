# Fase 8 — CI y documentación — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un workflow de GitHub Actions que corre en cada PR todo lo que no necesita infraestructura (ruff, tests unitarios, `ducto validate`/`schema --check`, dbt con el target `ci`), un README con el que alguien levanta el proyecto sin otra ayuda, la guía "agregar una fuente en 5 minutos" y ADRs cortos de las decisiones del diseño.

**Architecture:** CI sin servicios: los tests unitarios ya corren sin MinIO/Lakekeeper (los de integración llevan `-m integration`) y dbt tiene el target `ci` con fixtures en DuckDB. La guía se prueba con un test que extrae sus bloques YAML y los valida con la spec de `ducto`. Los ADRs resumen el diseño y las notas de fase; no reabren decisiones.

**Tech Stack:** GitHub Actions (`ubuntu-24.04`, `astral-sh/setup-uv`), `uv`, pytest, dbt-duckdb.

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 2 obj. 3 y 6, 10, 13). Base: notas de las fases 2 a 7 en `docs/adr/`.

## Global Constraints

- Las de `CLAUDE.md`: versiones fijadas (acciones con versión completa, `uv` con versión), cero secretos (la CI no usa ninguno), todo en español, commits chicos.
- La CI no levanta MinIO, Lakekeeper, la API simulada ni Airflow (spec 10: la lectura/escritura real a Iceberg se cubre con los tests de integración locales).
- No reabrir decisiones del diseño ni de los ADR: los ADRs nuevos registran lo decidido.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Un solo job de CI** (`ci.yml`) con pasos en secuencia: es un proyecto chico y los pasos comparten el entorno de `uv`.
2. **Los tests de DAGs (`astro dev pytest`) no corren en la CI**: necesitan la imagen de Astro. La lógica de los DAGs (`orchestration/include/caudal_orq`) ya está cubierta por `tests/unit/test_orquestacion.py`, que sí corre.
3. **La guía usa la API simulada como fuente de ejemplo** (`/v1/...` con paginación ya existente), así se puede seguir sin claves ni Internet; la Fase 9 la aplica a una fuente real (Open-Meteo).
4. **ADRs 0002–0008** para las decisiones del diseño y de las fases que más condicionan el proyecto, con un índice en `docs/adr/README.md`. Las notas de fase quedan como registro detallado.

## Review Focus

1. **Tests unitarios que dependen sin querer del `.env` o de la red local**: en la CI no hay `.env`. → Task 1 (correr `env -i HOME=$HOME PATH=$PATH uv run pytest -q` en local antes del commit).
2. **Guía desactualizada respecto de la spec de `ducto`**: el YAML de ejemplo deja de validar cuando cambia el modelo. → Task 3 (`test_yaml_de_la_guia_valida`).
3. **README con comandos que no existen**: → Task 2 (`test_readme_referencia_archivos_existentes`: toda ruta de script/archivo citada en bloques de código del README existe).
4. **CI que pasa sin correr dbt**: → Task 1 (paso explícito `dbt build --target ci`, además del test).
5. **Lock desincronizado**: → Task 1 (`uv sync --locked` falla si `uv.lock` no coincide con `pyproject.toml`).

---

### Task 1: Workflow de CI

**Files:** Create `.github/workflows/ci.yml`.

- Disparo: `pull_request` y `push` a `main`. Pasos: checkout, `astral-sh/setup-uv` (versión fijada) con Python de `.python-version`, `uv sync --locked`, `uv run ruff check .`, `uv run ruff format --check .` solo si el repo ya está formateado (verificar; si no, no se agrega), `uv run pytest -q`, `uv run ducto validate`, `uv run ducto schema --check`, `uv run dbt build --project-dir transform --profiles-dir transform --target ci` con `DBT_CI_DUCKDB` en `${{ runner.temp }}`.
- [ ] **Step 1:** Verificar en local cada paso sin `.env`: `env -i HOME=$HOME PATH=$PATH uv run pytest -q` y los demás comandos → verdes.
- [ ] **Step 2:** Escribir el workflow; validar el YAML.
- [ ] **Step 3:** Commit `ci: ruff, tests, validate y dbt ci en cada PR`.

### Task 2: README

**Files:** Modify `README.md`; Test `tests/unit/test_docs.py`.

Contenido: qué es (con diagrama de texto de las capas), requisitos, arranque en pocos comandos (`levantar.sh`), recorrido "de punta a punta" (descargar producción, correr sources, dbt, sinks, snapshot y dashboard), estructura del repo, comandos de desarrollo, tests, estado y limitaciones, links a diseño, roadmap, ADRs, guía.

- [ ] **Step 1:** Test `test_readme_referencia_archivos_existentes` (rutas `scripts/...`, `infra/...`, `docs/...`, `pipelines/...` citadas en el README existen). → FAIL si alguna falta.
- [ ] **Step 2:** Escribir el README. → PASS; ruff.
- [ ] **Step 3:** Commit `docs: README completo`.

### Task 3: Guía "agregar una fuente en 5 minutos"

**Files:** Create `docs/guia-agregar-una-fuente.md`; Test `tests/unit/test_docs.py`.

Pasos de la guía: elegir conexión (o crear una), escribir el YAML del source (con el JSON Schema para autocompletar en el editor), `ducto validate`, `ducto run source`, consultar bronze, `preparar.sh` → aparece el DAG, modelo dbt de silver opcional. Ejemplo con la API simulada.

- [ ] **Step 1:** Test `test_yaml_de_la_guia_valida`: extrae los bloques ```yaml de la guía, los escribe en un proyecto temporal junto con las conexiones de `pipelines/connections/` y `ducto.spec.load_project` los acepta. → FAIL (no existe la guía).
- [ ] **Step 2:** Escribir la guía; verificar a mano con la API simulada (`ducto run source` del ejemplo en un YAML temporal, sin commitearlo). → PASS.
- [ ] **Step 3:** Commit `docs: guía para agregar una fuente`.

### Task 4: ADRs del diseño

**Files:** Create `docs/adr/README.md` (índice) y `0002-motor-propio-ducto.md`, `0003-catalogo-rest-lakekeeper.md`, `0004-metadatos-en-iceberg.md`, `0005-orquestacion-astro-y-assets.md`, `0006-sinks-por-assets-y-huella.md`, `0007-dashboard-con-snapshot-manual.md`, `0008-ci-sin-iceberg.md`. Formato del ADR-001: estado, fecha, contexto, decisión, consecuencias, alternativas; cada uno con links a la spec y a las notas de fase.

- [ ] **Step 1:** Escribir los ADRs y el índice.
- [ ] **Step 2:** Commit `docs: ADRs de las decisiones del diseño`.

### Task 5: Cierre

- [ ] **Step 1:** `docs/adr/notas-fase8.md` (decisiones, qué no se pudo verificar: la CI real necesita el remote).
- [ ] **Step 2:** Revisión independiente (subagente liviano) de README y guía siguiendo solo el texto.
- [ ] **Step 3:** `docs/PLAN.md` y `CLAUDE.md`; commit `docs: cierre de la Fase 8`.
