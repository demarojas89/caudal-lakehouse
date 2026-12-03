# Fase 9 — Extensión demo: renovables con Open-Meteo — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sumar una fuente de clima para renovables (Open-Meteo, radiación solar y viento diarios en sitios de parques eólicos y solares de Argentina) **solo con YAML**, más modelos dbt y una página del dashboard para mostrarla.

**Architecture:** Una conexión y un source `rest_api` en `pipelines/`. Open-Meteo acepta varias coordenadas en un pedido y devuelve una lista de objetos (uno por sitio) con las series diarias como arreglos; `records_path: "$[*]"` da un registro por sitio y bronze guarda `daily` como texto JSON (el motor ya aplana objetos anidados a texto). Sin campo escalar para el incremental, cada corrida pide la ventana completa (`start_date` fija, `end_date: {{ run.date }}`) con `schedule` semanal. dbt desarma los arreglos en silver, asigna cada registro al sitio más cercano (las coordenadas vuelven ajustadas a la grilla) y agrega por mes en gold. El dashboard suma una página.

**Tech Stack:** lo existente; API de archivo de Open-Meteo (`https://archive-api.open-meteo.com/v1/archive`, sin clave, uso no comercial).

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (sección 12, fase 9; objetivo 3: agregar una fuente sin código). Base: `docs/guia-agregar-una-fuente.md`.

## Global Constraints

- **Cero líneas nuevas de Python en `ducto/`** (criterio de aceptación). `git diff --stat <base>..HEAD -- ducto/` vacío al final.
- Las de `CLAUDE.md`: `materialized='iceberg_table'` (nunca `table`, tampoco seeds en targets con Iceberg), bronze como texto y tipado en silver, fixture en `transform/seeds/ci/` para el target `ci`, versiones fijadas, TDD (tests dbt y de coherencia), commits chicos.
- Memoria: dbt, Airflow y el build de Evidence nunca a la vez.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Sitios** (coordenadas aproximadas de parques existentes): eólicos *Rawson* (Chubut, −43.30, −65.10) y *Bahía Blanca* (Buenos Aires, −38.72, −62.27); solares *Cauchari* (Jujuy, −23.10, −66.65) y *Ullum* (San Juan, −31.43, −68.67). Se definen en el YAML (parámetros) y en un modelo dbt `silver.sitios_renovables` (`values`, no un seed: los seeds usan la materialización `table`).
2. **Ventana completa en cada corrida, semanal** (`0 6 * * 1`): ~4 × 3300 días ≈ 380 KB por corrida; silver se queda con la última carga de cada sitio. *Costo:* ~20 MB/año de bronze duplicado; se evita con un incremental cuando la fuente tenga un campo escalar de fecha.
3. **Asignación por cercanía**: cada registro va al sitio cuya coordenada pedida está a menos de 0,25° de la devuelta (Open-Meteo no garantiza `location_id` en el primer objeto). Un registro sin sitio rompe un test dbt (`not_null` de `sitio`).
4. **Variables diarias**: `shortwave_radiation_sum` (MJ/m²), `wind_speed_100m_mean` y `wind_speed_100m_max` (km/h, altura típica de buje), `temperature_2m_mean` (°C). Zona horaria `America/Argentina/Buenos_Aires`.
5. **Gold `mart_renovables_mensual`**: por sitio y mes, radiación media diaria y total, viento medio a 100 m, días con dato. Sin "energía generada": no hay datos de capacidad ni curvas de potencia (sería inventar).

## Review Focus

1. **Una carga posterior con menos días o un sitio menos**: silver se queda con la última carga **por sitio**, así que un sitio que falta en la última carga conserva la anterior. → Task 2 (fixture con dos cargas).
2. **Coordenadas devueltas fuera de la tolerancia** (otro sitio en el YAML que no está en el modelo de sitios): el build falla con el test `not_null` de `sitio`, no pierde filas en silencio. → Task 2 (test dbt).
3. **Valores nulos en las series** (días recientes sin reanálisis): quedan NULL, no rompen el `json_transform`. → Task 2 (fixture con `null`).
4. **Días duplicados entre cargas**: unicidad (`sitio`, `fecha`) en silver. → Task 2 (test dbt).
5. **Python nuevo en `ducto/` por la puerta de atrás**: → Task 4 (verificación con `git diff`).

---

### Task 1: Conexión y source

**Files:** Create `pipelines/connections/open_meteo.yaml` (`base_url: https://archive-api.open-meteo.com`, `retry: {max_attempts: 3, backoff_s: 2}`, `rate_limit: {requests_per_second: 1}`), `pipelines/sources/open_meteo_clima_diario.yaml` (`request.path: /v1/archive`, params `latitude`/`longitude` con los 4 sitios separados por coma, `start_date: "2018-01-01"`, `end_date: "{{ run.date }}"`, `daily`, `timezone`; sin paginación; `records_path: "$[*]"`; `schedule: "0 6 * * 1"`; `target: bronze.open_meteo__clima_diario`).

- [ ] **Step 1:** `uv run ducto validate` → `OK: 6 conexiones, 5 sources, 2 sinks`; `uv run ducto schema --check`.
- [ ] **Step 2:** `uv run ducto run source open_meteo_clima_diario` → 4 filas; consultar `daily` en bronze.
- [ ] **Step 3:** Commit `feat(pipelines): fuente de clima para renovables (Open-Meteo), solo YAML`.

### Task 2: Silver

**Files:** Modify `transform/models/sources.yml`; Create `transform/models/silver/sitios_renovables.sql`, `transform/models/silver/clima_renovables_diario.sql`, entradas en `transform/models/silver/silver.yml`, `transform/seeds/ci/open_meteo__clima_diario.csv`.

- `sitios_renovables`: `sitio`, `provincia`, `tecnologia` (`eólica` | `solar`), `latitud`, `longitud`.
- `clima_renovables_diario` (incremental `merge`, `unique_key=['sitio','fecha']`): última carga por coordenada, `json_transform` de `daily` y `unnest` en paralelo; columnas `sitio`, `fecha`, `radiacion_mj_m2`, `viento_100m_medio_kmh`, `viento_100m_max_kmh`, `temperatura_media_c`, `_ingested_at`.
- [ ] **Step 1:** Fixture ci (2 cargas: la segunda con un día más y un `null`) y tests en `silver.yml`: unicidad (`sitio`, `fecha`), `not_null` de `sitio` y `fecha`, `accepted_values` de `tecnologia`, rango `>= 0` de radiación y viento.
- [ ] **Step 2:** `uv run dbt build --project-dir transform --profiles-dir transform --target ci --select +clima_renovables_diario` → FAIL (no existe el modelo).
- [ ] **Step 3:** Implementar → PASS; además `uv run pytest tests/unit/test_dbt_ci.py -q`.
- [ ] **Step 4:** Commit `feat(transform): silver de clima para renovables`.

### Task 3: Gold y dashboard

**Files:** Create `transform/models/gold/mart_renovables_mensual.sql` + entrada con contrato en `gold.yml`; Modify `scripts/dashboard/snapshot.py` (`renovables_mensual`), `tests/scripts/test_snapshot.py`; Create `dashboard/sources/caudal/renovables_mensual.sql`, `dashboard/pages/renovables.md`; link en `index.md`.

- [ ] **Step 1:** Test dbt de unicidad (`sitio`, `mes`) y contrato; test `test_renovables_mensual` en el snapshot.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** dbt `ci` y `pytest tests/scripts` → PASS; dbt local `--select +mart_renovables_mensual`; snapshot real.
- [ ] **Step 5:** `npm run build:strict` (solo) → sin errores.
- [ ] **Step 6:** Commit `feat: gold y página de renovables`.

### Task 4: Cierre

- [ ] **Step 1:** Verificar `git diff --stat <base>..HEAD -- ducto/` vacío.
- [ ] **Step 2:** Airflow: `preparar.sh` → aparece `ducto__source__open_meteo_clima_diario`; `dags test` → `success`. (Junto con la verificación pendiente de las sources de la EIA en Airflow.)
- [ ] **Step 3:** Notas (`docs/adr/notas-fase9.md`), `docs/PLAN.md`, `CLAUDE.md`; commit `docs: cierre de la Fase 9`.
