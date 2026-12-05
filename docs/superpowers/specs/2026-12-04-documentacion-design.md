# Documentación del proyecto para quien llega desde el portfolio: diseño

- **Fecha:** 2026-12-04
- **Estado:** aprobado por el autor (2026-12-05), con un cambio: el diagrama del README pasa a Mermaid (5.10)
- **Siguiente paso:** plan de implementación en `docs/superpowers/plans/`

## 1. Intención y por qué

El README sirve como entrada rápida, pero no alcanza para entender el proyecto sin leer el código. El autor quiere una documentación más detallada para **un data engineer junior o semi-senior que llega desde su portfolio**. Esa persona quiere entender dos cosas:

1. **Cómo funciona**: qué servicios hay y para qué sirve cada uno, por dónde pasa un dato y cómo quedaron las tablas.
2. **Qué decisiones clave se tomaron y por qué**, con las alternativas que se descartaron.

En segundo plano, la misma documentación tiene que permitirle **levantar y testear el proyecto** y **agregar una fuente o un destino**.

Hoy el "por qué" existe, pero está repartido en el diseño (372 líneas), 8 ADRs y 10 notas de fase. Esas notas son un registro cronológico: sirven como historia, no como explicación. No hay diagramas, salvo uno en texto plano en el README, y no hay guía para agregar un destino.

## 2. Objetivos, no-objetivos y anti-objetivos

**Objetivos**
- Un recorrido de lectura con orden claro. Leer las páginas de concepto (01 a 06) lleva en total unos 30 a 40 minutos.
- Diagramas Mermaid que GitHub dibuja solo: arquitectura, recorrido de un dato, capas, esquema estrella de gold y la cadena de orquestación.
- Una página de decisiones clave con el formato problema → alternativas → elección → costo, que enlaza al ADR o a la nota de fase de cada una.
- Guías prácticas: levantar y testear, agregar una fuente (la que ya existe, movida) y agregar un destino (nueva).

**No-objetivos**
- Un sitio aparte (MkDocs, dbt docs publicado, wiki). Si algún día hace falta, se arma sobre estas mismas páginas.
- Reescribir ni reabrir los ADR, las notas de fase o el diseño original: quedan como registro histórico y la documentación nueva enlaza a ellos.
- Traducir al inglés.
- Cambiar código del proyecto. La única excepción son los tests de documentación (sección 6).

**Anti-objetivos (sería un fracaso aunque esté escrito)**
- **Que mienta**: comandos que no existen, rutas viejas, números inventados o diagramas que no coinciden con el código.
- Que copie el README o los ADR en lugar de resumirlos y enlazarlos. Dos copias del mismo texto se desincronizan.
- Que un junior se pierda: términos sin explicar (Iceberg, catálogo, watermark, Asset, contrato, merge, dead letter, huella) o páginas que asumen que ya leyó el código.
- Páginas larguísimas: cada página de concepto se lee en 5 a 10 minutos.

## 3. Restricciones

- Todo en español, con el mismo registro que el resto del repo.
- Markdown en `docs/`, versionado con el código (opción A, elegida por el autor).
- Diagramas en bloques ` ```mermaid ` (GitHub los dibuja; VS Code, con la extensión de vista previa de Mermaid).
- Las afirmaciones se verifican contra el código, la configuración o las notas de fase. Las mediciones (filas, memoria, tiempos) se citan con su fecha y su fuente.
- Lo que ya hace cumplir `tests/unit/test_docs.py` (rutas citadas que existen, YAML de la guía válidos) se extiende a las páginas nuevas.

## 4. Enfoques considerados

| Enfoque | Por qué sí / por qué no |
|---|---|
| **1. Recorrido guiado: páginas numeradas, de lo general a lo particular, más las guías aparte** ✅ | **Elegido por el autor.** Es lo que necesita quien llega desde el portfolio: ver el conjunto primero, después el detalle y las decisiones |
| 2. Una página por componente (`ducto`, lakehouse, dbt, Airflow, dashboard) | Cómoda para quien va a tocar una pieza, pero copia la estructura del código y no muestra el conjunto |
| 3. Un solo `ARCHITECTURE.md` más las guías | Todo en un lugar, pero queda un documento de más de 600 líneas, difícil de recorrer, con las decisiones perdidas en el medio |

Dónde publicarla también se decidió con el autor: Markdown en `docs/` (A). Se descartaron MkDocs en GitHub Pages (una herramienta más, y Pages ya lo usa el dashboard) y la wiki de GitHub (no se versiona con el código).

## 5. Estructura y contenido

```
docs/
  README.md                    ← mapa: para quién es, en qué orden leer, cuánto lleva cada página
  01-panorama.md
  02-recorrido-de-un-dato.md
  03-lakehouse-medallion.md
  04-modelo-de-datos.md
  05-orquestacion.md
  06-decisiones-clave.md
  glosario.md
  guias/
    levantar-y-testear.md
    agregar-una-fuente.md      ← hoy docs/guia-agregar-una-fuente.md (git mv)
    agregar-un-destino.md      ← nueva
  adr/, superpowers/, PLAN.md  ← sin cambios (registro histórico)
```

Cada página de concepto termina con **"¿Por qué así?"**: dos o tres líneas que llevan a las decisiones de `06-decisiones-clave.md` relacionadas. Cada término del glosario se enlaza la primera vez que aparece en una página.

### 5.1 `docs/README.md`: el mapa
Para quién es, qué se va a llevar quien lo lea, una tabla con el orden de lectura (página, qué responde, minutos) y dónde está el registro histórico (diseño, ADR, notas, roadmap).

### 5.2 `01-panorama.md`
- El problema y el caso de uso en un párrafo: producción de petróleo y gas valorizada en USD y ARS, más renovables.
- Diagrama de arquitectura (`flowchart`): fuentes → `ducto` → landing/bronze → dbt → silver/gold → sinks y dashboard, con Airflow orquestando.
- **Tabla de servicios**: qué es, para qué se usa acá, dónde corre (contenedor y puerto), y su equivalente en AWS. Cubre MinIO, Lakekeeper (y su Postgres), la API simulada, Airflow con Astro CLI (sus contenedores), Cosmos, dbt-duckdb, DuckDB, PyIceberg, Evidence, GitHub Actions y GitHub Pages.
- Mapa del repo: qué carpeta mirar para cada cosa (resumido, enlaza al README).

### 5.3 `02-recorrido-de-un-dato.md`
Sigue **la producción de un pozo en un mes**, del CSV de la Secretaría de Energía al dashboard (decisión de Claude: es el dato central y pasa por todas las capas, incluidas las rectificaciones). En gold se cruza con el Brent, el Henry Hub y el tipo de cambio A 3500 del mismo mes.
- Un diagrama de secuencia (`sequenceDiagram`) del recorrido completo.
- En cada parada, cómo se ve **ese registro**: el archivo en landing, la fila en bronze (texto más columnas `_ingested_at`, `_batch_id`, `_file`…), silver (tipado, última versión por pozo y mes), `fct_produccion_mensual` y `fct_valorizacion_mensual` (barriles, MMBtu, USD y ARS), el mart y la página del dashboard.
- Los valores son **reales**, sacados del lakehouse local con `uv run python -m scripts.dev.consultar` (alcanza con el compose arriba, sin Airflow). El pozo elegido se nombra y la consulta usada queda en la página, para que se pueda repetir. El lakehouse se recargó el 2026-12-04 con la producción **desde 2020** (decisión del autor), las 5 fuentes y un `dbt build` sin Airflow. El snapshot del dashboard no se toca: si sus números difieren de los de la página, se aclara.
- Qué pasa cuando el año se republica con correcciones (ETag nuevo → recarga → silver se queda con la última versión).

### 5.4 `03-lakehouse-medallion.md`
- Qué es un lakehouse y qué es Iceberg (archivos Parquet + metadata + snapshots), qué hace el catálogo REST (Lakekeeper) y por qué hace falta.
- Las capas (landing, bronze, silver, gold y `ducto_meta`) en una tabla: qué guarda cada una, quién escribe, en qué modo y por qué. Diagrama (`flowchart`) de las capas con sus escritores.
- dbt + DuckDB sobre Iceberg: DuckDB como motor de un solo nodo, la materialización propia `iceberg_table` y por qué no sirve `table` ni `--full-refresh`, y los incrementales con `merge`.
- Calidad: tests de dbt, contratos en gold y el target `ci` con fixtures.

### 5.5 `04-modelo-de-datos.md`
- Por capa, una tabla de modelos: nombre, **granularidad** (una fila por…), clave y de dónde lee. Cubre las 5 tablas bronze, los 6 modelos silver y los 10 gold que existen hoy.
- Diagrama `erDiagram` del esquema estrella de gold (`fct_produccion_mensual` y `fct_valorizacion_mensual` con `dim_pozo`, `dim_empresa`, `dim_yacimiento` y `dim_fecha`), solo con claves y columnas principales.
- Los marts: para qué existe cada uno y quién lo consume (dashboard, sinks).
- Supuestos de negocio: conversiones (6,2898 bbl/m³; 36,6214 MMBtu por mil m³), valorización indicativa, A 3500 mensual y diciembre de 2023 incompleto.
- Las columnas no se listan una por una: se enlaza a `transform/models/*/*.yml`, que es la fuente.

### 5.6 `05-orquestacion.md`
- DAGs generados desde los YAML (un DAG por source y uno por sink) y por qué Airflow no importa `ducto`.
- La cadena por Assets en un diagrama (`flowchart` o `sequenceDiagram`): `bronze.*` → `caudal_transform` → `gold.*` → sinks. Qué pasa cuando no hay filas nuevas (`skipped`, sin evento) y cuando gold no cambió (huella).
- La imagen con su venv propio, `preparar.sh` y la copia en `include/caudal/`.
- Límites de memoria: una tarea dbt por vez, y por qué.

### 5.7 `06-decisiones-clave.md`
Unas 12 decisiones con el mismo formato (**problema, alternativas, elección, costo aceptado**, en 6 a 10 líneas cada una) y un enlace a su fuente:

| # | Decisión | Fuente |
|---|---|---|
| 1 | Motor propio `ducto` en lugar de dlt o Airbyte | ADR-002, diseño 4.1 |
| 2 | Iceberg con catálogo REST (Lakekeeper) | ADR-003 |
| 3 | DuckDB de un nodo, sin Spark ni Trino | diseño 3 |
| 4 | dbt-duckdb escribe Iceberg directo con `iceberg_table` | ADR-001 |
| 5 | Bronze guarda el crudo como texto; el tipado se hace en silver | notas de las fases 2 y 3 |
| 6 | Landing guarda el archivo o la respuesta original | diseño 5.1 |
| 7 | Estado, corridas y dead letter como tablas Iceberg (`ducto_meta`) | ADR-004 |
| 8 | DAGs generados y cadena por Assets; Airflow llama a `ducto` por CLI | ADR-005 |
| 9 | Sinks por Assets, con huella y entrega "al menos una vez" | ADR-006, notas de la fase 6 |
| 10 | Dashboard estático desde un snapshot manual | ADR-007 |
| 11 | CI sin infraestructura (dbt sobre fixtures) | ADR-008 |
| 12 | Configuración por perfiles, cero hosts en el código: lista para AWS | diseño 2, notas de la fase 10 |

Abre con una tabla resumen y cierra con "qué haría distinto con más escala" (Spark o Trino, compactación de Iceberg, deploy a la nube). Esa parte sale de los riesgos del diseño y las notas de la fase 10; no se inventa.

### 5.8 `glosario.md`
Entre 15 y 25 términos, una o dos líneas cada uno y con el uso concreto en el proyecto. Por ejemplo: lakehouse, medallion, Iceberg, snapshot, catálogo REST, PyIceberg, landing, watermark o estado incremental, ETag, contrato, merge o upsert, materialización, Asset, Cosmos, sink, dead letter, huella, at-least-once, perfil.

### 5.9 Guías
- **`levantar-y-testear.md`**: requisitos, primer arranque explicado (qué hace cada paso de `levantar.sh` y cómo saber que salió bien), cómo explorar los datos (consola SQL, Harlequin, UI de DuckDB), los tres niveles de tests (unitarios, integración y DAGs) más la CI, y problemas comunes que ya aparecieron en las notas: `caudal-minio` sin resolver, memoria de WSL, falta de clave de la EIA y Airflow con una copia vieja de `include/`. No copia la lista de comandos del README: la explica y enlaza.
- **`agregar-una-fuente.md`**: la guía actual, movida con `git mv`. Se actualizan los enlaces que la citan: README, `CLAUDE.md` y `tests/unit/test_docs.py`. Los planes y notas viejos quedan como están, porque son históricos.
- **`agregar-un-destino.md`** (nueva, con el mismo estilo que la de fuentes): un sink `file` de ejemplo sobre un mart existente, con su conexión, `ducto validate`, `ducto run sink`, cómo se ve en `ducto_meta.runs` (incluido `skipped`), cómo se dispara en Airflow y cómo limpiar el ejemplo. Se sigue de verdad antes de darla por buena, como se hizo con la de fuentes en la fase 8. Para el paso de Airflow se levanta solo Airflow, se dispara a mano el DAG del sink (sin `caudal_transform` ni dbt) y se baja Airflow enseguida (decisión de Claude, por la memoria de WSL).

### 5.10 README
Sin reescribirlo. La sección "Documentación" pasa a empezar por `docs/README.md` y se actualiza la ruta de la guía de fuentes.

**El diagrama de texto plano se reemplaza por uno Mermaid** (decisión del autor, 2026-12-05): en GitHub se veía cortado, con barra de desplazamiento y flechas desalineadas. Muestra lo mismo: las cuatro fuentes, `ducto`, las capas del lakehouse, los sinks, el snapshot y la cadena de Airflow. Fuera de GitHub se lee como texto; el costo es aceptable porque la entrada principal al repo es GitHub.

## 6. Calidad y verificación

- **`tests/unit/test_docs.py` se extiende** (primero el test):
  - Las rutas citadas existen en **todas** las páginas de `docs/` nuevas (`docs/*.md` y `docs/guias/*.md`), además del README.
  - Los enlaces Markdown relativos (`[texto](ruta)`) apuntan a archivos existentes.
  - Los bloques YAML de **las dos guías** son válidos con `load_project`.
  - El README cita `docs/README.md` y la guía en su ruta nueva.
- **Mermaid:** cada diagrama se dibuja sin error con `@mermaid-js/mermaid-cli` vía `npx`, solo para verificar. No se agrega como dependencia del repo. El autor ya instaló en WSL las librerías que necesita su Chrome sin interfaz.
- **Datos reales:** los valores de `02` y `04` salen de consultas al lakehouse local, que se dejan escritas en la página.
- **Lectura en frío:** al final, un subagente revisor lee la documentación como un junior que no vio el código. Reporta términos sin explicar, saltos de lógica y afirmaciones que no coinciden con el código.

## 7. Qué decidió el autor y qué queda al builder

**Decidió el autor:** el público (data engineer junior o semi-senior que llega desde el portfolio y quiere entender el funcionamiento y las decisiones), Markdown en `docs/` y el recorrido guiado (enfoque 1).

**Decisiones de Claude (a revisar):** el registro que se sigue en `02` (producción de un pozo y un mes), sumar un glosario, la lista de 12 decisiones, mover la guía de fuentes a `docs/guias/` y que la guía de destinos use un sink `file`. El autor las aprobó con el diseño.

**Queda al builder:** el pozo concreto de `02` (uno de Vaca Muerta con producción desde 2020), la redacción, el tipo de diagrama Mermaid de cada caso y el orden interno de cada página.
