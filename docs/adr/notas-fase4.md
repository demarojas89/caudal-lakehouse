# Notas de la Fase 4 — dbt silver → gold

Registro de decisiones y resultados de la Fase 4 ([plan](../superpowers/plans/2026-12-03-fase4-dbt-silver-gold.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Decisiones tomadas durante la fase

1. **Target `ci` sin infraestructura.** dbt corre contra un archivo DuckDB local con seeds que imitan bronze (`transform/seeds/ci/`). La materialización `iceberg_table` funciona igual en DuckDB nativo, así que no hizo falta una rama para `ci`. Los seeds no están en el DAG de las fuentes: en `ci` se corre `dbt seed` antes del build.
2. **Selección indirecta `buildable`** (`flags` en `dbt_project.yml`). Con la opción por defecto (`eager`), `--select silver` arrastraba tests que cruzan a gold (`relationships`, el test singular) y fallaban porque gold no se había construido. Con `buildable`, un test entra solo si todos sus padres se construyen en la misma selección.
3. **Contratos con `iceberg_table`.** dbt no aplica `contract.enforced` en materializaciones propias: un tipo mal declarado pasaba igual. La macro ahora llama a `get_assert_columns_equivalent(sql)` antes de construir nada; lo cubre `tests/unit/test_iceberg_table_contract.py`.
4. **Agregar columnas a un incremental exige reconstruirlo.** `silver.produccion_pozo_mensual` sumó `sigla` e `idareayacimiento` con `on_schema_change='append_new_columns'`: las columnas se agregan, pero las filas que ya estaban quedan en NULL, porque el incremental solo procesa lo nuevo de bronze. En local se borró la tabla (`drop_table` vía PyIceberg) y se reconstruyó desde bronze. `--full-refresh` no sirve sobre Iceberg (renombra dentro de una transacción, igual que `table`).
5. **Test genérico `no_negativo`** (en lugar del nombre `produccion_no_negativa` del plan), aplicado con `severity: warn` a petróleo, gas y agua: los datos reales traen algunos negativos y no deben frenar el pipeline. Se suman `positivo` (tipo de cambio) y `dbt_utils_free_unique_combination` (unicidad compuesta sin depender del paquete `dbt_utils`).
6. **`silver.pozos` lee bronze**, no silver de producción: necesita atributos (formación, profundidad, proyecto, clasificación) que silver de producción no guarda. Toma el último mes informado por pozo y agrega `primer_mes` y `ultimo_mes`.
7. **Conversiones** en `fct_produccion_mensual`: 1 m³ = 6,2898 bbl; 1.000 m³ de gas = `var('mmbtu_por_mil_m3')` MMBtu, 36,6214 por defecto (9.300 kcal/m³).

8. **Marts sin valorización** (el ruling que el plan ya preveía). `mart_produccion_operadora` y `mart_produccion_cuenca` no llevan columnas en USD/ARS; la página de valorización del dashboard va a leer `fct_valorizacion_mensual`. Así ningún mart depende de la EIA y `--exclude tag:eia+` no se los lleva.
9. **`memory_limit` de DuckDB en 3 GB** en el perfil `local` (variable `DBT_DUCKDB_MEMORY_LIMIT`). Sin tope, el build de seis años llegó a 3,8 GiB de RSS; con el tope, la reconstrucción completa quedó en 3,1 GiB.
10. **`mes_desde_inicio`** cuenta meses calendario desde el primer mes con petróleo o gas > 0 (NULL antes de ese mes). La producción relativa al pico es NULL si el pico es 0.

11. **Total de la valorización:** NULL si falta el precio de Brent o el de Henry Hub en el mes; con los dos precios, suma lo informado (un pozo sin gas informado vale su petróleo; NULL si no informó ni petróleo ni gas). La primera versión dejaba el total en NULL para cualquier pozo sin gas informado, y la suma de totales en el dashboard habría perdido el petróleo de esos pozos (encontrado en la revisión final).

## Build en local (2018-2023, 5,66 M filas)

WSL2 con 8 GB; MinIO y Lakekeeper locales. Comando: `uv run dbt build --project-dir transform --profiles-dir transform --exclude tag:eia+`.

| Paso | Resultado | Tiempo total | Memoria pico (RSS) |
|---|---|---|---|
| Build con silver incremental (entran 2021-2023), sin `memory_limit` | 49 nodos: 46 PASS, 3 WARN | 20,5 s | 3,8 GiB |
| Build completo desde cero (silver de producción borrado), `memory_limit` 3 GB | 49 nodos: 46 PASS, 3 WARN | 24,8 s | 3,1 GiB |

Resultados de gold: `dim_pozo` 83.013, `dim_empresa` 86, `dim_yacimiento` 1.243, `dim_fecha` 72 meses, `fct_produccion_mensual` 5.663.085, `mart_produccion_operadora` 4.064, `mart_produccion_cuenca` 1.073, `mart_declinacion_pozos` 5.663.085.

WARN (producción negativa, se conserva tal como la publica la Secretaría): agua 21 filas, gas 4, petróleo 2.

Petróleo / gas por año (millones de m³ / miles de millones de m³): 2018 28,9 / 47,0; 2019 30,0 / 49,3; 2020 28,5 / 45,1; 2021 30,4 / 45,3; 2022 34,4 / 48,4; 2023 34,3 / 44,8. **2023 está subestimado**: diciembre llegó casi vacío en la captura disponible (ver `notas-fase2.md`). El dashboard debería avisarlo o cortar en noviembre de 2023.

## Pendiente

- **Valorización:** `precios_commodities_diarios` y `fct_valorizacion_mensual` (tag `eia`) se prueban en `ci` con fixtures, pero en local esperan la `EIA_API_KEY`. Con la clave: `ducto run source eia_brent_spot`, `ducto run source eia_henry_hub_spot` y `dbt build` sin el `--exclude`.
