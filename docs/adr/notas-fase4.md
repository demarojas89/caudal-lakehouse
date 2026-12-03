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

## Build en local (2018-2020)

| Paso | Resultado | Tiempo total | Memoria pico (RSS) |
|---|---|---|---|
| `dbt build --select +gold --exclude tag:eia+` (silver de producción reconstruido) | 33 nodos: 30 PASS, 3 WARN | 9,6 s | 3,8 GB |

WARN: valores negativos en `fct_produccion_mensual` (agua: 11, gas: 2, petróleo: 1).
