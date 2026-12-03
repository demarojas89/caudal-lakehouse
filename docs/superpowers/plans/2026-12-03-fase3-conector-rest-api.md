# Fase 3 — Conector `rest_api` + API simulada — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que una fuente REST se declare solo con YAML (auth, paginación `page`/`offset`/`cursor`/`Link`, `records_path`, reintentos, rate limit, incremental con `lookback`) y cargue a bronze en forma incremental; probado contra una API simulada propia y cargando el tipo de cambio A 3500 del BCRA y los precios de la EIA.

**Architecture:** Se suma el tipo `rest_api` en los dos puntos de extensión de la Fase 2: `CONNECTION_TYPES`/`SOURCE_TYPES` (`ducto/spec/models.py`) y el registro de conectores (`@register("rest_api")`). Un cliente HTTP (`httpx`) resuelve auth, reintentos y rate limit; los paginadores producen páginas JSON; cada página se guarda cruda en landing y sus registros (extraídos con JSONPath) van a bronze. Toda la corrida es **una** unidad (una transacción en bronze) y el estado (`watermark`) se guarda después del commit. La API simulada es un servicio FastAPI en el compose local.

**Tech Stack:** lo de la Fase 2 + `httpx`, `jsonpath-ng`; para la API simulada `fastapi` + `uvicorn` (grupo dev y su propia imagen Docker).

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 6.1, 6.2, 6.3 y 7.1). Base: Fase 2 (`docs/superpowers/plans/2026-12-02-fase2-nucleo-ducto-conector-file.md`, `docs/adr/notas-fase2.md`).

## Global Constraints

- Todas las de la Fase 2 (sin hosts/puertos/rutas en `ducto/`, secretos como `${secret:NOMBRE}`, versiones fijadas, TDD, tests de integración en namespaces propios).
- Alcance de `rest_api` (sección 6.3): GET; auth `none`, `api_key` (header o query) y `bearer`; paginación `page`, `offset` y `cursor` (incluye el header `Link`); `records_path` JSONPath; reintentos con backoff ante 429/5xx; rate limit simple. **No:** OAuth2, GraphQL, POST de búsqueda, paginación automática por rangos de fecha.
- Los valores de auth (`value`, `token`) **tienen que** ser un `${secret:NOMBRE}`: un literal es un error de validación (anti-objetivo "secretos dentro de los YAML").
- Puertos: la API simulada publica **8090** (8080 y 5432 son de Astro). Su URL sale de `MOCK_API_URL`.
- Bronze de `rest_api`: los registros se aplanan al primer nivel; los escalares se guardan como **texto** y los objetos o listas anidados como texto JSON (mismo criterio que los CSV en la Fase 2: bronze es el crudo, silver tipa). Columnas de metadata: `_ingested_at`, `_source`, `_batch_id`, `_request` (path + query de la primera página, sin secretos).
- Landing: cada página cruda como `s3://landing/<source>/<YYYY-MM-DD>/<batch_id>/page-<NNNN>.json`.

## Decisiones tomadas al escribir el plan (para revisar)

1. **Tipo de cambio:** el diseño nombra "Estadísticas Cambiarias v1.0" como ejemplo, pero la decisión del autor es el **mayorista Comunicación A 3500**. Esa serie está en la API **Principales Variables v4.0**, variable 5 (`/estadisticas/v4.0/monetarias/5?desde=&hasta=&limit=&offset=`; `limit` máximo 3000; 2.162 registros desde 2018; verificado el 2026-12-03). Estadísticas Cambiarias v1.0 devuelve otra cotización (812,20 contra 812,25 el 2024-01-05). Se usa v4.0, variable 5.
2. **EIA necesita una clave** (la API responde 403 sin `api_key`). El conector y los YAML se hacen y validan igual; la carga real de la EIA queda pendiente hasta que el usuario agregue `EIA_API_KEY` al `.env`.
3. **Una unidad por corrida** en `rest_api`: todas las páginas van en una transacción. El estado se calcula mientras se leen las páginas (el `ExtractUnit.state_after` es un dict que el conector completa al consumirse `batches`; el motor lo guarda después del commit, como hoy).

## Review Focus

1. **Una API que falla a mitad de la paginación** (5xx persistente en la página 3): no queda nada en bronze, el watermark no avanza, la corrida queda `failed` con el status y la URL sin secretos. → Task 6 (`test_falla_a_mitad_no_escribe_ni_avanza`).
2. **Re-ejecutar con `lookback`**: la ventana vuelve a pedir los últimos N días; bronze recibe duplicados (append) y silver deduplica después (Fase 4). El watermark nunca retrocede, tampoco con `--from` de un backfill. → Task 4 (`test_watermark_no_retrocede`) y Task 6 (`test_backfill_no_mueve_el_watermark_hacia_atras`).
3. **429 con `Retry-After`**: se respeta la espera y se reintenta; agotados los intentos, falla con un mensaje que nombra el status. → Task 2 (`test_429_respeta_retry_after`, `test_agota_reintentos`).
4. **El secreto nunca aparece** en landing, en `_request`, en el error de la corrida ni en los logs. → Task 2 (`test_url_redactada`) y Task 6 (`test_secreto_no_queda_en_bronze_ni_en_runs`).
5. **Respuesta sin registros o con `records_path` que no matchea**: la corrida termina `success` con 0 filas y no avanza el watermark. → Task 3 (`test_records_path_sin_match_da_cero`) y Task 6 (`test_sin_registros_no_avanza_watermark`).

---

### Task 1: Spec de `rest_api` (connection y source)

**Files:** Modify `ducto/spec/models.py`, `ducto/spec/loader.py`, `schemas/ducto.schema.json` (regenerado), `pyproject.toml` (`httpx`, `jsonpath-ng`). Test: `tests/unit/test_spec_rest.py`.

**Interfaces:**
- Produces:
  - `AuthNone(type: Literal["none"])`, `AuthApiKey(type: Literal["api_key"], in_: Literal["header", "query"]` (alias YAML `in`)`, name: str, value: str)`, `AuthBearer(type: Literal["bearer"], token: str)`; `Auth` = unión discriminada por `type`.
  - `RetryConfig(max_attempts: int = 5, backoff_s: float = 1.0, max_backoff_s: float = 60.0)`, `RateLimit(requests_per_second: float)`.
  - `RestConnection(kind: "connection", name, type: "rest_api", base_url: str, auth: Auth = AuthNone, headers: dict[str, str] = {}, retry: RetryConfig = RetryConfig(), rate_limit: RateLimit | None = None, timeout_s: float = 60)`.
  - `OffsetPagination(type: "offset", offset_param: str, limit_param: str, page_size: int)`, `PagePagination(type: "page", page_param: str, page_size_param: str | None = None, page_size: int, start_page: int = 1)`, `CursorPagination(type: "cursor", cursor_param: str | None = None, cursor_path: str | None = None, link_header: bool = False)` (exactamente uno: `cursor_path` + `cursor_param`, o `link_header: true`), `NoPagination(type: "none")`. `Pagination` = unión por `type`.
  - `Incremental(field: str, initial: date, lookback: str = "0d")` (`lookback` con patrón `^\d+d$`).
  - `RestRequest(path: str, params: dict[str, str] = {})`.
  - `RestSource(kind: "source", name, type: "rest_api", connection, request: RestRequest, pagination: Pagination = NoPagination, records_path: str, incremental: Incremental | None = None, primary_key: list[str] = [], schema_contract = "evolve", schedule: str | None = None, target: Target)`. `records_path` y `cursor_path` se validan compilándolos con `jsonpath-ng`.
  - `CONNECTION_TYPES["rest_api"] = RestConnection`, `SOURCE_TYPES["rest_api"] = RestSource`.
  - Loader: `source.type == "rest_api"` exige una conexión `rest_api`. Los valores `auth.value` / `auth.token` que no sean exactamente un `${secret:NOMBRE}` → problema `"auth: el secreto tiene que ser ${secret:NOMBRE}"`. Las plantillas en `request.params` solo admiten `{{ incremental.start }}`, `{{ incremental.end }}` y `{{ run.date }}`; otra → problema; usarlas sin `incremental` → problema.

- [ ] **Step 1: Tests que fallan** (mismo helper `escribir` que `test_spec.py`): `test_rest_minimo_valido`, `test_api_key_literal_es_error`, `test_bearer_con_secret_ok`, `test_cursor_exige_path_o_link`, `test_records_path_invalido`, `test_plantilla_desconocida`, `test_plantilla_sin_incremental`, `test_lookback_invalido` (`"7 dias"`), `test_source_rest_con_conexion_s3_es_error`, `test_json_schema_al_dia` (ya existe: sigue pasando tras regenerar).
- [ ] **Step 2:** `uv run pytest tests/unit/test_spec_rest.py -v` → FAIL.
- [ ] **Step 3:** Implementar; `uv add httpx==0.29.0 jsonpath-ng==1.17.0`; `uv run ducto schema`.
- [ ] **Step 4:** `uv run pytest tests/unit -v && uv run ducto validate` → PASS.
- [ ] **Step 5:** Commit `feat(ducto): spec de conexiones y sources rest_api`.

### Task 2: Cliente HTTP (auth, reintentos, rate limit)

**Files:** Create `ducto/io/http.py`. Test: `tests/unit/test_http.py` (con `httpx.MockTransport`).

**Interfaces:**
- Consumes: `RestConnection` (Task 1), `interpolate`/`get_resolver` (Fase 2).
- Produces: `HttpClient(conn: RestConnection, secrets: SecretResolver, *, transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic)` con `get(url_or_path: str, params: Mapping[str, str] | None = None) -> httpx.Response` y `redact(url: str) -> str`.
  - Auth: `api_key` en header o query, `bearer` como `Authorization: Bearer …`; el secreto se resuelve una vez al construir.
  - Reintenta ante 429, 5xx y errores de red (`httpx.TransportError`) hasta `max_attempts`, con backoff exponencial (`backoff_s * 2**(intento-1)`, tope `max_backoff_s`); con `Retry-After` (segundos) usa ese valor.
  - 4xx (salvo 429) → `SourceError` inmediato. Agotados los intentos → `SourceError("GET <url redactada>: HTTP 503 tras 5 intentos")`.
  - Rate limit: entre pedidos espera lo necesario para no superar `requests_per_second`.
  - `redact`: reemplaza el valor del secreto (query o donde aparezca) por `***`. Todos los mensajes de error usan la URL redactada.

- [ ] **Step 1: Tests que fallan:** `test_api_key_en_header`, `test_api_key_en_query`, `test_bearer`, `test_reintenta_5xx_y_luego_ok` (sleep falso registra `[1.0, 2.0]`), `test_429_respeta_retry_after` (sleep `[7.0]`), `test_agota_reintentos` (`SourceError` con `"503"` y `"5 intentos"`), `test_4xx_no_reintenta`, `test_error_de_red_reintenta`, `test_rate_limit_espera` (2 req/s, reloj falso → sleep ≈ 0.5), `test_url_redactada` (el secreto no está en `str(error)` ni en `redact(url)`).
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** → PASS + `ruff`.
- [ ] **Step 5:** Commit `feat(ducto): cliente HTTP con auth, reintentos y rate limit`.

### Task 3: Paginadores y extracción de registros

**Files:** Create `ducto/connectors/pagination.py`, `ducto/io/records.py`. Test: `tests/unit/test_pagination.py`, `tests/unit/test_records.py`.

**Interfaces:**
- Consumes: `HttpClient` (Task 2), modelos de paginación (Task 1).
- Produces:
  - `Page(number: int, url: str, body: bytes, records: list[dict])`.
  - `iter_pages(client: HttpClient, path: str, params: dict[str, str], pagination: Pagination, records_path: str) -> Iterator[Page]`. Reglas de corte: `offset`/`page` paran cuando una página trae menos de `page_size` registros (o cero); `cursor` para cuando `cursor_path` no da valor (o vacío); `link_header` sigue `rel="next"` hasta que no haya; `none` hace un solo pedido. Tope de seguridad: 10.000 páginas → `SourceError`.
  - `extract_records(body: bytes, records_path: str) -> list[dict]` (JSONPath; sin match → `[]`; un match que no es objeto → `SourceError`).
  - `records_to_batch(records: list[dict]) -> pa.RecordBatch`: columnas = unión de claves en orden de aparición; escalares → `str` (`True`→`"true"`, números con `repr` JSON), `None` → NULL, objetos/listas → `json.dumps(..., ensure_ascii=False, sort_keys=True)`; todas `pa.string()`.

- [ ] **Step 1: Tests que fallan:** `test_offset_pagina_hasta_pagina_corta` (3 páginas de 2,2,1 con page_size 2 → 5 registros y `offset` 0,2,4), `test_page_empieza_en_start_page`, `test_cursor_en_body`, `test_link_header`, `test_none_un_pedido`, `test_tope_de_paginas`, `test_records_path_sin_match_da_cero`, `test_records_path_anidado_bcra` (`$.results[0].detalle[*]`), `test_records_to_batch_texto_y_json` (anidados como JSON, `None` → NULL, `1617.5855` → `"1617.5855"`, tildes intactas), `test_records_to_batch_claves_distintas_entre_registros`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(ducto): paginación page/offset/cursor/Link y extracción con JSONPath`.

### Task 4: Ventana incremental y plantillas

**Files:** Create `ducto/connectors/incremental.py`. Test: `tests/unit/test_incremental.py`.

**Interfaces:**
- Produces:
  - `Window(start: date, end: date)`.
  - `compute_window(inc: Incremental, state: dict, run_date: date, from_: date | None = None, to: date | None = None) -> Window`: sin `from_`, `start = max(initial, watermark - lookback)` (sin watermark → `initial`); con `from_`/`to` (backfill), esos valores. `end = to or run_date`. `start > end` → `SpecError`.
  - `render_params(params: dict[str, str], window: Window | None, run_date: date) -> dict[str, str]`: reemplaza `{{ incremental.start }}`, `{{ incremental.end }}`, `{{ run.date }}` (ISO `YYYY-MM-DD`).
  - `advance_watermark(state: dict, values: Iterable[str | None]) -> dict`: `{"watermark": max(anterior, max(values))}` comparando como texto ISO; ignora `None`; sin valores devuelve el estado tal cual. **Nunca retrocede.**

- [ ] **Step 1: Tests que fallan:** `test_primera_corrida_usa_initial`, `test_aplica_lookback`, `test_lookback_no_baja_de_initial`, `test_backfill_from_to`, `test_start_mayor_que_end_falla`, `test_render_params`, `test_watermark_no_retrocede`, `test_watermark_ignora_nulos`, `test_watermark_sin_valores_no_cambia`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(ducto): ventana incremental con lookback y backfill`.

### Task 5: API simulada (`mock_api/`) en el compose local

**Files:** Create `mock_api/app.py`, `mock_api/requirements.txt` (fastapi y uvicorn fijados), `mock_api/Dockerfile` (imagen `python:3.12.x-slim` fijada); Modify `infra/local/docker-compose.yml` (servicio `mock-api`, puerto `8090:8000`), `.env.example` (`MOCK_API_URL=http://localhost:8090`, `MOCK_API_KEY=...`, `MOCK_API_TOKEN=...` de desarrollo), `pyproject.toml` (fastapi y uvicorn en el grupo dev). Test: `tests/unit/test_mock_api.py` (`fastapi.testclient.TestClient`).

**Interfaces:**
- Produces (datos sintéticos deterministas, 25 registros por endpoint, con fecha `YYYY-MM-DD` desde 2024-01-01 y texto con tildes):
  - `GET /v1/precios?offset=&limit=&desde=&hasta=` → `{"meta": {"total": N}, "data": [...]}` (paginación offset; filtra por fecha).
  - `GET /v1/pozos?page=&per_page=` → `{"items": [...]}` (paginación page, base 1).
  - `GET /v1/eventos?cursor=` → `{"data": [...], "next_cursor": "..." | null}`.
  - `GET /v1/lecturas` con header `Link: <…?page=2>; rel="next"`.
  - Auth: `/v1/precios` exige header `X-Api-Key` = `MOCK_API_KEY`; `/v1/pozos` exige `Authorization: Bearer <MOCK_API_TOKEN>`; los demás, sin auth. Sin credencial válida → 401.
  - `GET /v1/inestable?falla=N` → responde 503 las primeras N veces por valor de `falla` (contador en memoria) y después 200; `GET /v1/limitado` → 429 con `Retry-After: 1` una vez de cada dos.
  - `POST /v1/reset` reinicia los contadores (para los tests).
  - `GET /health`.
  - (El receptor de sinks llega en la Fase 6.)

- [ ] **Step 1: Tests que fallan** con `TestClient`: `test_precios_offset_y_total`, `test_precios_filtra_por_fecha`, `test_precios_sin_api_key_401`, `test_pozos_page_y_bearer`, `test_eventos_cursor_hasta_null`, `test_lecturas_link_header`, `test_inestable_falla_n_veces`, `test_limitado_429_retry_after`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar; agregar el servicio al compose y levantarlo: `docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build mock-api` y `curl -s localhost:8090/health` → `{"status":"ok"}`.
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(mock_api): API simulada con paginación page, offset, cursor y Link`.

### Task 6: Conector `rest_api`, landing por página y `--from/--to`

**Files:** Create `ducto/connectors/rest_api.py`; Modify `ducto/engine.py` (pasar la ventana de backfill), `ducto/cli.py` (`--from`, `--to` en `run source`), `ducto/connectors/base.py` (`RunContext.window_from`, `window_to: date | None`), `tests/integration/conftest.py` (fixture `rest_project`). Test: `tests/integration/test_rest_source.py`.

**Interfaces:**
- Consumes: Tasks 1–5; `RunContext`, `ExtractUnit`, `BronzeWriter`, `StateStore`, `run_source` (Fase 2).
- Produces:
  - `RestApiConnector` (`@register("rest_api")`): una sola `ExtractUnit` por corrida, con `origin = "<path>"`, `meta = {"_request": <path + query de la 1ª página, redactado>}`, `batches` = un lote por página (vacías salteadas) y `state_after` = dict que se completa con `advance_watermark` mientras se consumen los lotes. Cada página se guarda en landing **antes** de convertirse en lote.
  - `run_source(..., *, now=None, from_: date | None = None, to: date | None = None)`. `--from`/`--to` en un source sin `incremental` (o de tipo `file`) → `SpecError`.
  - Fixture `rest_project`: proyecto en `tmp_path` con conexiones a `${env:MOCK_API_URL}` y un source por paginación (`precios_test` offset + api_key + incremental `fecha`, `pozos_test` page + bearer, `eventos_test` cursor, `lecturas_test` Link, `inestable_test`).

- [ ] **Step 1: Tests que fallan** (integración, con el compose y `mock-api` arriba): `test_offset_con_api_key_carga_bronze` (25 filas, `_request` sin la clave, watermark = última fecha), `test_page_con_bearer`, `test_cursor`, `test_link_header`, `test_incremental_segunda_corrida_pide_desde_watermark_menos_lookback` (por las filas de la 2ª corrida), `test_backfill_no_mueve_el_watermark_hacia_atras`, `test_falla_a_mitad_no_escribe_ni_avanza` (`inestable_test` con `falla` > `max_attempts`), `test_reintento_transitorio_termina_bien`, `test_sin_registros_no_avanza_watermark`, `test_landing_guarda_cada_pagina`, `test_secreto_no_queda_en_bronze_ni_en_runs`, `test_cli_run_source_from_to`.
- [ ] **Step 2:** → FAIL. **Step 3:** implementar. **Step 4:** `uv run pytest -m integration -v && uv run pytest -v` → PASS.
- [ ] **Step 5:** Commit `feat(ducto): conector rest_api con landing por página y backfill`.

### Task 7: Fuentes reales BCRA (A 3500) y EIA

**Files:** Create `pipelines/connections/bcra.yaml`, `pipelines/connections/eia.yaml`, `pipelines/sources/bcra_tipo_cambio_a3500.yaml`, `pipelines/sources/eia_brent_spot.yaml`, `pipelines/sources/eia_henry_hub_spot.yaml`, `docs/adr/notas-fase3.md`; Modify `.env.example` (`EIA_API_KEY=` vacío), `docs/PLAN.md`, `CLAUDE.md`.

- BCRA: `base_url: https://api.bcra.gob.ar`, `path: /estadisticas/v4.0/monetarias/5`, `params: {desde: "{{ incremental.start }}", hasta: "{{ incremental.end }}"}`, `pagination: {type: offset, offset_param: offset, limit_param: limit, page_size: 3000}`, `records_path: "$.results[0].detalle[*]"`, `incremental: {field: fecha, initial: 2018-01-01, lookback: 7d}`, `primary_key: [fecha]`, `target: bronze.bcra__tipo_cambio_a3500`, `schedule: "0 9 * * 1-5"`.
- EIA: `base_url: https://api.eia.gov/v2`, auth `api_key` en query `api_key` = `${secret:EIA_API_KEY}`, `rate_limit: {requests_per_second: 4}`, `pagination: {type: offset, offset_param: offset, limit_param: length, page_size: 5000}`, `records_path: "$.response.data[*]"`, `incremental: {field: period, initial: 2018-01-01, lookback: 7d}`. Brent: `path: /petroleum/pri/spt/data/`, `params` con `frequency: daily`, `data[0]: value`, `facets[series][]: RBRTE`, `start`/`end`. Henry Hub: la ruta (`/natural-gas/pri/fut/data/` con serie `RNGWHHD`) **se verifica** con la clave contra `https://api.eia.gov/v2/natural-gas/pri/` antes de fijarla.

- [ ] **Step 1:** `uv run ducto validate` → `OK` con 3 conexiones y 4 sources.
- [ ] **Step 2: Carga real BCRA:** `ducto run source bcra_tipo_cambio_a3500` → ~2.162 filas; segunda corrida → solo la ventana de `lookback`; anotar tiempos.
- [ ] **Step 3: EIA:** si `EIA_API_KEY` está en `.env`, verificar rutas, cargar y anotar; si no, dejarlo pendiente en `notas-fase3.md` y en el resumen.
- [ ] **Step 4:** `notas-fase3.md` (versiones, decisiones, resultados), `docs/PLAN.md` fila 3, `CLAUDE.md`.
- [ ] **Step 5: Verificación final:** `uv run pytest -v && uv run pytest -m integration -v && uv run ruff check . && uv run ducto validate && uv run ducto schema --check`.
- [ ] **Step 6:** Commit `feat(pipelines): fuentes BCRA A 3500 y EIA` y `docs: cierre de la Fase 3`.
