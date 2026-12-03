# Notas de la Fase 3 — conector `rest_api` + API simulada

Registro de la Fase 3 ([plan](../superpowers/plans/2026-12-03-fase3-conector-rest-api.md)), ejecutada el 2026-12-03 de forma autónoma, con el usuario ausente. Las decisiones son de Claude y quedan para revisar.

## Versiones nuevas

| Librería / imagen | Versión | Para qué |
|---|---|---|
| httpx | 0.29.0 | Cliente HTTP del conector |
| jsonpath-ng | 1.17.0 | `records_path` y `cursor_path` |
| fastapi / uvicorn | 0.165.0 / 0.55.0 | API simulada (grupo dev y su imagen) |
| `python:3.12.16-slim` | — | Imagen de la API simulada (`caudal-mock-api:0.1.0`) |

## Cómo quedó

- **Conexión `rest_api`:** `base_url`, `auth` (`none`, `api_key` en header o query, `bearer`), `headers`, `retry` (backoff exponencial, respeta `Retry-After`), `rate_limit` y `timeout_s`. `base_url` y `headers` aceptan `${env:}`. Los valores de auth **solo** aceptan `${secret:NOMBRE}`: un literal es un error de `ducto validate`.
- **Source `rest_api`:**
  - `request.path` y `request.params`, con plantillas `{{ incremental.start }}`, `{{ incremental.end }}` y `{{ run.date }}`.
  - `pagination`: `none`, `offset`, `page`, y `cursor` (en el cuerpo con `cursor_path` + `cursor_param`, o con el header `Link` vía `link_header: true`).
  - `records_path` (JSONPath).
  - `incremental` (`field`, `initial`, `lookback` en días).
- **Corrida:** una unidad por corrida y una transacción en bronze. Cada página va cruda a `s3://landing/<source>/<fecha>/<run_id>/page-NNNN.json`. Los registros se aplanan al primer nivel: escalares como texto, anidados como JSON. `_request` guarda path + query (sin secretos). El watermark es el máximo del campo incremental y nunca retrocede.
- **Backfill:** `ducto run source <name> --from AAAA-MM-DD --to AAAA-MM-DD` (solo sources con `incremental`). No mueve el watermark hacia atrás.
- **API simulada** (`mock_api/`, servicio `mock-api` del compose en el puerto 8090): precios con offset y API key, pozos con page y bearer, eventos con cursor, lecturas con `Link`, un endpoint inestable (503 N veces) y uno limitado (429 con `Retry-After`).

## Decisiones tomadas durante la fase

1. **Tipo de cambio A 3500 desde Principales Variables v4.0, variable 5** (`/estadisticas/v4.0/monetarias/5`), no desde Estadísticas Cambiarias v1.0 como sugería el ejemplo del diseño. Es la serie mayorista Com. A 3500 que eligió el autor (Estadísticas Cambiarias da otra cotización: 812,20 contra 812,25 el 2024-01-05). `limit` máximo 3000.
2. **Bronze de REST como texto**, por el mismo criterio que los CSV: si no, una página donde todos los valores son enteros cambiaría el tipo de `valor` de double a int y rompería el contrato.
3. **Una transacción por corrida.** Si la API falla a mitad, no queda nada en bronze ni avanza el watermark. Landing sí conserva las páginas que llegaron.
4. **El cliente interpola `${env:}` en `base_url` y `headers`**, para que la API simulada (y cualquier API que cambie entre entornos) salga de una variable de entorno.
5. **`.env` local:** se agregaron `MOCK_API_URL`, `MOCK_API_KEY` y `MOCK_API_TOKEN` (valores de desarrollo) y `EIA_API_KEY` vacío, igual que en `.env.example`.

## Carga real (2026-12-03)

| Source | Resultado | Tiempo | Memoria pico |
|---|---|---|---|
| `bcra_tipo_cambio_a3500`, primera corrida | 2.162 filas (2018-01-02 a 2026-12-02), 1 página | 1,4 s | 0,2 GB |
| `bcra_tipo_cambio_a3500`, segunda corrida | 6 filas (ventana de `lookback` de 7 días) | 1,2 s | — |

Bronze queda con 2.168 filas y 2.162 fechas distintas: los duplicados del `lookback` se resuelven en silver (Fase 4, `primary_key: [fecha]`).

## Pendiente: EIA (necesita la clave)

La API de la EIA responde 403 sin `api_key`. Los sources `eia_brent_spot` (`/petroleum/pri/spt/data/`, serie RBRTE) y `eia_henry_hub_spot` (`/natural-gas/pri/fut/data/`, serie RNGWHHD) están declarados y validados, pero no se cargaron. Para cerrarlos:

1. Pedir la clave gratuita en https://www.eia.gov/opendata/register.php y ponerla en `.env` como `EIA_API_KEY=...`.
2. Verificar la ruta de Henry Hub: `curl "https://api.eia.gov/v2/natural-gas/pri/fut/?api_key=$EIA_API_KEY"` y buscar la serie `RNGWHHD`. Si está en otra ruta, corregir `request.path` en el YAML.
3. `uv run ducto run source eia_brent_spot` y `uv run ducto run source eia_henry_hub_spot`.
