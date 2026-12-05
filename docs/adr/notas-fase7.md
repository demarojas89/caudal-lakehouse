# Notas de la Fase 7 — dashboard Evidence

Registro de decisiones y resultados de la Fase 7 ([plan](../superpowers/plans/2026-12-03-fase7-evidence.md)). Se ejecutó de forma autónoma el 2026-12-03: las decisiones de abajo las tomó Claude y quedan para revisar.

## Cómo quedó

```bash
set -a && . ./.env && set +a
uv run python -m scripts.dashboard.snapshot      # snapshot agregado → dashboard/sources/caudal/data/*.parquet
cd dashboard && npm ci && npm run sources && npm run dev
```

- **`scripts/dashboard/snapshot.py`**: adjunta el catálogo con `ducto.io.gold.connect_lake` y escribe un Parquet por consulta de `CONSULTAS` (producción por cuenca y operadora, valorización por cuenca y operadora, precios mensuales, curvas de declinación por cohorte, últimas 500 corridas, dead letter por sink, metadatos del snapshot). Escritura atómica (directorio temporal y reemplazo solo si todo salió bien), tope de 50 000 filas por tabla.
- **`dashboard/`**: Evidence 40.1.8 con una fuente DuckDB en memoria (`sources/caudal/*.sql` → `read_parquet('sources/caudal/data/<tabla>.parquet')`) y cinco páginas: portada (supuestos, fecha del snapshot), producción, valorización (USD/ARS), declinación y salud del pipeline.
- **`.github/workflows/dashboard.yml`**: build y publicación en GitHub Pages con cada push a `main` que toque `dashboard/`.
- **Node 22.23.5** instalado sin sudo en `~/.local/opt` (enlaces en `~/.local/bin`, verificado con el SHA256 oficial).

## Cierre de lo pendiente de la EIA (Fases 3, 4 y 6)

`EIA_API_KEY` ya estaba en `.env`:

| Prueba | Resultado |
|---|---|
| Ruta de Henry Hub (`/natural-gas/pri/fut/`, serie `RNGWHHD`) | existe; el YAML no cambia |
| `ducto run source eia_brent_spot` / `eia_henry_hub_spot` | 2260 y 2235 filas a bronze |
| `dbt build` completo (sin `--exclude tag:eia+`) | PASS=57, WARN=3 (negativos de la fuente, ya conocidos), ERROR=0 |
| `fct_valorizacion_mensual` | 2018–2023, sin nulos; Brent promedio 2022 = 100,8 USD/bbl, HH 6,42 USD/MMBtu; entre 10.900 y 33.200 millones de USD por año |
| `ducto run sink export_valorizacion_partner` | `success`: `partner-exports/valorizacion/2026-12-03/export_valorizacion_partner.parquet`, 5894 filas de 2023-12; la segunda corrida queda `skipped` |

En `.env` se cambió `CAUDAL_DBT_EXCLUDE=tag:eia+` por `CAUDAL_DBT_EXCLUDE=` (vacío), para que Airflow construya también la valorización. El `.env.example` sigue con `tag:eia+`, que es lo correcto para quien no tiene la clave.

## Decisiones tomadas durante la fase

1. **Evidence clásico 40.1.8, no el CLI nuevo.** En agosto de 2026 la plantilla oficial pasó a "Evidence Studio" (CLI aparte; `npm run build/dev` quedan deprecados en la plantilla). El paquete open source sigue publicado (última versión 2026-02-06) y genera el sitio estático que pide la spec. Se partió de la plantilla en `4b13d42` (la última clásica) con su `package-lock.json` (`npm ci`) y se quitaron los conectores sin uso con `npm uninstall`; se mantienen los `overrides` de seguridad de la plantilla. *Costo si es incorrecto:* migrar las páginas (Markdown + SQL) a otra herramienta.
2. **Node 22 LTS ("Jod"), no 26**: Evidence pide `>=18` y su stack (SvelteKit 2) está más probado en 22.
3. **Snapshot en Parquet, no en un `.duckdb`**: el conector usa `@duckdb/node-api` 1.4.x y un archivo escrito con DuckDB 2.0.1 podría no abrirse. Las rutas de `read_parquet` se resuelven desde la raíz del proyecto Evidence (verificado).
4. **Snapshot como script (`scripts/dashboard/`), no como comando de `ducto`**: no es ingesta ni egreso declarativo (spec 6.3).
5. **Ninguna tabla del snapshot queda vacía**: Evidence no puede leer un Parquet de fuente sin filas (`build:strict` falla con "too small to be a Parquet file"). Una tabla vacía se escribe con una fila de nulos y las páginas la filtran. `dead_letter` lista todos los sinks que corrieron alguna vez, con 0 lotes si no tuvieron fallas.
6. **Curvas de declinación por cohorte** (año de inicio × tipo × mes desde el inicio, mediana de la producción relativa al pico, hasta 60 meses), solo con pozos que **aparecen por primera vez** (`dim_pozo.primer_mes`) después del primer mes de datos. Los que ya figuran en enero de 2018, produzcan o no, son pozos viejos: su "inicio" sería falso o una reactivación (censura por izquierda). La primera versión filtraba por el primer mes *con producción* y dejaba pasar reactivaciones (64 % de la cohorte 2018; hallazgo de la revisión): sin ellas, los convencionales del mes 0 bajan de 6418 a 3046. Con "Todas" las cohortes, la página promedia las medianas ponderando por los pozos con dato de cada producto (no es la mediana de todos los pozos). Vaca Muerta llega al pico en los meses 2–3 y queda en ~36 % al año.
7. **Tipos de recurso**: `Vaca Muerta` (no convencional en la formación), `No convencional (otras)` y `Convencional`, a partir de `es_vaca_muerta` y `es_no_convencional` de `dim_pozo`/`mart_produccion_cuenca`.
8. **"Último año completo"** = el último año con los 12 meses que no contiene el último mes publicado (que puede estar incompleto). Hoy es 2022.
9. **`basePath: /caudal-lakehouse`** fijo en `evidence.config.yaml`. El repo no tiene remote: el workflow está escrito y el build se verificó en local, pero **no se desplegó**.
10. **Salud del pipeline**: las últimas 500 corridas de `ducto_meta.runs`, sin filtrar nombres (aparecen corridas manuales de prueba de la Fase 6, como `prueba_cuenca`), y el dead letter resumido por sink, sin payloads.

## Revisión independiente

Subagente revisor sobre `94f319a..HEAD`: sin críticos; un importante (la censura de la declinación, decisión 6) y nueve menores, todos corregidos: cuencas nulas fuera del filtro y del gráfico, regla de "último año completo", `left join` con `dim_empresa` (igual que el mart), aviso de que la salud cubre las últimas 500 corridas, temporal del snapshot fuera de `data/` (y en `.gitignore`), permisos de Pages solo en el job `deploy`, `overrides` exactos (quedó solo `trim`, los demás eran de conectores quitados) y cubiertos por el test, ponderación por pozos con dato, y la moneda en los títulos de valorización.

## Mediciones

| Medición | Valor |
|---|---|
| Snapshot | 2 s, 9 tablas, 169 KiB (la más grande: `valorizacion_operadora`, 4064 filas) |
| `npm ci` | ~18 s, `node_modules` de 678 MB tras quitar conectores |
| `npm run build:strict` | ~36–42 s, **pico de 3,2 GB de RAM** (no correrlo junto con dbt o Airflow) |
| Sitio estático | 5 páginas, ~87 MB (incluye los motores de DuckDB-WASM) |

## Verificación

- `uv run pytest tests/scripts` (snapshot y coherencia fuente/páginas/snapshot sin Node) en verde.
- `npm run sources:strict` y `npm run build:strict` sin errores; el HTML prerenderizado muestra el último mes (12/2023), "Sin lotes en dead letter" y las series por tipo.
- **No verificado:** cómo se ve en un navegador (no hay navegador en esta sesión) y el despliegue real en GitHub Pages (falta el remote). *Actualización 2026-12-05:* desplegado en https://demarojas89.github.io/caudal-lakehouse/; ver [notas de portabilidad](notas-portabilidad.md#publicación-en-github).

## Pendiente

- Revisar el sitio en el navegador: `cd dashboard && npm run dev`.
- Crear el repo en GitHub, hacer push y activar Pages con "GitHub Actions". Si el repo no se llama `caudal-lakehouse`, cambiar `deployment.basePath`.
- Ver las sources de la EIA en Airflow (están pausadas desde la Fase 5): despausarlas y comprobar que `caudal_transform` publique `gold.fct_valorizacion_mensual` y dispare `ducto__sink__export_valorizacion_partner`.
