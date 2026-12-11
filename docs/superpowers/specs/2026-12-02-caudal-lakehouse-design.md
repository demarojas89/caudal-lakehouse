# caudal-lakehouse — Documento de diseño

> **Nota (2026-12-10):** el egreso (sinks) se retiró y el lakehouse migra a AWS (S3, Glue, Athena) con Terraform; ver [2026-12-10-aws-athena-terraform-design.md](2026-12-10-aws-athena-terraform-design.md).

- **Fecha:** 2026-12-02
- **Estado:** borrador para aprobación
- **Siguiente paso:** plan de implementación (`docs/PLAN.md`)
- **Nombres** (decididos el 2026-12-02, durante la PoC): el proyecto se llama **caudal-lakehouse** (antes `data-mini-framework`) y el motor declarativo y su CLI, **`ducto`** (antes `dmf`). El proyecto dbt vive en `transform/`, con nombre `caudal_transform`. El namespace de metadatos del motor es `ducto_meta`.

---

## 1. Intención y por qué

Proyecto personal para **aprender ingeniería de datos moderna y mostrarlo en un portfolio**. No es un producto para clientes; lo que tiene que lucir es el **criterio de diseño**: un framework de punta a punta, desde la ingesta hasta una capa gold/mart curada, pensado como lo usaría una **empresa chica** que después necesita **escalar** a la nube sin rehacerlo.

La pieza distintiva es la **ingesta y el egreso declarativos**: agregar una fuente (API REST o archivos CSV/JSON en S3) o un destino (API externa, bucket de un partner) se hace **escribiendo un YAML, sin desarrollo**. El motor que interpreta esos YAML es **propio**, porque construirlo es justamente lo que se quiere aprender y mostrar.

El caso de uso de ejemplo es **energía con capa financiera**: producción real de petróleo y gas de Argentina, valorizada en USD y ARS con cotizaciones públicas. Combina un dominio que interesa aprender (energía) con la experiencia previa del autor (finanzas y banca).

## 2. Objetivos, no-objetivos y anti-objetivos

### Objetivos

1. Un **motor de ingesta declarativo propio** que lleve datos de APIs REST y de archivos en S3 a tablas **Iceberg** (bronze), con carga incremental, estado y contratos de esquema.
2. Un **motor de egreso declarativo** que publique modelos gold a una API externa o a un bucket, con reintentos y dead letter.
3. **Transformaciones con dbt + DuckDB**: bronze → silver → gold, con tests, contratos y documentación.
4. **Orquestación con Airflow 3 vía Astro CLI**: DAGs generados a partir de los YAML, dbt renderizado con Cosmos y encadenamiento por datos (Assets).
5. **Dashboard público** con Evidence en GitHub Pages, para que cualquiera vea el resultado sin clonar el repo.
6. **Todo corre local** con un comando, y está **preparado para AWS** cambiando configuración, no código. En la v1, "preparado" significa:
   - Toda la configuración dependiente del entorno (endpoints, buckets, catálogo, proveedor de secretos) vive en perfiles por entorno (`local`, `aws`), fuera del código.
   - Un **test automático** falla si aparecen hosts, puertos, buckets o rutas locales embebidos en el código.
   - El código específico de AWS (resolver de Secrets Manager, autenticación SigV4 contra Glue/S3 Tables, credenciales S3 en DuckDB) **no** se escribe en la v1: se hace en la fase de nube, con una cuenta real para probarlo.
7. **Demostración en vivo de la promesa**: agregar una fuente nueva (p. ej. renovables) escribiendo solo YAML.

### No-objetivos (por ahora)

- Streaming o CDC desde bases de datos.
- Interfaz gráfica para editar los YAML.
- Multiusuario, multi-tenant o control de acceso fino.
- Garantías exactly-once en el egreso. Se aceptan at-least-once más idempotencia del lado receptor.
- Volúmenes que excedan un solo nodo. La escalabilidad se demuestra con la arquitectura (formatos abiertos, catálogo REST, motor reemplazable), no con un clúster.
- Desplegar en la nube. Solo se deja preparado y documentado; el despliegue real es una fase futura.
- Renovables y litio en la primera versión. Quedan como extensión que se suma solo con YAML.

### Anti-objetivos (sería un fracaso aunque "funcione")

- **No llegar a gold** por quedarse puliendo el motor de ingesta. El alcance de cada conector está fijado (sección 6.3).
- Que agregar una fuente **requiera escribir Python**.
- **Secretos dentro de los YAML** o del repo.
- Rutas, hosts o supuestos locales embebidos en el código que **bloqueen la migración a la nube**.
- Un repo que **no se pueda levantar** siguiendo el README.

## 3. Restricciones

- **Máquina de desarrollo:** Windows 11 con WSL2 (Ubuntu). Al 2026-12-02 no hay Docker ni Python instalados en Windows.
  - Todo el desarrollo vive **dentro de Ubuntu en WSL2**, con el repo en el sistema de archivos Linux.
  - Docker Desktop usa el motor WSL2 con la integración de Ubuntu activada.
  - Python se maneja con `uv` dentro de Ubuntu. No se instala Python en Windows.
- **Costo cero en local.** Todas las piezas son open source o gratuitas. Única excepción: la API de la EIA pide una clave gratuita.
- **Un solo nodo:** DuckDB es el motor de cómputo.
- **Nube objetivo:** AWS (S3 + Glue Data Catalog o S3 Tables), con **Astro** de Astronomer como Airflow administrado en el futuro (pago). MWAA o ECS quedan como alternativas.
- **Formatos abiertos:** Iceberg sobre Parquet, con catálogo REST, para que motor y nube sean reemplazables.

## 4. Enfoques considerados

### 4.1 Motor de ingesta

| Opción | Resumen | Por qué sí / por qué no |
|---|---|---|
| A. YAML propio + dlt por debajo | Los YAML se traducen a dlt | Llega rápido y es robusto, pero se aprende poco y en el portfolio se lee "usó dlt" |
| **B. Motor propio con alcance acotado** ✅ | Spec, registro de conectores, estado, contratos y escritura Iceberg propios; dos conectores de ingesta y sinks propios | **Elegida por el autor.** Máximo aprendizaje y es la pieza que más luce. El riesgo de tiempo se controla con el alcance fijo |
| C. Motor propio + dlt como plugin | Igual que B, pero el conector REST delega en dlt | Dos formas de hacer lo mismo; complejidad sin valor al inicio. Queda como extensión futura que prueba el sistema de plugins |

### 4.2 Caso de negocio

| Opción | Por qué sí / por qué no |
|---|---|
| E-commerce (DummyJSON + ERP sintético) | Fácil de entender, pero datos de juguete y sin vínculo con el autor |
| Fintech/bancario | Experiencia del autor, pero los datos centrales (cuentas, transacciones) serían sintéticos |
| **Energía + capa financiera** ✅ | **Elegida.** Datos reales y voluminosos, dominio que interesa aprender, y la valorización financiera aprovecha la experiencia del autor |

### 4.3 Consumo de gold

| Opción | Por qué sí / por qué no |
|---|---|
| Solo SQL y dbt docs | Cero piezas extra, pero nadie ve nada sin clonar |
| **Evidence.dev en GitHub Pages** ✅ | **Elegida.** Link público, "BI como código", coherente con la filosofía declarativa |
| Metabase o Superset en Docker | Potente, pero sin link público y suma un servicio pesado |

### 4.4 Orquestación

| Opción | Por qué sí / por qué no |
|---|---|
| Airflow propio en Docker Compose | Exige mantener la instancia; el autor no quiere |
| **Astro CLI (gratis) → Astro (pago) en el futuro** ✅ | **Elegida.** `astro dev start` levanta Airflow 3 sin mantenimiento manual y el mismo proyecto se despliega a Astro con `astro deploy`. Cosmos también es de Astronomer |

### 4.5 Nube

**AWS** (decisión propuesta y aceptada): es la de mayor demanda laboral en ingeniería de datos y el mapeo es directo. Google Cloud (GCS + BigLake) queda como alternativa; el diseño no la impide.

## 5. Arquitectura

```
 Fuentes                    Motor ducto (YAML)            Lakehouse Iceberg (catálogo REST)        Consumo / Egreso
 ───────                    ────────────────            ─────────────────────────────────        ────────────────
 CSV producción por pozo ─┐                             landing  (archivo/respuesta crudo)
 (Sec. Energía, en MinIO) │                             bronze   (append + metadata)      ── dbt ──► silver ── dbt ──► gold
 API BCRA (USD/ARS)      ─┼──► conectores ──► escritor ─►                                                                │
 API EIA (Brent, HH)     ─┤    + estado    PyIceberg                                                                     ├─► Evidence (GitHub Pages)
 API simulada (tests)    ─┘    + contrato                                                                                ├─► sink webhook/API
                                                                                                                         └─► sink bucket "partner"
                    Orquestación: Airflow 3 (Astro CLI) — DAGs generados desde YAML, dbt vía Cosmos, encadenado por Assets
```

### 5.1 Capas

| Capa | Contenido | Quién escribe | Modo |
|---|---|---|---|
| **landing** | El archivo o la respuesta de API tal como llegó (auditoría y reproceso) | ducto | Objetos en `s3://landing/<source>/<fecha>/<batch_id>/` |
| **bronze** | Datos crudos como tabla + `_ingested_at`, `_source`, `_batch_id`, `_file` / `_request` | ducto (PyIceberg) | Iceberg, **append** |
| **silver** | Tipado, nombres normalizados, deduplicado, última versión por clave natural | dbt + DuckDB | Iceberg, merge/upsert por clave |
| **gold** | Hechos y dimensiones de negocio, métricas | dbt + DuckDB | Iceberg (plan B: ver 7.1) |
| **meta** | Estado incremental, registro de corridas, dead letter de sinks | ducto | Tablas Iceberg en el namespace `ducto_meta` |

### 5.2 Componentes locales

| Componente | Local | AWS (futuro) |
|---|---|---|
| Object storage | MinIO | S3 |
| Catálogo Iceberg | Lakekeeper (REST) | Glue Data Catalog / S3 Tables (endpoint Iceberg REST) |
| Cómputo | DuckDB (embebido en ducto y dbt-duckdb) | DuckDB en el worker (Astro o ECS) |
| Transformación | dbt Core + dbt-duckdb | igual |
| Orquestación | Airflow 3 vía Astro CLI | Astro (o MWAA/ECS) |
| Secretos | `.env` (fuera del repo) | AWS Secrets Manager |
| Dashboard | Evidence (dev server local) | Evidence en GitHub Pages |

Hay que verificar en la Fase 0 que MinIO y Lakekeeper se puedan levantar junto con Airflow mediante el `docker-compose.override.yml` que soporta Astro CLI, para que `astro dev start` levante todo. Si no se puede, quedan en un `docker compose` aparte y el README lo indica.

## 6. Motor `ducto`

### 6.1 Recursos declarativos

Tres tipos de recurso, cada uno en su propio YAML bajo `pipelines/`:

- **`connection`:** cómo conectarse (base URL, autenticación, bucket). Los secretos se referencian como `${secret:NOMBRE}` y se resuelven en tiempo de ejecución desde el proveedor configurado: variables de entorno en local, Secrets Manager en la nube.
- **`source`:** qué leer, cómo paginar o qué patrón de archivos, la estrategia incremental, la clave primaria, el contrato de esquema, la tabla bronze destino y el schedule o trigger.
- **`sink`:** qué modelo publicar (tabla gold), filtro incremental, destino (API o bucket), mapeo de campos, lote, reintentos, dead letter y la dependencia (asset) que lo dispara.

Ejemplo ilustrativo; la forma exacta la define el plan:

```yaml
kind: source
name: bcra_usd_oficial
connection: bcra
type: rest_api
request:
  endpoint: /estadisticascambiarias/v1.0/Cotizaciones/USD
  params: { fechadesde: "{{ incremental.start }}", fechahasta: "{{ run.date }}" }
pagination: { type: offset, limit_param: limit, offset_param: offset, page_size: 1000 }
records_path: "$.results[*]"
incremental: { field: fecha, initial: "2018-01-01", lookback: 7d }
primary_key: [fecha, codigo_moneda]
schema_contract: evolve        # evolve | freeze | discard_new_columns
schedule: "0 9 * * 1-5"
target: { table: bronze.bcra__cotizaciones }
```

Todo YAML se valida con modelos **Pydantic**. De ellos se exporta un **JSON Schema** que sirve para autocompletar en el editor y para validar en CI.

### 6.2 Núcleo

- **Registro de conectores y sinks:** cada `type` es una clase Python con una interfaz común. Las fuentes implementan `extract(spec, state) -> lotes Arrow`; los sinks implementan `publish(spec, lote) -> resultado`. Un tipo nuevo se registra una vez y queda disponible para todos los YAML. Ese es el punto de extensión.
- **Escritor Iceberg:** recibe lotes Arrow, agrega las columnas de metadata y hace append a bronze vía **PyIceberg** contra el catálogo REST. Antes guarda el crudo en landing.
- **Estado incremental:** watermark o cursor por source, guardado en `ducto_meta.state`. Se actualiza **solo después** de un commit exitoso en bronze. Re-ejecutar el mismo intervalo no rompe nada (bronze es append con `_batch_id`; silver deduplica).
- **Contratos de esquema:**
  - `evolve`: agrega columnas nuevas.
  - `freeze`: falla si cambia el esquema.
  - `discard_new_columns`: ignora las columnas nuevas.
  - Un cambio de tipo incompatible siempre falla.
- **Registro de corridas:** `ducto_meta.runs` guarda source/sink, inicio, fin, filas, estado y error. También se muestra en Evidence como página de salud del pipeline.
- **CLI `ducto`:**
  - `ducto validate`: valida todos los YAML.
  - `ducto run source <name>`, con opciones `--from`/`--to` para backfill.
  - `ducto run sink <name>`.
  - `ducto list`.
  - `ducto state show|reset <name>`.

  Airflow solo invoca esta CLI o su API Python. El motor se prueba y se usa sin Airflow.

### 6.3 Alcance fijo de conectores (anti-scope-creep)

| Tipo | Incluye | No incluye (v1) |
|---|---|---|
| `file` | CSV y JSON/JSONL desde S3/MinIO por patrón glob; delimitador, encoding, header; registro de archivos ya procesados (por clave + ETag) | Excel, XML, archivos comprimidos anidados, SFTP como fuente |
| `rest_api` | GET; auth `none`, `api_key` (header o query), `bearer`; paginación `page`, `offset` y `cursor` (incluye el header `Link`); `records_path` JSONPath; reintentos con backoff ante 429/5xx; rate limit simple | OAuth2 con refresh, GraphQL, POST de búsqueda, paginación por rango de fechas automática |
| sink `rest_api` | POST/PUT en lotes, mapeo de campos, reintentos, dead letter en `ducto_meta.dead_letter` | Transformaciones complejas en el mapeo, upsert con lectura previa |
| sink `file` | Escribe CSV o Parquet a un bucket/prefijo (S3/MinIO) particionado por fecha de corrida | SFTP (posible extensión futura) |

## 7. Caso de uso: energía + capa financiera

### 7.1 Fuentes

| Source | Tipo | Detalle | Qué ejercita |
|---|---|---|---|
| `energia_produccion_pozos` | `file` (CSV) | Dataset **"Producción de petróleo y gas por pozo (Capítulo IV)"** de la Secretaría de Energía (datos.gob.ar / datos.energia.gob.ar): un CSV por año con producción mensual de petróleo (m³), gas (miles de m³) y agua por pozo, con empresa, yacimiento, cuenca, provincia y tipo de recurso. Un **script auxiliar** (no es parte del framework) descarga los archivos y los deposita en `s3://landing-drop/energia/`, simulando la "llegada de archivos" | Archivos grandes (millones de filas), CSV con encoding y formato reales, **rectificaciones**: el año en curso se republica con meses corregidos |
| `bcra_cotizaciones` | `rest_api` | API pública **Estadísticas Cambiarias v1.0** del BCRA, sin token. Cotización USD (y otras) por rango de fechas | API real, incremental por fecha, paginación |
| `eia_precios` | `rest_api` | **API v2 de la EIA** (EE.UU.), clave gratuita: series diarias de Brent spot y Henry Hub | Auth por API key, paginación `offset`/`length` |
| `mock_*` | `rest_api` | **API simulada** propia dentro del repo (servicio liviano en Docker) que expone datos sintéticos con paginación `page` y `cursor`, y además actúa como receptor del sink | Cubre las paginaciones que no ofrecen las APIs reales; base de los tests de integración |

**Ventana histórica (decisión del autor):**
- Por defecto se carga la producción **desde 2018**, que cubre el despegue de Vaca Muerta y alcanza para curvas de declinación de no convencionales.
- La ventana es **configurable** en el YAML o en el script auxiliar. Cargar la historia completa (~2006 en adelante) queda como prueba opcional de volumen.
- Las cotizaciones y los precios se cargan para la misma ventana.

Las rutas y parámetros exactos de las APIs del BCRA y la EIA se **verifican contra su documentación en la fase correspondiente**. Lo que muestra el ejemplo YAML de la sección 6.1 es ilustrativo.

### 7.2 Modelo (silver → gold)

**Silver:**
- `produccion_pozo_mensual`: una fila por (pozo, año, mes), última versión publicada.
- `pozos`: atributos del pozo.
- `cotizaciones_diarias`.
- `precios_commodities_diarios`.

**Gold:**

- `dim_pozo`, `dim_empresa` (operadora), `dim_yacimiento` (con cuenca y provincia), `dim_fecha` (mensual).
- `fct_produccion_mensual`: petróleo (m³ y barriles), gas (miles de m³ y MMBtu), agua, por pozo y mes.
- `fct_valorizacion_mensual`: producción × precio de referencia promedio del mes (Brent para el petróleo, Henry Hub para el gas), en **USD**, y convertida a **ARS** con el **tipo de cambio mayorista oficial (Comunicación A 3500)**, promedio mensual (decisión del autor: es la referencia de las operaciones de comercio exterior como la venta de crudo). La ingesta del BCRA se limita a la serie y los campos necesarios para ese tipo de cambio.
- `mart_produccion_operadora`, `mart_produccion_cuenca`: agregados para el dashboard (convencional vs. no convencional, Vaca Muerta incluida).
- `mart_declinacion_pozos`: curva de producción por meses desde el inicio de producción de cada pozo.

**Supuestos explícitos**, que se documentan en dbt y en el dashboard:

- La valorización es **indicativa**: usa precios de referencia internacionales, no precios realizados ni regalías.
- Conversiones: 1 m³ = 6,2898 bbl. El factor de gas a MMBtu es un supuesto documentado.

**Calidad:**
- Tests dbt de unicidad, no-nulos y relaciones.
- Contratos dbt en los modelos gold.
- Tests de rango: producción ≥ 0 y tipo de cambio > 0.
- Test de frescura sobre bronze.

### 7.3 Egreso

| Sink | Origen | Destino | Disparo |
|---|---|---|---|
| `reporte_mensual_operadoras` | `mart_produccion_operadora` (último mes **con datos publicados**) | POST en lotes a la API simulada (hace de "sistema de un partner") | Cuando se actualiza el asset del modelo gold |
| `export_valorizacion_partner` | `fct_valorizacion_mensual` | Parquet a `s3://partner-exports/valorizacion/<fecha>/` | Cuando se actualiza el asset del modelo gold. Como los datos son mensuales, en la práctica es mensual |

Los dos sinks se disparan por Assets, nunca por cron, para que la regla sea una sola (criterio de diseño).

### 7.4 Dashboard (Evidence)

Páginas:

1. Producción por cuenca y operadora (serie temporal, convencional vs. no convencional).
2. Valorización en USD y ARS.
3. Declinación de pozos.
4. Salud del pipeline (`ducto_meta.runs`: últimas corridas, filas, fallas).

**Publicación** (decisión de diseño): GitHub Pages no tiene acceso a MinIO. Por eso un paso del pipeline **exporta un snapshot agregado de gold** (pocos MB, en DuckDB o Parquet) a la carpeta de datos de Evidence. Ese snapshot se versiona en el repo y el build de GitHub Actions publica el sitio estático.

La actualización es **manual** (criterio de diseño): un comando exporta el snapshot y el autor lo commitea. El pipeline nunca escribe en git ni guarda tokens de GitHub.

## 8. Orquestación

- **Proyecto Astro** dentro del repo (`orchestration/`, con `dags/`, `include/`, `Dockerfile` y `requirements.txt`). La imagen instala el paquete `ducto` y el proyecto dbt.
- **Generador de DAGs:**
  - Lee `pipelines/sources/*.yaml` y `pipelines/sinks/*.yaml` y crea un DAG por source y uno por sink.
  - Cada DAG de source publica un **Asset** (`bronze.<tabla>`).
  - Un DAG de transformación, con **Cosmos** (`DbtTaskGroup`), se dispara por esos Assets y publica Assets de gold.
  - Los sinks se disparan por los Assets de gold que declaran en `depends_on`.
- `max_active_runs=1` por source, para no pisar el estado incremental.
- Credenciales: Airflow pasa las variables de entorno; `ducto` resuelve `${secret:...}`. No se usan Connections de Airflow para los YAML, para que el motor siga siendo independiente del orquestador.

## 9. Estructura del repo (propuesta)

```
caudal-lakehouse/
├── ducto/                        # paquete Python del motor
│   ├── spec/                   # modelos Pydantic + export JSON Schema
│   ├── connectors/             # file, rest_api
│   ├── sinks/                  # rest_api, file
│   ├── io/                     # landing, escritor Iceberg (PyIceberg), lectura gold (DuckDB)
│   ├── state/                  # estado incremental, runs, dead letter
│   ├── secrets/                # interfaz de resolver + implementación env (aws en la fase nube)
│   └── cli.py
├── pipelines/
│   ├── connections/  sources/  sinks/
├── transform/                  # proyecto dbt `caudal_transform` (staging/silver → gold/marts)
├── orchestration/              # proyecto Astro (dags/, include/, Dockerfile, docker-compose.override.yml)
├── dashboard/                  # proyecto Evidence (+ snapshot de datos)
├── mock_api/                   # API simulada (paginación page/cursor + receptor de sinks)
├── scripts/                    # utilidades fuera del framework (p. ej. descargar CSV de energía a MinIO)
├── infra/                      # config local; terraform/ en la fase nube
├── tests/                      # unit + integración
├── docs/                       # diseño, plan, ADRs, guía "cómo agregar una fuente"
└── .github/workflows/          # CI + publicación de Evidence
```

## 10. Calidad, testing y CI

- **Unit tests** (pytest) del motor: spec, paginadores, estado, contratos y sinks, contra la API simulada o con respuestas grabadas.
- **Integración:** un `source` de punta a punta contra MinIO + Lakekeeper reales (en Docker), con verificación de filas en bronze y del estado.
- **CI en GitHub Actions** en cada PR:
  - `ruff` y tests unitarios.
  - `ducto validate` sobre todos los YAML.
  - `dbt build` contra un set de datos chico (fixtures). Usa un target `ci` de dbt que lee fixtures como tablas DuckDB locales, sin Iceberg, MinIO ni Lakekeeper. La lectura y escritura real a Iceberg se cubre en los tests de integración locales (criterio de diseño).
  - Test que detecta hosts, puertos o rutas locales embebidos en el código (ver objetivo 6).
- **Documentación:**
  - README con arranque en pocos comandos.
  - Guía "agregar una fuente en 5 minutos".
  - ADRs cortos para las decisiones de este documento.

## 11. Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| **Escritura Iceberg desde DuckDB/dbt inmadura** | Silver/gold no se pueden materializar como Iceberg | **Resuelto en la Fase 1: plan A.** dbt-duckdb lee bronze y escribe silver (tabla e incremental `merge` con rectificaciones) en Iceberg vía Lakekeeper, con una materialización propia `iceberg_table` en lugar de `table`. Ver [ADR-001](../../adr/0001-escritura-iceberg.md) |
| Alcance del motor propio | No llegar a gold | Alcance fijo (6.3) y el roadmap llega a gold antes de los sinks |
| APIs públicas cambian o se caen | Falla la ingesta | Reintentos; la API simulada cubre los tests; `lookback` incremental |
| Recursos de la máquina (Airflow + MinIO + Lakekeeper + DuckDB en WSL2) | Lentitud | Limitar la memoria de WSL; correr `ducto` sin Airflow durante el desarrollo |
| Integración de servicios extra con Astro CLI | Dos comandos para levantar | Verificación en la Fase 0; fallback a compose separado |

## 12. Roadmap por fases (resumen; el detalle va en el plan)

0. **Entorno:** WSL2 + Docker Desktop + `uv` + Astro CLI; MinIO + Lakekeeper arriba; verificación.
1. **Prueba de concepto Iceberg:** PyIceberg escribe bronze; dbt-duckdb lee y escribe silver/gold en Iceberg. Se decide plan A o B.
2. **Núcleo de ducto + conector `file`:** spec, CLI, landing, escritor bronze, estado, runs; ingesta de la producción por pozo.
3. **Conector `rest_api` + API simulada:** BCRA y EIA; tres paginaciones.
4. **dbt silver → gold:** modelo de la sección 7.2 con tests y contratos.
5. **Orquestación:** proyecto Astro, generador de DAGs, Cosmos, Assets.
6. **Sinks:** `rest_api` y `file`, dead letter.
7. **Evidence:** dashboard + snapshot + GitHub Pages.
8. **CI y documentación:** workflows, guías, ADRs.
9. **Extensión demo:** fuente de renovables (Open-Meteo) solo con YAML.
10. **Nube (futuro):** Terraform para S3 + Glue/S3 Tables + Secrets Manager; `astro deploy`.

## 13. Qué decidió el autor y qué queda al builder

**Decidido por el autor:**
- Motor propio (B).
- Dominio energía + capa financiera.
- Nube AWS.
- Evidence en GitHub Pages.
- Airflow vía Astro CLI con migración futura a Astro.
- Instalar Docker Desktop. Python solo vía `uv` dentro de WSL.
- "Preparado para AWS" en la v1 = perfiles de configuración + test anti-hardcoding; el código AWS va en la fase de nube.
- Ventana histórica desde 2018, configurable.
- Tipo de cambio mayorista A 3500 para la valorización en ARS.

**Propuesto por Claude como criterio de diseño** (corregible):
- Catálogo REST con Lakekeeper.
- Tablas de metadatos en Iceberg (`ducto_meta`).
- Estado actualizado después del commit.
- API simulada para cubrir paginaciones.
- Snapshot versionado para Evidence.
- Valorización indicativa con Brent y Henry Hub.
- Alcance fijo de conectores.
- Estructura del repo.
- Snapshot del dashboard actualizado a mano.
- Sinks disparados siempre por Assets.
- "Último mes" = último mes con datos publicados.
- CI de dbt sin Iceberg (target `ci` con fixtures).

**Queda al builder:**
- Forma exacta del esquema YAML (dentro de lo descripto).
- Versiones de librerías.
- Elección del framework de la API simulada.
- Nombres de columnas de silver.
- Diseño visual del dashboard.
- Particionado de las tablas Iceberg.
- Detalle de los ADRs.
