# Fase 7 — Dashboard Evidence — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un dashboard Evidence con 4 páginas (producción, valorización, declinación, salud del pipeline) que se construye como sitio estático desde un snapshot agregado de gold versionado en el repo, y un workflow que lo publica en GitHub Pages.

**Architecture:** Un comando (`scripts/dashboard/snapshot.py`, fuera del framework) adjunta el catálogo con `ducto.io.gold.connect_lake`, corre consultas agregadas sobre `lake.gold.*` y `lake.<meta>.*` y escribe un Parquet por consulta en `dashboard/sources/caudal/data/`. El proyecto Evidence (`dashboard/`) tiene una fuente DuckDB en memoria cuyas consultas leen esos Parquet. El autor corre el snapshot a mano y lo commitea; GitHub Actions construye y publica. El pipeline nunca escribe en git.

**Tech Stack:** Evidence 40.1.8 (`@evidence-dev/evidence`, `core-components` 5.4.2, `duckdb` 2.0.1), plantilla clásica `evidence-dev/template@4b13d42` con su `package-lock.json`; Node 22.23.5 (LTS "Jod"); DuckDB 2.0.1 en Python para el snapshot.

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 2 obj. 5, 7.2 supuestos, 7.4, 9, 13). Base: `docs/adr/notas-fase4.md` (gold), `docs/adr/notas-fase6.md` (`runs` con `skipped`, `dead_letter`).

## Global Constraints

- Las de `CLAUDE.md`: versiones fijadas (dependencias npm exactas y `package-lock.json` commiteado; acciones de GitHub con versión completa), cero secretos, nada de hosts/rutas en código, TDD, commits chicos, todo en español.
- Actualización **manual** del snapshot (spec 7.4): el pipeline no escribe en git ni guarda tokens de GitHub. Airflow no corre el snapshot.
- El snapshot es **agregado** y pesa **pocos MB** (spec 7.4): nada a nivel pozo×mes, nada de payloads del dead letter.
- La valorización es **indicativa** y se dice en el dashboard (spec 7.2): precios de referencia (Brent, Henry Hub), no realizados ni regalías; 1 m³ = 6,2898 bbl; factor de gas a MMBtu como supuesto.
- Memoria: el build de Evidence llega a ~3,2 GB de RAM; no correrlo junto con dbt, Airflow ni tests de integración.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Evidence clásico 40.1.8, no el CLI nuevo.** En agosto de 2026 la plantilla oficial pasó a "Evidence Studio" (CLI aparte; los scripts `npm run build/dev` quedan deprecados). El paquete open source sigue publicado (última versión 2026-02-06) y genera un sitio estático, que es lo que pide la spec. Se parte de la plantilla en el commit `4b13d42` (la última clásica) y se quitan los conectores que no se usan con `npm uninstall`. *Costo si es incorrecto:* migrar a otra herramienta de BI estático; las páginas son Markdown + SQL.
2. **Snapshot en Parquet, no en un `.duckdb`.** El conector de Evidence usa `@duckdb/node-api` 1.4.x y un archivo escrito con DuckDB 2.0.1 podría no abrirse; Parquet es portable. La fuente es `:memory:` y cada consulta hace `read_parquet('sources/caudal/data/<nombre>.parquet')` (las rutas se resuelven desde la raíz del proyecto Evidence; verificado).
3. **Snapshot como script (`scripts/dashboard/`), no como comando de `ducto`.** No es ingesta ni egreso declarativo (spec 6.3), como el script de descarga de energía.
4. **Curvas de declinación por cohorte**: mediana de la producción relativa al pico por (año de inicio, tipo de pozo, mes desde el inicio), solo para pozos con `primer_mes_productivo > 2018-01-01`, porque los que figuran desde enero de 2018 ya producían antes de la ventana (censura por izquierda). Tipos: `Vaca Muerta`, `No convencional (otras)`, `Convencional`. Hasta 60 meses.
5. **`basePath` fijo `/caudal-lakehouse`** en `evidence.config.yaml` (nombre del repo en GitHub Pages). El repo todavía no tiene remote: el workflow queda escrito y validado localmente con el build, sin desplegar.
6. **Salud del pipeline:** las últimas 500 corridas de `runs` (sin filtrar nombres) y un resumen del dead letter por sink (lotes, filas, último) sin payloads.

## Review Focus

1. **Dead letter inexistente** (no hubo fallas en `ducto_meta`): el snapshot escribe el Parquet vacío con su esquema y la página de salud lo muestra como "sin lotes". → Task 1 (`test_dead_letter_ausente_da_parquet_vacio`).
2. **Valorización sin la EIA** (gold sin `fct_valorizacion_mensual`): el snapshot falla con un mensaje que nombra el modelo, no deja Parquet a medias. → Task 1 (`test_modelo_faltante_nombra_el_modelo_y_no_escribe`).
3. **Snapshot que crece sin control**: si una consulta pasa de 50 000 filas, falla (protege "pocos MB"). → Task 1 (`test_limite_de_filas`).
4. **Página que consulta una tabla que el snapshot no escribe** (o al revés): un test sin Node cruza `CONSULTAS`, los `.sql` de la fuente y las referencias `caudal.<tabla>` de las páginas. → Task 2 (`test_fuente_y_snapshot_coinciden`, `test_paginas_usan_tablas_existentes`).
5. **Último mes incompleto** (2023-12 tiene menos pozos): la portada muestra el último mes con datos y avisa que el último puede estar incompleto. → Task 3 (texto fijo en `index.md`, revisado en el build).

---

### Task 1: Comando de snapshot

**Files:** Create `scripts/dashboard/__init__.py`, `scripts/dashboard/snapshot.py`, `tests/scripts/test_snapshot.py`.

**Interfaces:**
- `CONSULTAS: dict[str, str]` — nombre de tabla → SQL con `{meta}` como marcador del namespace de metadatos. Nombres: `produccion_cuenca`, `produccion_operadora`, `valorizacion_cuenca`, `valorizacion_operadora`, `precios_mensuales`, `declinacion_cohortes`, `corridas`, `dead_letter`, `snapshot`.
- `MAX_FILAS = 50_000`.
- `exportar(con: duckdb.DuckDBPyConnection, destino: Path, meta_ns: str) -> dict[str, int]` — escribe `<destino>/<nombre>.parquet` (ordenado y con flotantes redondeados) y devuelve filas por tabla. Escribe primero en un directorio temporal dentro de `destino` y reemplaza solo si todas las consultas salieron bien.
- `main(argv: list[str] | None = None) -> int` — `--profile` (por defecto `local`), `--destino` (por defecto `dashboard/sources/caudal/data`); usa `ducto.config.load_profile` y `ducto.io.gold.connect_lake`, `set memory_limit` desde `DBT_DUCKDB_MEMORY_LIMIT` (3GB).
- `dead_letter`: si la tabla no existe, Parquet vacío con columnas `sink, lotes, filas, ultimo`.

- [ ] **Step 1:** Tests con un DuckDB en memoria con `lake.gold.*` y `lake.ducto_meta.runs` chicos: `test_escribe_un_parquet_por_consulta`, `test_produccion_cuenca_agrega`, `test_declinacion_excluye_pozos_censurados` (pozo con inicio 2018-01 no aparece), `test_declinacion_tipos` (Vaca Muerta / No convencional (otras) / Convencional), `test_valorizacion_cuenca_suma_usd_y_ars`, `test_corridas_ultimas_500`, `test_dead_letter_sin_payload`, `test_dead_letter_ausente_da_parquet_vacio`, `test_modelo_faltante_nombra_el_modelo_y_no_escribe`, `test_limite_de_filas`, `test_snapshot_informa_ultimo_mes`.
- [ ] **Step 2:** `uv run pytest tests/scripts/test_snapshot.py -q` → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** → PASS; `uv run ruff check .`; corrida real: `uv run python -m scripts.dashboard.snapshot` → filas por tabla y `du -sh dashboard/sources/caudal/data` < 5 MB.
- [ ] **Step 5:** Commit `feat(scripts): snapshot agregado de gold para el dashboard`.

### Task 2: Proyecto Evidence y fuente

**Files:** Create `dashboard/` desde la plantilla `4b13d42` (sin `sources/needful_things`, `.devcontainer`, `.vscode`): `package.json` (nombre `caudal-dashboard`, dependencias exactas: `@evidence-dev/core-components` 5.4.2, `@evidence-dev/duckdb` 2.0.1, `@evidence-dev/evidence` 40.1.8), `package-lock.json`, `.npmrc`, `.gitignore`, `evidence.config.yaml` (solo `@evidence-dev/duckdb`, `deployment.basePath: /caudal-lakehouse`), `sources/caudal/connection.yaml` (`filename: ":memory:"`), `sources/caudal/<nombre>.sql` por cada consulta; Test `tests/scripts/test_dashboard.py`.

- [ ] **Step 1:** Tests: `test_fuente_y_snapshot_coinciden` (los `.sql` de `sources/caudal/` son exactamente `CONSULTAS` y cada uno lee `sources/caudal/data/<nombre>.parquet`), `test_paginas_usan_tablas_existentes` (toda referencia `caudal.<x>` en `pages/**/*.md` está en `CONSULTAS`), `test_dependencias_fijadas` (sin `^`/`~` en `package.json`).
- [ ] **Step 2:** → FAIL. **Step 3:** armar el proyecto; `npm ci` y `npm run sources` → todas las tablas con filas (salvo `dead_letter`, que puede estar vacía).
- [ ] **Step 4:** → PASS; ruff.
- [ ] **Step 5:** Commit `feat(dashboard): proyecto Evidence con la fuente del snapshot`.

### Task 3: Páginas

**Files:** Create `dashboard/pages/index.md`, `produccion.md`, `valorizacion.md`, `declinacion.md`, `salud.md`.

Contenido (en español):
- `index.md`: qué es, fecha del snapshot y último mes con datos (de `caudal.snapshot`), aviso de mes incompleto, supuestos (valorización indicativa, 6,2898 bbl/m³, factor de gas), links a las 4 páginas.
- `produccion.md`: filtro de cuenca; serie de petróleo y gas por cuenca; convencional vs. no convencional (área apilada); Vaca Muerta; top 10 operadoras del último año.
- `valorizacion.md`: selector USD/ARS; valorización mensual por cuenca; precios de referencia y tipo de cambio; top operadoras; aviso de supuestos.
- `declinacion.md`: curvas tipo por tipo de pozo (mediana relativa al pico vs. meses desde el inicio), selector de cohorte, cantidad de pozos por punto; nota sobre la censura por izquierda.
- `salud.md`: KPIs (corridas, fallas, salteadas), últimas corridas con estado, filas por source/sink, dead letter por sink.

- [ ] **Step 1:** Escribir las páginas; `uv run pytest tests/scripts/test_dashboard.py -q` → PASS.
- [ ] **Step 2:** `cd dashboard && npm run build:strict` (solo, sin otros procesos pesados) → sin errores; revisar `build/` (5 páginas).
- [ ] **Step 3:** Commit `feat(dashboard): páginas de producción, valorización, declinación y salud`.

### Task 4: Publicación en GitHub Pages

**Files:** Create `.github/workflows/dashboard.yml`; Modify `dashboard/README.md`.

- Disparo: `push` a `main` con cambios en `dashboard/**` y `workflow_dispatch`. Permisos `pages: write`, `id-token: write`. Node 22.23.5. Pasos: `npm ci`, `npm run sources`, `npm run build`, `actions/upload-pages-artifact` (`dashboard/build`), `actions/deploy-pages`. Acciones fijadas a una versión completa verificada contra sus releases.
- [ ] **Step 1:** Escribir el workflow; validar el YAML (`uv run python -c "import yaml; yaml.safe_load(...)"`).
- [ ] **Step 2:** README del dashboard: actualizar el snapshot (`uv run python -m scripts.dashboard.snapshot`), ver en local (`npm ci && npm run sources && npm run dev`), publicar (commit del snapshot + push; activar Pages con "GitHub Actions" en el repo).
- [ ] **Step 3:** Commit `ci(dashboard): publicación en GitHub Pages`.

### Task 5: Cierre de la fase

**Files:** Create `docs/adr/notas-fase7.md`; Modify `docs/PLAN.md` (fila 7), `CLAUDE.md` (estado y comandos), `.gitignore` si hace falta.

- [ ] **Step 1:** Notas: decisiones, mediciones (tamaño del snapshot, tiempo y memoria del build), lo que queda sin verificar (despliegue real a Pages), pendientes. Incluir el cierre de la EIA (carga, `dbt build` completo, sink `export_valorizacion_partner`).
- [ ] **Step 2:** Revisión independiente (subagente, sin correr builds pesados) de la fase contra este plan y la spec; corregir lo importante.
- [ ] **Step 3:** `uv run pytest -q`, `uv run ruff check .`, `uv run ducto validate`, `npm run build:strict` (por separado).
- [ ] **Step 4:** Commit `docs: cierre de la Fase 7`.
