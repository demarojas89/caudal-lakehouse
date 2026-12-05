# 2. Recorrido de un dato

Esta página sigue **un solo dato** desde el CSV de la Secretaría de Energía hasta el dashboard: la producción del pozo `YPF.Nq.SOil-391(h)` en **junio de 2023**. Es un pozo horizontal de YPF en Loma Campana (Neuquén), en la formación Vaca Muerta, que produjo petróleo y gas todos los meses desde 2020. Lectura: unos 9 minutos.

Los valores son reales: salen del lakehouse local, cargado el 2026-12-04 con la producción 2020-2023. Cada parada trae la consulta para repetirla con la consola SQL (ver [Levantar y testear](guias/levantar-y-testear.md)):

```bash
set -a && . ./.env && set +a
uv run python -m scripts.dev.consultar "select ..."
```

## El recorrido completo

```mermaid
sequenceDiagram
    autonumber
    participant SE as Secretaría de Energía
    participant DR as landing-drop
    participant D as ducto
    participant L as landing
    participant B as bronze
    participant DBT as dbt + DuckDB
    participant S as silver
    participant G as gold
    participant C as dashboard y sinks

    SE->>DR: CSV anual (script de descarga)
    D->>DR: ¿archivos nuevos o con otro ETag?
    D->>L: copia del CSV original
    D->>B: filas como texto + columnas de metadatos
    DBT->>B: filas ingeridas desde la última corrida
    DBT->>S: tipa, deja la última versión y hace merge
    DBT->>G: convierte unidades y valoriza
    C->>G: leen las tablas gold
```

## 1. El archivo llega a `landing-drop`

La Secretaría publica un CSV por año con todos los pozos del país: `produccion-2023.csv` pesa 268 MiB. El script `scripts/energia/descargar_produccion.py` lo baja y lo deja en el bucket `landing-drop`, con el prefijo `energia/`. Ese script **no es parte del framework**: simula a alguien que deja archivos en un bucket, que es como llegan muchos datos en la vida real. Como el portal de datos estaba caído, el script lo trae de las copias de Internet Archive ([notas de la fase 2](adr/notas-fase2.md)).

## 2. `ducto` lo copia a landing

El source `pipelines/sources/energia_produccion_pozos.yaml` le dice a `ducto` que busque `produccion-*.csv` en esa conexión. `ducto` lista el bucket y compara el [ETag](glosario.md#etag) de cada archivo con el de la última carga, que guarda en su [estado](glosario.md#estado-incremental). Un archivo nuevo, o uno republicado con otro contenido, se procesa; uno igual se saltea.

Antes de leerlo, `ducto` copia el archivo tal cual a [landing](glosario.md#landing), con la ruta `<source>/<fecha>/<id de corrida>/<archivo>`:

```
landing/energia_produccion_pozos/2026-12-04/20261204T211445Z-bdaa4a78/produccion-2023.csv
```

Si algún día hay que recargar, se lee de ahí, sin pedirle nada a la fuente.

## 3. Bronze: el crudo, como texto

`ducto` lee el CSV desde landing y lo agrega (*append*) a la tabla Iceberg `bronze.energia__produccion_pozos`. **Todas las columnas del archivo quedan como texto** (`VARCHAR`), aunque sean números o fechas, y se suman cuatro columnas de metadatos:

| Columna | Valor en nuestra fila | Qué es |
|---|---|---|
| `idpozo`, `anio`, `mes` | `'160932'`, `'2023'`, `'6'` | La clave, como texto |
| `prod_pet` | `'3698.98'` | Petróleo del mes, en m³ |
| `prod_gas` | `'329.45'` | Gas del mes, en miles de m³ |
| `prod_agua` | `'157.49'` | Agua del mes, en m³ |
| `sigla`, `empresa`, `formacion` | `'YPF.Nq.SOil-391(h)'`, `'YPF S.A.'`, `'vaca muerta'` | Atributos del pozo ese mes |
| `fecha_data` | `'2023-06-30'` | Fecha del dato |
| `_source` | `'energia_produccion_pozos'` | Qué source la cargó |
| `_batch_id` | `'20261204T211445Z-bdaa4a78'` | Id de la corrida de `ducto` (el mismo de la ruta de landing) |
| `_file` | `'energia/produccion-2023.csv'` | Archivo de origen |
| `_ingested_at` | `2026-12-04 21:15:05 UTC` | Cuándo se escribió (la única columna con tipo) |

La tabla tiene 42 columnas: las 38 del archivo y las 4 de metadatos. Entre las del archivo están la inyección de agua o gas, el tipo de extracción (`'Surgencia Natural'`) y la profundidad (`'5930'`).

```sql
select * from lake.bronze.energia__produccion_pozos
where idpozo = '160932' and anio = '2023' and mes = '6'
```

¿Por qué texto? Porque bronze tiene que aceptar **cualquier** cosa que mande la fuente. Si un mes la Secretaría escribe `'s/d'` en una columna numérica, la carga no falla y el dato queda guardado; el problema se resuelve en silver, donde se puede corregir y volver a correr sin pedirle el dato a nadie.

## 4. Silver: tipado y última versión

El modelo dbt `transform/models/silver/produccion_pozo_mensual.sql` es [incremental](glosario.md#incremental-y-merge): en cada corrida lee de bronze **solo las filas con un `_ingested_at` posterior** al máximo que ya tiene. De esas filas se queda con la más reciente por pozo y mes, convierte cada columna a su tipo y hace `merge` por la clave `(idpozo, anio, mes)`:

| `idpozo` | `anio` | `mes` | `idempresa` | `areayacimiento` | `prod_pet` | `prod_gas` | `prod_agua` | `fecha_data` |
|---|---|---|---|---|---|---|---|---|
| 160932 (`bigint`) | 2023 | 6 | YPF | LOMA CAMPANA | 3698.98 (`double`) | 329.45 | 157.49 | 2023-06-30 (`date`) |

```sql
select * from lake.silver.produccion_pozo_mensual
where idpozo = 160932 and anio = 2023 and mes = 6
```

Silver ya no tiene todas las columnas de bronze: solo las que usa gold, más `_file`, `_batch_id` y `_ingested_at` para rastrear de dónde salió cada fila.

## 5. Gold: unidades del mercado y valorización

### `fct_produccion_mensual`

Una fila por pozo y mes, con la producción en las unidades en las que se cotiza: petróleo en barriles (1 m³ = 6,2898 bbl) y gas en millones de BTU (1.000 m³ = 36,6214 MMBtu, con un poder calorífico de referencia de 9.300 kcal/m³).

| `idpozo` | `mes` | `idempresa` | `petroleo_m3` | `petroleo_bbl` | `gas_mil_m3` | `gas_mmbtu` | `agua_m3` |
|---|---|---|---|---|---|---|---|
| 160932 | 2023-06-01 | YPF | 3698.98 | 23265.844404 | 329.45 | 12064.92023 | 157.49 |

Las cuentas: 3.698,98 × 6,2898 = 23.265,84 bbl y 329,45 × 36,6214 = 12.064,92 MMBtu.

### `fct_valorizacion_mensual`

La misma fila, con precios y tipo de cambio de ese mes: el **promedio simple de los días con dato**. En junio de 2023 hubo 22 días con Brent, 21 con Henry Hub y 20 con tipo de cambio A 3500.

| Columna | Valor |
|---|---|
| `precio_brent_usd_bbl` | 74,84 USD/bbl |
| `precio_hh_usd_mmbtu` | 2,18 USD/MMBtu |
| `tipo_cambio_a3500` | 248,76 ARS/USD |
| `valor_petroleo_usd` | 1.741.194,64 (23.265,84 bbl × 74,84) |
| `valor_gas_usd` | 26.267,05 (12.064,92 MMBtu × 2,18) |
| `valor_total_usd` | **1.767.461,70** |
| `valor_total_ars` | **439.676.723,99** (× 248,76) |

```sql
select * from lake.gold.fct_valorizacion_mensual
where idpozo = 160932 and mes = date '2023-06-01'
```

Este pozo es petrolífero: el 98,5 % de su valor es petróleo. Si faltara el precio de Brent o el de Henry Hub de un mes, el total queda `NULL` y no 0, para que un hueco de datos no se confunda con producción sin valor.

### Dimensiones y marts

El pozo se describe en `dim_pozo` (sigla, operadora, yacimiento, cuenca, formación, profundidad de 5.930 m, y las banderas `es_vaca_muerta` y `es_no_convencional`, las dos verdaderas) y la operadora en `dim_empresa` (`YPF` → `YPF S.A.`). Los marts suman nuestra fila a sus agregados. Por ejemplo, en `mart_produccion_cuenca` es una de las 1.542 que suman los 1.385.024,6 m³ de petróleo no convencional de Vaca Muerta en la cuenca Neuquina en junio de 2023: este pozo aporta el 0,27 %. Las tablas gold se describen en [Modelo de datos](04-modelo-de-datos.md).

## 6. Consumidores: dashboard y sinks

- **Dashboard:** el script `scripts/dashboard/snapshot.py` agrega gold por cuenca, operadora y mes y lo guarda como Parquet en `dashboard/sources/caudal/data/`. Ese snapshot se commitea a mano y Evidence lo publica. La [página de valorización](https://demarojas89.github.io/caudal-lakehouse/valorizacion/) muestra nuestra fila dentro del total de la cuenca Neuquina. El snapshot publicado es del 2026-12-03, anterior a la recarga del 2026-12-04, así que sus totales pueden diferir un poco de los de esta página.
- **Sinks:** `export_valorizacion_partner` deja el último mes de `fct_valorizacion_mensual` en un Parquet en el bucket `partner-exports`, y `reporte_mensual_operadoras` manda por POST el último mes de `mart_produccion_operadora` a la API del partner. Siempre "el último mes": en esta carga es diciembre de 2023 (incompleto: 5.894 filas contra 81.543 de noviembre), no junio, así que nuestra fila no sale por los sinks.

## Cuando la fuente corrige un dato

La Secretaría republica un año cuando las empresas rectifican lo que informaron. El recorrido es el mismo y nada se pisa a mano:

1. El CSV nuevo reemplaza al viejo en `landing-drop` y tiene **otro ETag**.
2. `ducto` lo detecta, lo copia a landing con otra ruta y **agrega** el año completo a bronze. La versión vieja sigue ahí, con su `_ingested_at` anterior.
3. En silver, la corrida incremental lee solo lo nuevo, se queda con la última versión de cada pozo y mes y el `merge` **reemplaza** la fila existente.
4. Gold se reconstruye entero en cada corrida de dbt, así que toma el valor corregido.

Bronze guarda la historia completa; silver y gold, la verdad vigente. Este pozo tiene una sola versión de cada año, así que la rectificación no se ve en él.

## ¿Por qué así?

- Por qué bronze guarda texto y el tipado se hace en silver: [decisión 5](06-decisiones-clave.md#5-bronze-como-texto).
- Por qué landing guarda el archivo original: [decisión 6](06-decisiones-clave.md#6-landing-guarda-el-original).
- Por qué dbt escribe Iceberg con una materialización propia: [decisión 4](06-decisiones-clave.md#4-dbt-escribe-iceberg-directo).
- Por qué los sinks publican solo lo que cambió: [decisión 9](06-decisiones-clave.md#9-sinks-por-assets-con-huella).
