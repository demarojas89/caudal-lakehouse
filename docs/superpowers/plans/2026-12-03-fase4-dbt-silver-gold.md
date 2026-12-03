# Fase 4 — dbt silver → gold — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Los modelos de la sección 7.2 del diseño (silver y gold) en `transform/`, con tests, contratos en gold y supuestos documentados; `dbt build` en verde con el target `local` (Iceberg) y con un target `ci` que corre sobre fixtures en DuckDB, sin MinIO ni Lakekeeper.

**Architecture:** Silver tipa y deduplica cada bronze (`incremental` + `merge` por clave natural). Gold son dimensiones y hechos `iceberg_table` (reconstrucción completa: los volúmenes son chicos para un nodo). Un target `ci` usa un archivo DuckDB local: los fixtures entran como seeds en un schema `bronze`, la materialización `iceberg_table` cae a `table` y las fuentes apuntan a la base del target. Los modelos que dependen de la EIA se pueden excluir con un selector mientras no haya datos reales de la EIA.

**Tech Stack:** dbt-core 1.12.8, dbt-duckdb 1.11.1, DuckDB 2.0.1; macros `iceberg_table` y `generate_schema_name` de la Fase 2.

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 7.2, 10). Base: `docs/adr/notas-fase2.md`, `docs/adr/notas-fase3.md`.

## Global Constraints

- Las de las fases anteriores. En particular: `materialized='iceberg_table'` (nunca `table`) en el target `local`; incrementales con `merge`.
- Conversiones (spec 7.2): **1 m³ = 6,2898 bbl**. El factor de gas es un **supuesto documentado**: 1 000 m³ de gas natural ≈ **35,3147 Mcf × 1,037 MMBtu/Mcf = 36,6214 MMBtu** (poder calorífico típico; variable dbt `mmbtu_por_mil_m3`).
- La valorización es **indicativa**: precios de referencia internacionales (Brent para petróleo, Henry Hub para gas), promedio del mes, en USD; a ARS con el **promedio mensual del tipo de cambio A 3500**. Sin precios realizados ni regalías.
- Unidades de la fuente: `prod_pet` y `prod_agua` en m³; `prod_gas` en miles de m³.
- Gold lleva **contratos** dbt (`contract: {enforced: true}`) con tipos declarados.
- El target `ci` no toca la red: ni MinIO, ni Lakekeeper, ni APIs.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Operadora por mes, no por pozo.** En los datos reales 16.755 pozos cambiaron de operadora entre 2018 y 2020. `fct_produccion_mensual` lleva la `idempresa` de ese mes; `dim_pozo` guarda los atributos del último mes informado.
2. **Test de rango "producción ≥ 0" con severidad `warn`**: hay al menos un `prod_pet` negativo en los datos reales (2018-2020). Se conserva el dato tal como lo publica la Secretaría y el test lo informa sin cortar el pipeline.
3. **Precios y tipo de cambio en silver:** una fila por fecha (`cotizaciones_diarias`: `fecha`, `tipo_cambio_a3500`; `precios_commodities_diarios`: `fecha`, `serie`, `precio_usd`, `unidad`), con la última versión por clave.
4. **Modelos de la EIA etiquetados** (`tags: ['eia']`): mientras no haya clave, `dbt build --exclude tag:eia+` corre todo lo demás en local. En `ci` corre todo.

## Review Focus

1. **Mes sin precio o sin tipo de cambio** (feriados, mes en curso): la valorización de ese mes queda NULL, no 0, y no se cae el modelo. → Task 4 (`test_mes_sin_precio_queda_null` como test singular).
2. **Pozo que cambia de operadora**: la producción de cada mes va a la operadora de ese mes; los totales por operadora suman igual que el total general. → Task 3 (test singular `assert_operadora_por_mes_suma_total`).
3. **Rectificación de un mes ya cargado**: gold se reconstruye y refleja el valor nuevo (silver ya está cubierto por la Fase 2). → Task 6 (test de integración `test_gold_refleja_rectificacion`).
4. **Duplicados por `lookback`** en bronze de BCRA y EIA: silver queda con una fila por fecha. → Task 2 (`unique` en `fecha` y en `(fecha, serie)`).
5. **Declinación de un pozo con meses sin producción en el medio**: `mes_desde_inicio` cuenta meses calendario desde el primer mes con producción > 0, no filas. → Task 5 (test singular `assert_declinacion_meses_calendario`).

---

### Task 1: Target `ci` con fixtures y `iceberg_table` portable

**Files:** Modify `transform/profiles.yml` (target `ci`: `path: "{{ env_var('DBT_CI_DUCKDB', 'target/ci.duckdb') }}"`, sin attach ni secretos), `transform/dbt_project.yml` (seeds `+schema: bronze`, `+database` según target), `transform/macros/iceberg_table.sql` (en `ci` delega en la materialización `table`), `transform/models/sources.yml` (`database: "{{ 'lake' if target.name != 'ci' else target.database }}"`). Create `transform/seeds/ci/energia__produccion_pozos.csv` (los dos fixtures de la Fase 2, con `_ingested_at`, `_batch_id`, `_file`, `_source`), `transform/seeds/ci/bcra__tipo_cambio_a3500.csv`, `transform/seeds/ci/eia__brent_spot.csv`, `transform/seeds/ci/eia__henry_hub_spot.csv` (todas las columnas como texto, igual que bronze), `tests/unit/test_dbt_ci.py`.

**Interfaces:**
- Produces: `uv run dbt build --project-dir transform --profiles-dir transform --target ci` funciona sin la infra. Helper de test `run_dbt_ci(*args) -> dbtRunnerResult` en `tests/unit/test_dbt_ci.py` (usa un `DBT_CI_DUCKDB` en `tmp_path`).
- Los seeds de `ci` cubren: dos años de producción con un pozo que cambia de operadora, un `prod_gas` vacío, un mes rectificado (dos `_ingested_at`); tipo de cambio de días hábiles de esos meses con un duplicado por `lookback`; precios de Brent y Henry Hub de esos meses salvo un mes sin precio de gas.

- [ ] **Step 1: Test que falla:** `test_dbt_build_ci_silver_produccion` (seed + build de `produccion_pozo_mensual` en `ci` → éxito y una fila por (pozo, año, mes)).
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** → PASS; además `uv run pytest -m integration tests/integration/test_silver_produccion.py` sigue en verde (target `local`).
- [ ] **Step 5:** Commit `feat(transform): target ci con fixtures en DuckDB`.

### Task 2: Silver de cotizaciones, precios y pozos

**Files:** Create `transform/models/silver/cotizaciones_diarias.sql`, `precios_commodities_diarios.sql` (tag `eia`), `pozos.sql` y sus `.yml`.

- `cotizaciones_diarias`: incremental `merge`, `unique_key='fecha'`; `fecha date`, `tipo_cambio_a3500 double`, `_ingested_at`. Desde `bronze.bcra__tipo_cambio_a3500` (`fecha`, `valor`).
- `precios_commodities_diarios`: incremental `merge`, `unique_key=['fecha','serie']`; une `eia__brent_spot` y `eia__henry_hub_spot` (`period` → `fecha`, `series` → `serie`, `value` → `precio_usd double`, `units` → `unidad`). Valores vacíos o no numéricos (`try_cast`) → NULL.
- `pozos`: `iceberg_table`; una fila por `idpozo` con los atributos del último (`anio`, `mes`) informado: `sigla`, `idempresa`, `empresa`, `areayacimiento`, `idareayacimiento`, `cuenca`, `provincia`, `tipo_de_recurso`, `sub_tipo_recurso`, `formacion`, `tipopozo`, `profundidad double`, `proyecto`, `clasificacion`, `primer_mes date`, `ultimo_mes date`. Lee bronze (no silver) porque silver no guarda todos los atributos.
- Tests: `unique` + `not_null` en las claves; `accepted_values` en `serie` (`RBRTE`, `RNGWHHD`); rango `tipo_cambio_a3500 > 0` (con `dbt_utils` no: test genérico propio `positivo` en `transform/tests/generic/`).

- [ ] **Step 1: Tests que fallan:** los tests dbt declarados (corren con `dbt build --target ci`) + `test_dbt_build_ci_silver_completo` en pytest.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(transform): silver de cotizaciones, precios y pozos`.

### Task 3: Dimensiones y hecho de producción

**Files:** Create `transform/models/gold/dim_pozo.sql`, `dim_empresa.sql`, `dim_yacimiento.sql`, `dim_fecha.sql`, `fct_produccion_mensual.sql` + `gold.yml` (contratos), `transform/tests/assert_operadora_por_mes_suma_total.sql`; Modify `dbt_project.yml` (`models/gold`: `+schema: gold`, `+materialized: iceberg_table`, `+contract: {enforced: true}`).

- `dim_fecha`: un mes por fila (`mes date` = primer día, `anio`, `mes_num`, `trimestre`), del primer al último mes de producción.
- `dim_empresa`: `idempresa`, `empresa` (último nombre informado).
- `dim_yacimiento`: `idareayacimiento`, `areayacimiento`, `cuenca`, `provincia`.
- `dim_pozo`: de `silver.pozos` + `es_no_convencional boolean` (`tipo_de_recurso = 'NO CONVENCIONAL'`), `es_vaca_muerta boolean` (`lower(formacion) = 'vaca muerta'`).
- `fct_produccion_mensual`: `idpozo`, `mes date`, `idempresa` (la de ese mes), `idareayacimiento`, `petroleo_m3`, `petroleo_bbl` (= m³ × 6,2898), `gas_mil_m3`, `gas_mmbtu` (= mil m³ × `var('mmbtu_por_mil_m3', 36.6214)`), `agua_m3`. Fuente: `silver.produccion_pozo_mensual` + `idareayacimiento` desde bronze vía silver (agregar `idareayacimiento` a silver en esta task; ver Interfaces).
- Tests: claves únicas/no nulas, `relationships` hacia las dimensiones, `produccion_no_negativa` con `severity: warn`, test singular de la suma por operadora.

**Interfaces:** Modify `transform/models/silver/produccion_pozo_mensual.sql`: agrega `idareayacimiento varchar` y `sigla varchar` (cambio de columnas → en `local` la materialización incremental necesita `on_schema_change='append_new_columns'`; se agrega a la config).

- [ ] Steps: tests dbt + `test_dbt_build_ci_gold_produccion` → FAIL → implementar → PASS → commit `feat(transform): dimensiones y hecho de producción mensual`.

### Task 4: Valorización mensual

**Files:** Create `transform/models/gold/fct_valorizacion_mensual.sql` (tag `eia`), `transform/tests/assert_mes_sin_precio_queda_null.sql`; Modify `gold.yml`.

- Por (`idpozo`, `mes`): `precio_brent_usd_bbl` (promedio mensual de RBRTE), `precio_hh_usd_mmbtu` (promedio mensual de RNGWHHD), `tipo_cambio_a3500` (promedio mensual), `valor_petroleo_usd` = bbl × Brent, `valor_gas_usd` = MMBtu × HH, `valor_total_usd` (suma; NULL si falta alguno de los dos), y las tres en ARS (× tipo de cambio). Join por mes con `left join`: sin precio → NULL.
- Descripción del modelo con los supuestos (indicativa, precios de referencia, sin regalías, factor de gas).

- [ ] Steps: test singular + `test_dbt_build_ci_valorizacion` (valores esperados calculados a mano para un pozo y un mes del fixture) → FAIL → implementar → PASS → commit `feat(transform): valorización mensual en USD y ARS`.

### Task 5: Marts para el dashboard

**Files:** Create `transform/models/gold/mart_produccion_operadora.sql`, `mart_produccion_cuenca.sql`, `mart_declinacion_pozos.sql`, `transform/tests/assert_declinacion_meses_calendario.sql`; Modify `gold.yml`.

- `mart_produccion_operadora`: por (`mes`, `idempresa`, `empresa`): petróleo, gas, agua, pozos activos (producción > 0), y valorización USD/ARS cuando exista (left join a `fct_valorizacion_mensual`, que es `eia`: en `local` sin EIA este mart se construye con valorización NULL — ver Interfaces).
- `mart_produccion_cuenca`: por (`mes`, `cuenca`, `es_no_convencional`, `es_vaca_muerta`).
- `mart_declinacion_pozos`: por (`idpozo`, `mes`): `mes_desde_inicio` = meses calendario desde el primer mes con petróleo o gas > 0, producción del mes y producción relativa al pico (`petroleo_m3 / max(petroleo_m3) over pozo`).

**Interfaces:** para que los marts no dependan de la EIA, la valorización entra por un modelo `int_valorizacion_mensual_opcional` que, si la tabla de la EIA no existe en el target (`adapter.get_relation`), devuelve las columnas con NULL. **Ruling previsto:** si esto complica de más, los marts se dejan sin valorización y la página de valorización del dashboard lee `fct_valorizacion_mensual` directo.

- [ ] Steps: tests dbt y singulares + `test_dbt_build_ci_marts` → FAIL → implementar → PASS → commit `feat(transform): marts de producción por operadora, cuenca y declinación`.

### Task 6: Build en local sobre Iceberg y cierre

**Files:** Create `tests/integration/test_gold.py`, `docs/adr/notas-fase4.md`; Modify `docs/PLAN.md`, `CLAUDE.md`.

- [ ] **Step 1: Test de integración que falla:** `test_gold_refleja_rectificacion` (proyecto de prueba de la Fase 2 + `dbt build --exclude tag:eia+` con vars de namespace → republicar un año → gold cambia el valor y no duplica).
- [ ] **Step 2:** → FAIL. **Step 3:** ajustar lo que haga falta. **Step 4:** → PASS.
- [ ] **Step 5: Build real:** `uv run dbt build --project-dir transform --profiles-dir transform --exclude tag:eia+` sobre los datos reales; anotar tiempos, memoria, resultados de los tests (incluido el `warn` de producción negativa con su cantidad). Fijar `memory_limit` de DuckDB en el perfil si el pico supera ~4 GB (nota de la Fase 2).
- [ ] **Step 6:** `notas-fase4.md`, `docs/PLAN.md` fila 4, `CLAUDE.md`. Verificación final: `uv run pytest -v`, `uv run pytest -m integration -v`, `uv run ruff check .`, `dbt build --target ci`.
- [ ] **Step 7:** Commit `docs: cierre de la Fase 4`.
