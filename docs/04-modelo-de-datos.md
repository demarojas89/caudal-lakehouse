# 4. Modelo de datos

Qué tablas hay en cada capa, qué representa una fila de cada una y cómo se relacionan las de gold. Lectura: unos 8 minutos.

La **granularidad** de una tabla es la respuesta a "¿una fila de esta tabla es una…?". Es lo primero que hay que saber antes de sumar o cruzar tablas: si se suman dos tablas de granularidad distinta, se cuentan las cosas dos veces.

Las cantidades de filas son las del lakehouse local el 2026-12-05, con la producción 2020-2023 cargada (diciembre de 2023 está incompleto).

## Bronze: 5 tablas

Una tabla por source, con el nombre `<sistema>__<entidad>`. Todo es texto, y bronze solo recibe *append*: si una fuente manda el mismo registro dos veces, quedan dos filas. Los sources del BCRA y la EIA piden de nuevo los últimos 7 días en cada corrida (`lookback`), para captar correcciones, y Open-Meteo pide la ventana completa cada vez, así que bronze **tiene duplicados a propósito**. Silver los resuelve.

| Tabla | Una fila es… | Clave (en silver) | Filas | Source |
|---|---|---|---|---|
| `energia__produccion_pozos` | un pozo en un mes, **en una carga** | `idpozo`, `anio`, `mes` | 3.785.758 | `energia_produccion_pozos` (CSV) |
| `bcra__tipo_cambio_a3500` | un día hábil, en una carga | `fecha` | 2.164 | `bcra_tipo_cambio_a3500` (API) |
| `eia__brent_spot` | un día con precio, en una carga | `period`, `series` | 2.260 | `eia_brent_spot` (API) |
| `eia__henry_hub_spot` | un día con precio, en una carga | `period`, `series` | 2.235 | `eia_henry_hub_spot` (API) |
| `open_meteo__clima_diario` | **un sitio en una carga**, con las series diarias como arreglos JSON | sitio (por coordenadas) | 4 | `open_meteo_clima_diario` (API) |

El tipo de cambio y los precios se cargan desde 2018; la producción, desde 2020.

## Silver: 6 modelos

En `transform/models/silver/`. Tipados, con nombres limpios y **una fila por clave**.

| Modelo | Una fila es… | Clave | Lee de | Cómo se escribe | Filas |
|---|---|---|---|---|---|
| `produccion_pozo_mensual` | un pozo en un mes (última versión publicada) | `idpozo`, `anio`, `mes` | bronze de producción | incremental `merge` | 3.785.758 |
| `pozos` | un pozo, con los atributos de su último mes informado | `idpozo` | bronze de producción | se reconstruye | 82.562 |
| `cotizaciones_diarias` | un día hábil con tipo de cambio A 3500 (pesos por dólar) | `fecha` | bronze del BCRA | incremental `merge` | 2.164 |
| `precios_commodities_diarios` | un día y una serie: `RBRTE` (Brent, USD/bbl) o `RNGWHHD` (Henry Hub, USD/MMBtu) | `fecha`, `serie` | bronze de la EIA (las dos tablas) | incremental `merge` | 4.495 |
| `sitios_renovables` | un sitio de un parque eólico o solar, con sus coordenadas | `sitio` | datos fijos en el SQL | se reconstruye | 4 |
| `clima_renovables_diario` | un sitio en un día: radiación, viento a 100 m, temperatura | `sitio`, `fecha` | bronze de Open-Meteo + `sitios_renovables` | incremental `merge` | 13.040 |

`pozos` lee de bronze y no de `produccion_pozo_mensual` porque necesita columnas que silver no guarda, como la formación y la profundidad.

## Gold: 10 modelos

En `transform/models/gold/`, todos con [contrato](glosario.md#contrato): columnas y tipos declarados en `gold.yml`. Hay tres tipos de tabla:

- **Dimensiones** (`dim_*`): describen *cosas* (un pozo, una empresa). Pocas filas, muchas columnas de texto.
- **Hechos** (`fct_*`): registran *mediciones* (cuánto produjo un pozo en un mes). Muchas filas, columnas numéricas y claves hacia las dimensiones.
- **Marts** (`mart_*`): hechos ya agregados o calculados para un uso concreto, como una página del dashboard o un sink.

| Modelo | Una fila es… | Clave | Filas |
|---|---|---|---|
| `dim_pozo` | un pozo (atributos del último mes, banderas `es_vaca_muerta` y `es_no_convencional`, primer y último mes) | `idpozo` | 82.562 |
| `dim_empresa` | una operadora, con su último nombre informado | `idempresa` | 63 |
| `dim_yacimiento` | un área o yacimiento, con su cuenca y provincia | `idareayacimiento` | 1.215 |
| `dim_fecha` | un mes del período con producción (primer día del mes) | `mes` | 48 |
| `fct_produccion_mensual` | un pozo en un mes: petróleo en m³ y bbl, gas en miles de m³ y MMBtu, agua en m³ | `idpozo`, `mes` | 3.785.758 |
| `fct_valorizacion_mensual` | un pozo en un mes: precios y tipo de cambio del mes y valor en USD y ARS | `idpozo`, `mes` | 3.785.758 |
| `mart_produccion_operadora` | una operadora en un mes: producción total y pozos activos | `mes`, `idempresa` | 2.607 |
| `mart_produccion_cuenca` | una cuenca en un mes, separada por convencional o no y por Vaca Muerta o no | `mes`, `cuenca`, `es_no_convencional`, `es_vaca_muerta` | 714 |
| `mart_declinacion_pozos` | un pozo en un mes: meses desde que empezó a producir y producción relativa a su pico | `idpozo`, `mes` | 3.785.758 |
| `mart_renovables_mensual` | un sitio en un mes: radiación media y total, viento medio y máximo, temperatura | `mes`, `sitio` | 432 |

### El esquema estrella

Los dos hechos y sus dimensiones forman un **esquema estrella**: el hecho en el centro y una dimensión por cada forma de mirarlo (qué pozo, qué mes, qué operadora, qué yacimiento). Para responder "¿cuánto petróleo produjo cada cuenca en 2023?" se parte del hecho, se une `dim_pozo` por `idpozo` para obtener la cuenca y se agrupa.

```mermaid
erDiagram
    dim_pozo ||--o{ fct_produccion_mensual : "idpozo"
    dim_fecha ||--o{ fct_produccion_mensual : "mes"
    dim_empresa |o--o{ fct_produccion_mensual : "idempresa (operadora del mes)"
    dim_yacimiento |o--o{ fct_produccion_mensual : "idareayacimiento"
    dim_pozo ||--o{ fct_valorizacion_mensual : "idpozo"
    fct_produccion_mensual ||--|| fct_valorizacion_mensual : "idpozo + mes"

    fct_produccion_mensual {
        bigint idpozo PK, FK
        date mes PK, FK
        varchar idempresa FK
        varchar idareayacimiento FK
        double petroleo_m3
        double petroleo_bbl
        double gas_mil_m3
        double gas_mmbtu
        double agua_m3
    }
    fct_valorizacion_mensual {
        bigint idpozo PK, FK
        date mes PK
        varchar idempresa
        double precio_brent_usd_bbl
        double precio_hh_usd_mmbtu
        double tipo_cambio_a3500
        double valor_total_usd
        double valor_total_ars
    }
    dim_pozo {
        bigint idpozo PK
        varchar sigla
        varchar idempresa
        varchar cuenca
        varchar formacion
        boolean es_vaca_muerta
        boolean es_no_convencional
        date primer_mes
        date ultimo_mes
    }
    dim_empresa {
        varchar idempresa PK
        varchar empresa
    }
    dim_yacimiento {
        varchar idareayacimiento PK
        varchar areayacimiento
        varchar cuenca
        varchar provincia
    }
    dim_fecha {
        date mes PK
        integer anio
        integer mes_num
        integer trimestre
    }
```

El diagrama muestra solo las claves y las columnas principales. La lista completa, con tipos y descripciones, está en `transform/models/gold/gold.yml`, que es la fuente de verdad (el contrato).

Las relaciones del diagrama las verifica dbt con tests `relationships`: cada `idpozo` de un hecho tiene que existir en `dim_pozo`, y lo mismo para las otras claves.

Hay un detalle que confunde. **La operadora de un pozo puede cambiar** con el tiempo, porque los pozos se venden. `fct_produccion_mensual.idempresa` es la operadora **de ese mes**, mientras que `dim_pozo.idempresa` es la del **último** mes. Para "¿cuánto produjo cada operadora?" se usa la del hecho, que es lo que hace `mart_produccion_operadora`.

### Quién usa cada mart

| Mart | Lo usa |
|---|---|
| `mart_produccion_operadora` | Página de producción del dashboard y sink `reporte_mensual_operadoras` (POST a la API del partner) |
| `mart_produccion_cuenca` | Página de producción del dashboard |
| `mart_declinacion_pozos` | Página de declinación del dashboard (curvas por cohorte de pozos que empezaron el mismo año) |
| `mart_renovables_mensual` | Página de recurso renovable del dashboard |

`fct_valorizacion_mensual` no tiene mart propio: la página de valorización y el sink `export_valorizacion_partner` lo leen directamente.

## Supuestos de negocio

- **Conversiones:** 1 m³ de petróleo = 6,2898 bbl. 1.000 m³ de gas = 36,6214 MMBtu (poder calorífico de referencia de 9.300 kcal/m³; es una variable de dbt, `mmbtu_por_mil_m3`).
- **La valorización es indicativa:** precios de referencia internacionales (Brent y Henry Hub spot), no los precios que cobró cada empresa. No descuenta regalías, retenciones ni diferencias de calidad, y no usa los precios regulados del mercado interno.
- **Promedios mensuales:** precio y tipo de cambio de un mes son el promedio simple de los días con dato. Un mes sin precio o sin tipo de cambio queda `NULL`, nunca 0.
- **Tipo de cambio:** la Comunicación A 3500 del BCRA, el mayorista oficial.
- **Pozo activo:** un pozo con petróleo o gas mayor a 0 en el mes.
- **Datos incompletos:** diciembre de 2023 trae 5.894 filas, contra unas 81.500 de un mes normal. La copia disponible es de días después del cierre del año y le faltan las declaraciones tardías ([notas de la fase 2](adr/notas-fase2.md)).

## ¿Por qué así?

- Por qué silver deduplica y no bronze: [decisión 5](06-decisiones-clave.md#5-bronze-como-texto).
- Por qué gold tiene contratos y quién depende de ellos: [decisión 9](06-decisiones-clave.md#9-sinks-por-assets-con-huella).
- Por qué el dashboard lee un snapshot y no gold directo: [decisión 10](06-decisiones-clave.md#10-dashboard-desde-un-snapshot-manual).
