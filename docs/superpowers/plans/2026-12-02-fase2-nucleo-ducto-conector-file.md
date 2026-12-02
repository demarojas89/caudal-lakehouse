# Fase 2 — Núcleo `ducto` + conector `file` — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que la producción por pozo (CSV anuales desde 2018) llegue de `s3://landing-drop/energia/` a `bronze.energia__produccion_pozos` declarándola en YAML y corriendo `ducto run source energia_produccion_pozos`, con landing, estado incremental, registro de corridas y contratos de esquema; y que re-ejecutar o republicar un año no duplique en silver.

**Architecture:** Paquete Python `ducto` con capas chicas: `secrets` (resolver + interpolación de `${env:}`/`${secret:}`), `config` (perfiles `local`/`aws`), `spec` (modelos Pydantic, carga y validación cruzada de `pipelines/`, JSON Schema), `io` (lectores Arrow en streaming, contratos de esquema, almacenamiento S3 con s3fs, landing, escritor bronze con PyIceberg), `state` (tablas `ducto_meta.state` y `ducto_meta.runs`), `connectors` (registro + conector `file`), `engine` (orquesta una corrida) y `cli` (Typer). Un proyecto dbt mínimo en `transform/` materializa `silver.produccion_pozo_mensual` con el plan A del ADR-001.

**Tech Stack:** Python 3.12 vía `uv`, Pydantic v2, PyYAML, Typer, PyIceberg 0.12.0, pyarrow, s3fs, dbt-core 1.12.8 + dbt-duckdb 1.11.1, DuckDB 2.0.1, pytest, ruff. Infra local de la Fase 0 (Silo/MinIO + Lakekeeper).

**Spec:** `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md` (secciones 5.1, 6.1, 6.2, 6.3, 7.1, 9 y 10). Decisiones previas: `docs/adr/0001-escritura-iceberg.md`. Roadmap: `docs/PLAN.md` (fila 2).

## Global Constraints

- Todo corre dentro de WSL2 Ubuntu, en `~/projects/caudal-lakehouse`. Python solo vía `uv` (3.12).
- **Nada de hosts, puertos, buckets ni rutas locales en el código de `ducto/`.** Todo sale de los perfiles (`profiles/local.yaml`, `profiles/aws.yaml`) o de `pipelines/`. El test anti-hardcoding (Task 1) lo verifica.
- Los secretos se referencian como `${secret:NOMBRE}`; los valores de entorno no secretos de los perfiles, como `${env:NOMBRE}`. Cero secretos en el repo.
- Endpoint S3 único: `http://caudal-minio:9000`, vía `S3_ENDPOINT` (ADR-001). Catálogo vía `ICEBERG_CATALOG_URI` e `ICEBERG_WAREHOUSE`.
- Buckets: `landing`, `landing-drop`, `warehouse`, `partner-exports`. Namespaces: `bronze`, `silver`, `gold`, `ducto_meta`.
- Landing: `s3://landing/<source>/<YYYY-MM-DD>/<batch_id>/<archivo>`.
- Columnas de metadata de bronze: `_ingested_at` (timestamp UTC, µs), `_source`, `_batch_id`, `_file`.
- Bronze es **append**. El estado se guarda **solo después** del commit en bronze.
- Contratos: `evolve` (agrega columnas), `freeze` (falla si cambia el esquema), `discard_new_columns` (ignora las nuevas). Un cambio de tipo incompatible **siempre** falla.
- Alcance del conector `file` (sección 6.3): CSV y JSON/JSONL desde S3/MinIO por glob; delimitador, encoding, header; registro de archivos procesados por clave + ETag. **No** Excel, XML, comprimidos ni SFTP.
- dbt sobre Iceberg: `materialized='iceberg_table'` para tablas; incrementales con `incremental_strategy='merge'`. Nunca `table`.
- Versiones fijadas con `==`, nunca `latest`. Las librerías nuevas (pydantic, pyyaml, typer) se fijan a la última estable y se anotan en `docs/adr/notas-fase2.md`.
- TDD y un commit por task (o más chicos). Mensajes de commit en español, con el prefijo convencional (`feat:`, `test:`, `docs:`, `chore:`).
- Los tests de integración van marcados `@pytest.mark.integration` y trabajan en **namespaces y prefijos propios** (`test_<hex8>`), que borran al terminar: nunca tocan `bronze.energia__produccion_pozos`, `silver.*` ni `ducto_meta.*` reales.

## Review Focus

1. **Un mismo año republicado** (otro ETag) se vuelve a cargar entero en bronze y silver queda con una fila por (pozo, año, mes) con el valor nuevo. → Task 9 (`test_republicacion_rectifica_sin_duplicar`).
2. **Corte entre el commit de bronze y el guardado del estado** (simulado con `state reset`): la siguiente corrida recarga, bronze duplica y silver no. → Task 9 (`test_estado_perdido_duplica_bronze_pero_no_silver`).
3. **Años con columnas distintas** (el CSV agrega o quita columnas entre años): con `evolve` bronze suma columnas y las filas viejas quedan en NULL; con `freeze` la corrida falla sin escribir. → Task 5 y Task 6 (`test_evolve_agrega_columna_en_iceberg`, `test_freeze_falla_sin_escribir`).
4. **Servicios caídos o variable de entorno faltante:** `ducto run` sale con código 1 y un mensaje de una línea que nombra el servicio o la variable, sin stack trace. → Task 2 (`test_variable_faltante_nombra_la_variable`) y Task 8 (`test_cli_falla_claro_sin_catalogo`).
5. **Archivo de un año entero (~1M filas, 290 MB):** se lee en lotes, no entero en memoria; un archivo malformado falla esa unidad sin avanzar el estado. → Task 4 (`test_csv_en_lotes`), Task 8 (`test_archivo_malformado_falla_y_no_avanza_estado`) y la medición de la Task 10.

---

## Estructura de archivos

```
ducto/
  __init__.py            # __version__
  errors.py              # DuctoError y subclases
  cli.py                 # Typer: validate, list, schema, run source, state show|reset
  engine.py              # run_source
  secrets/resolver.py    # SecretResolver, EnvSecretResolver, get_resolver
  secrets/interpolate.py # interpolate, check_placeholders
  config/profile.py      # Profile, parse_profile, load_profile
  spec/models.py         # S3Connection, FileSource, CsvOptions, Target
  spec/loader.py         # Project, load_project
  spec/jsonschema.py     # build_json_schema
  io/readers.py          # read_batches (CSV/JSON/JSONL en streaming)
  io/contract.py         # normalize_schema, reconcile, apply_plan
  io/catalog.py          # load_catalog(profile)
  io/storage.py          # ObjectStore (s3fs)
  io/landing.py          # landing_key
  io/bronze.py           # BronzeWriter
  state/store.py         # StateStore (ducto_meta.state)
  state/runs.py          # RunRecord, RunLog (ducto_meta.runs), new_run_id
  connectors/__init__.py # registro: register, get_connector
  connectors/base.py     # ExtractUnit, RunContext, SourceConnector
  connectors/file.py     # FileConnector
profiles/local.yaml, profiles/aws.yaml
pipelines/connections/energia_drop.yaml
pipelines/sources/energia_produccion_pozos.yaml
schemas/ducto.schema.json
transform/               # proyecto dbt caudal_transform (silver mínimo)
scripts/energia/descargar_produccion.py, scripts/energia/fuentes.yaml
tests/unit/..., tests/integration/..., tests/scripts/...
```

`poc/` y `tests/poc/` no se tocan.

---

### Task 1: Paquete `ducto`, CLI vacía y test anti-hardcoding

**Files:**
- Modify: `pyproject.toml` (paquete instalable, script `ducto`, dependencias nuevas, `pythonpath = ["."]` en pytest)
- Create: `ducto/__init__.py`, `ducto/errors.py`, `ducto/cli.py`
- Create: `tests/unit/__init__.py`, `tests/unit/test_cli.py`, `tests/unit/test_sin_hardcoding.py`, `tests/unit/hardcoding.py`

**Interfaces:**
- Produces:
  - `ducto.__version__: str` (`"0.1.0"`).
  - `ducto.errors`: `DuctoError(Exception)`; subclases `ConfigError`, `SpecError` (con atributo `problems: list[str]`, y `str()` = los problemas, uno por línea), `SchemaContractError`, `SourceError`.
  - `ducto.cli.app: typer.Typer`. Toda excepción `DuctoError` que llegue a la CLI se imprime como `error: <mensaje>` en stderr y sale con código 1; con `DUCTO_DEBUG=1` se re-lanza (stack trace completo).
  - `tests/unit/hardcoding.py`: `find_hardcoding(source: str, filename: str) -> list[str]`, que devuelve una línea `archivo:línea: <literal>` por cada literal de string sospechoso.

- [ ] **Step 1: Agregar dependencias y empaquetar.** `uv add pydantic==<última> pyyaml==<última> typer==<última> s3fs==<versión ya bloqueada en uv.lock>`. En `pyproject.toml`: `[project.scripts] ducto = "ducto.cli:app"`, un build backend (`uv_build` o `hatchling`) que empaquete **solo** `ducto/`, `[tool.uv] package = true`, y en `[tool.pytest.ini_options]` `pythonpath = ["."]`. Verificar: `uv sync && uv run ducto --help` imprime la ayuda.

- [ ] **Step 2: Escribir los tests que fallan**

```python
# tests/unit/test_sin_hardcoding.py
from pathlib import Path
import pytest
from tests.unit.hardcoding import find_hardcoding

DUCTO = Path(__file__).resolve().parents[2] / "ducto"

@pytest.mark.parametrize("literal", [
    '"http://localhost:8181/catalog"', '"caudal-minio"', '"127.0.0.1"',
    '"minio:9000"', '"s3://landing/x"', '"landing-drop"', '"partner-exports"',
    '"/home/david/x"', '"/mnt/c/x"',
])
def test_detecta_literales_prohibidos(literal):
    assert find_hardcoding(f"x = {literal}\n", "f.py")

def test_ignora_texto_normal():
    assert find_hardcoding('x = "bronze"\ny = "error: falta {var}"\n', "f.py") == []

def test_ducto_no_tiene_hosts_puertos_buckets_ni_rutas():
    problemas = [p for f in DUCTO.rglob("*.py")
                 for p in find_hardcoding(f.read_text(encoding="utf-8"), str(f))]
    assert problemas == []
```

```python
# tests/unit/test_cli.py
from typer.testing import CliRunner
from ducto import __version__
from ducto.cli import app

def test_version():
    r = CliRunner().invoke(app, ["--version"])
    assert r.exit_code == 0 and __version__ in r.stdout
```

- [ ] **Step 3: Correr y ver que fallan.** `uv run pytest tests/unit -v` → FAIL (`ModuleNotFoundError: tests.unit.hardcoding` / sin `--version`).

- [ ] **Step 4: Implementar.** `find_hardcoding` recorre los `ast.Constant` de tipo `str` y marca los que coinciden con: `localhost`, `127.0.0.1`, `caudal-minio`, un `host:puerto` (`[a-z0-9.-]+:\d{2,5}\b`), `s3://`, los nombres de bucket `landing-drop` y `partner-exports`, y rutas que empiezan con `/home/`, `/mnt/`, `/tmp/` o `C:\`. Los nombres de bucket `landing` y `warehouse` solos **no** se marcan (son palabras comunes); quedan cubiertos porque los buckets solo aparecen en perfiles y YAML. `ducto/cli.py`: `app` con callback que acepta `--version`.

- [ ] **Step 5: Correr y ver que pasan.** `uv run pytest tests/unit -v && uv run ruff check .` → PASS, sin errores.

- [ ] **Step 6: Commit.** `git add pyproject.toml uv.lock ducto tests/unit && git commit -m "feat(ducto): paquete, CLI vacía y test anti-hardcoding"`

---

### Task 2: Secretos, interpolación y perfiles `local` / `aws`

**Files:**
- Create: `ducto/secrets/__init__.py`, `ducto/secrets/resolver.py`, `ducto/secrets/interpolate.py`, `ducto/config/__init__.py`, `ducto/config/profile.py`
- Create: `profiles/local.yaml`, `profiles/aws.yaml`
- Test: `tests/unit/test_secrets.py`, `tests/unit/test_profile.py`

**Interfaces:**
- Consumes: `ducto.errors.ConfigError` (Task 1).
- Produces:
  - `SecretResolver` (Protocol): `get(name: str) -> str`.
  - `EnvSecretResolver(environ: Mapping[str, str] | None = None)` (por defecto `os.environ`).
  - `get_resolver(provider: str, environ: Mapping[str, str] | None = None) -> SecretResolver`: `"env"` → `EnvSecretResolver`; `"aws_secrets_manager"` → `ConfigError("el proveedor de secretos aws_secrets_manager se implementa en la fase de nube")`; otro → `ConfigError`.
  - `PLACEHOLDER = re.compile(r"\$\{(env|secret):([A-Z][A-Z0-9_]*)\}")`.
  - `interpolate(value: str, *, secrets: SecretResolver, environ: Mapping[str, str]) -> str`. Variable faltante o vacía → `ConfigError` con el texto `falta la variable de entorno NOMBRE` o `falta el secreto NOMBRE`.
  - `check_placeholders(value: str) -> list[str]`: un problema por cada `${...}` que no cumple `PLACEHOLDER`.
  - Modelos Pydantic (`extra="forbid"`): `StorageConfig(endpoint: str | None = None, region: str, access_key: str | None = None, secret_key: str | None = None, path_style: bool = False, landing_bucket: str)` (access_key y secret_key van los dos o ninguno), `CatalogConfig(uri: str, warehouse: str, meta_namespace: str = "ducto_meta", auth: Literal["none", "sigv4"] = "none")`, `SecretsConfig(provider: Literal["env", "aws_secrets_manager"])`, `Profile(name: str, secrets: SecretsConfig, storage: StorageConfig, catalog: CatalogConfig)`.
  - `parse_profile(path: Path) -> Profile`: valida el YAML sin resolver placeholders.
  - `load_profile(project_dir: Path, name: str | None = None, environ: Mapping[str, str] | None = None) -> Profile`: nombre = `name` o `DUCTO_PROFILE` o `"local"`; archivo `<project_dir>/profiles/<nombre>.yaml`; resuelve todos los strings. Perfil inexistente → `ConfigError` que lista los disponibles.

Contenido de los perfiles:

```yaml
# profiles/local.yaml
name: local
secrets: { provider: env }
storage:
  endpoint: ${env:S3_ENDPOINT}
  region: ${env:S3_REGION}
  access_key: ${secret:S3_ACCESS_KEY}
  secret_key: ${secret:S3_SECRET_KEY}
  path_style: true
  landing_bucket: landing
catalog:
  uri: ${env:ICEBERG_CATALOG_URI}
  warehouse: ${env:ICEBERG_WAREHOUSE}
  meta_namespace: ducto_meta
```

```yaml
# profiles/aws.yaml — se valida en la v1; se ejecuta en la fase de nube
name: aws
secrets: { provider: aws_secrets_manager }
storage:
  region: ${env:AWS_REGION}
  landing_bucket: ${env:DUCTO_LANDING_BUCKET}
catalog:
  uri: ${env:ICEBERG_CATALOG_URI}
  warehouse: ${env:ICEBERG_WAREHOUSE}
  auth: sigv4
```

- [ ] **Step 1: Escribir los tests que fallan**

```python
# tests/unit/test_secrets.py
ENV = {"S3_ENDPOINT": "http://h:1", "S3_SECRET_KEY": "s3cr3t"}
def test_interpola_env_y_secret():
    r = EnvSecretResolver(ENV)
    assert interpolate("${env:S3_ENDPOINT}/x", secrets=r, environ=ENV) == "http://h:1/x"
    assert interpolate("${secret:S3_SECRET_KEY}", secrets=r, environ=ENV) == "s3cr3t"
def test_variable_faltante_nombra_la_variable():
    with pytest.raises(ConfigError, match="S3_REGION"):
        interpolate("${env:S3_REGION}", secrets=EnvSecretResolver({}), environ={})
def test_placeholder_mal_formado():
    assert check_placeholders("${secreto:X}") and check_placeholders("${env:x}")
    assert check_placeholders("${secret:API_KEY}") == []
def test_proveedor_aws_falla_claro():
    with pytest.raises(ConfigError, match="fase de nube"):
        get_resolver("aws_secrets_manager")
```

```python
# tests/unit/test_profile.py  (REPO = raíz del repo)
LOCAL_ENV = {"S3_ENDPOINT": "http://h:9000", "S3_REGION": "r", "S3_ACCESS_KEY": "a",
             "S3_SECRET_KEY": "s", "ICEBERG_CATALOG_URI": "http://c/catalog", "ICEBERG_WAREHOUSE": "lake"}
def test_load_profile_local_resuelve_desde_entorno():
    p = load_profile(REPO, "local", environ=LOCAL_ENV)
    assert p.storage.endpoint == "http://h:9000" and p.storage.access_key == "a"
    assert p.catalog.meta_namespace == "ducto_meta" and p.storage.landing_bucket == "landing"
def test_perfil_por_defecto_sale_de_DUCTO_PROFILE():
    assert load_profile(REPO, environ={**LOCAL_ENV, "DUCTO_PROFILE": "local"}).name == "local"
def test_profile_aws_valida_sin_resolver():
    p = parse_profile(REPO / "profiles" / "aws.yaml")
    assert p.catalog.auth == "sigv4" and p.storage.endpoint is None
def test_load_profile_aws_falla_claro():
    with pytest.raises(ConfigError, match="fase de nube"):
        load_profile(REPO, "aws", environ={"AWS_REGION": "x"})
def test_perfil_inexistente_lista_los_disponibles():
    with pytest.raises(ConfigError, match="aws.*local|local.*aws"):
        load_profile(REPO, "prod", environ=LOCAL_ENV)
def test_access_key_sin_secret_key_es_invalido(tmp_path): ...  # YAML con solo access_key → ConfigError
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_secrets.py tests/unit/test_profile.py -v` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implementar** los módulos y los dos perfiles con las firmas de arriba. Los `ValidationError` de Pydantic se convierten en `ConfigError` con el nombre del archivo.
- [ ] **Step 4: Correr y ver que pasan.** Mismo comando, más `uv run pytest tests/unit -v` → PASS (incluye el anti-hardcoding).
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): secretos, interpolación y perfiles local/aws"`

---

### Task 3: Spec Pydantic, carga de `pipelines/`, JSON Schema y `ducto validate|list|schema`

**Files:**
- Create: `ducto/spec/__init__.py`, `ducto/spec/models.py`, `ducto/spec/loader.py`, `ducto/spec/jsonschema.py`
- Create: `pipelines/connections/energia_drop.yaml`, `pipelines/sources/energia_produccion_pozos.yaml`, `schemas/ducto.schema.json` (generado)
- Modify: `ducto/cli.py`
- Test: `tests/unit/test_spec.py`, `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `check_placeholders` (Task 2), `SpecError` (Task 1).
- Produces:
  - `Name = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]`.
  - `S3Connection(kind: Literal["connection"], name: Name, type: Literal["s3"], bucket: str, prefix: str = "")`. `Connection = Annotated[S3Connection, Field(discriminator="type")]` (la Fase 3 agrega `rest_api` a la unión).
  - `CsvOptions(delimiter: str = ",", encoding: str = "utf-8", header: bool = True, column_names: list[str] | None = None, quote_char: str = '"')`: `delimiter` y `quote_char` de un carácter; `header: false` exige `column_names`.
  - `Target(table: str)` con patrón `^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$`; propiedades `namespace` y `name`.
  - `FileSource(kind: Literal["source"], name: Name, type: Literal["file"], connection: Name, pattern: str, format: Literal["csv", "json", "jsonl"], csv: CsvOptions = CsvOptions(), primary_key: list[str] = [], schema_contract: Literal["evolve", "freeze", "discard_new_columns"] = "evolve", schedule: str | None = None, target: Target)`. `Source = Annotated[FileSource, Field(discriminator="type")]`.
  - Todos los modelos con `extra="forbid"`.
  - `Project(root: Path, connections: dict[str, Connection], sources: dict[str, Source])` (dataclass).
  - `load_project(project_dir: Path) -> Project`: lee `pipelines/connections/*.yaml` y `pipelines/sources/*.yaml`. Junta **todos** los problemas y lanza un solo `SpecError`; cada problema con el formato `<ruta relativa>: <campo>: <mensaje>`. Chequeos cruzados: nombres únicos por tipo de recurso; `kind` acorde a la carpeta; `source.connection` existe y es de tipo `s3`; placeholders bien formados en todos los strings.
  - `build_json_schema() -> dict`: un esquema con `oneOf` de `Connection` y `Source`.
  - CLI: `ducto validate` → `OK: <n> conexiones, <m> sources` y código 0, o los problemas y código 1. `ducto list` → una línea por source: `nombre  tipo  target`. `ducto schema` escribe `schemas/ducto.schema.json`; `ducto schema --check` sale con 1 si el archivo no coincide. Las tres aceptan `--project-dir` (por defecto el directorio actual).

YAML reales:

```yaml
# pipelines/connections/energia_drop.yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: connection
name: energia_drop
type: s3
bucket: landing-drop
prefix: energia/
```

```yaml
# pipelines/sources/energia_produccion_pozos.yaml
# yaml-language-server: $schema=../../schemas/ducto.schema.json
kind: source
name: energia_produccion_pozos
type: file
connection: energia_drop
pattern: "produccion-*.csv"
format: csv
csv: { delimiter: ",", encoding: utf-8, header: true }
primary_key: [idpozo, anio, mes]
schema_contract: evolve
schedule: "0 6 * * *"
target: { table: bronze.energia__produccion_pozos }
```

- [ ] **Step 1: Escribir los tests que fallan** (`tests/unit/test_spec.py`; helper `escribir(tmp_path, "sources/x.yaml", texto)` que arma un proyecto en `tmp_path/pipelines/`)

```python
def test_valida_proyecto_real():
    p = load_project(REPO)
    assert set(p.sources) == {"energia_produccion_pozos"}
    assert p.sources["energia_produccion_pozos"].target.namespace == "bronze"
def test_rechaza_campo_desconocido(tmp_path): ...       # `patern:` → SpecError que menciona "patern" y el archivo
def test_rechaza_conexion_inexistente(tmp_path): ...    # connection: nope → SpecError con "nope"
def test_junta_todos_los_problemas(tmp_path): ...       # dos archivos con errores → len(e.problems) == 2
def test_header_false_exige_column_names(tmp_path): ...
def test_nombres_duplicados(tmp_path): ...
def test_kind_no_coincide_con_la_carpeta(tmp_path): ... # kind: connection dentro de sources/
def test_placeholder_mal_formado(tmp_path): ...         # prefix: "${secreto:X}" → SpecError
def test_json_schema_al_dia():
    assert json.loads((REPO / "schemas/ducto.schema.json").read_text()) == build_json_schema()
```

En `tests/unit/test_cli.py`: `test_cli_validate_ok` (`--project-dir REPO` → código 0, `"1 sources"` en la salida), `test_cli_validate_falla_con_codigo_1` (proyecto inválido en `tmp_path` → código 1, el problema en la salida, sin `Traceback`), `test_cli_list` (muestra `energia_produccion_pozos` y `bronze.energia__produccion_pozos`).

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_spec.py tests/unit/test_cli.py -v` → FAIL.
- [ ] **Step 3: Implementar** modelos, loader, `build_json_schema` y los comandos. Generar el esquema con `uv run ducto schema`.
- [ ] **Step 4: Correr y ver que pasan.** `uv run pytest tests/unit -v && uv run ducto validate && uv run ducto schema --check` → PASS, `OK: 1 conexiones, 1 sources`, código 0.
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): spec de connections y sources, validate, list y JSON Schema"`

---

### Task 4: Lectores Arrow en streaming (CSV, JSON, JSONL)

**Files:**
- Create: `ducto/io/__init__.py`, `ducto/io/readers.py`
- Test: `tests/unit/test_readers.py`

**Interfaces:**
- Consumes: `FileSource`, `CsvOptions` (Task 3); `SourceError` (Task 1).
- Produces: `read_batches(stream: BinaryIO, source: FileSource, chunk_rows: int = 100_000) -> Iterator[pa.RecordBatch]`.
  - **CSV:** todas las columnas como `pa.string()` (bronze guarda el crudo; silver tipa). Strings vacíos → NULL. BOM UTF-8 eliminado del primer nombre de columna. Respeta `encoding`, `delimiter`, `quote_char`, `header`/`column_names`. Lotes de a lo sumo `chunk_rows` filas, leídos en streaming (`pyarrow.csv.open_csv` o equivalente): nunca el archivo entero en memoria. Una fila con distinta cantidad de campos → `SourceError` con el número de fila o el texto del error de pyarrow.
  - **JSONL:** una fila por línea, tipos inferidos por pyarrow, en lotes.
  - **JSON:** un array de objetos en el nivel superior (`pa.Table.from_pylist`), en lotes. Otro tipo de raíz → `SourceError`.

- [ ] **Step 1: Escribir los tests que fallan** (los datos se arman en el test como `io.BytesIO`; helper `src(**csv_opts)` que arma un `FileSource` válido)

```python
def leer(data: bytes, **kw): return pa.Table.from_batches(list(read_batches(io.BytesIO(data), src(**kw))))
def test_csv_todas_las_columnas_como_texto():
    t = leer(b"idpozo,prod_pet\n1,10.5\n")
    assert t.schema.types == [pa.string(), pa.string()] and t.column("idpozo").to_pylist() == ["1"]
def test_csv_vacios_son_null():
    assert leer(b"a,b\n1,\n").column("b").to_pylist() == [None]
def test_csv_con_bom():
    assert leer("\ufeffidpozo,x\n1,2\n".encode()).column_names[0] == "idpozo"
def test_csv_latin1_y_no_ascii():
    t = leer("empresa\nCompañía Añelo\n".encode("latin-1"), encoding="latin-1")
    assert t.column("empresa").to_pylist() == ["Compañía Añelo"]
def test_csv_punto_y_coma():
    assert leer(b"a;b\n1;2\n", delimiter=";").column_names == ["a", "b"]
def test_csv_sin_header_usa_column_names():
    assert leer(b"1,2\n", header=False, column_names=["x", "y"]).column("y").to_pylist() == ["2"]
def test_csv_en_lotes():
    batches = list(read_batches(io.BytesIO(b"a\n" + b"1\n" * 5), src(), chunk_rows=2))
    assert [b.num_rows for b in batches] == [2, 2, 1]
def test_csv_fila_malformada_falla():
    with pytest.raises(SourceError): leer(b"a,b\n1,2\n3,4,5\n")
def test_jsonl(): ...          # dos líneas → 2 filas, columna int64
def test_json_array(): ...     # [{"a":1},{"a":2}] → 2 filas
def test_json_raiz_no_array_falla(): ...
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_readers.py -v` → FAIL.
- [ ] **Step 3: Implementar `read_batches`.** Para forzar `string` sin conocer las columnas de antemano, leer primero la línea de encabezado (respetando encoding, BOM, delimitador y comillas) y pasar `column_types` con todas en `pa.string()` a `ConvertOptions`, con `strings_can_be_null=True`. Rearmar los bloques de pyarrow en lotes de `chunk_rows`.
- [ ] **Step 4: Correr y ver que pasan.** Mismo comando → PASS; `uv run pytest tests/unit -v` → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): lectores CSV/JSON/JSONL en streaming"`

---

### Task 5: Contratos de esquema (funciones puras)

**Files:**
- Create: `ducto/io/contract.py`
- Test: `tests/unit/test_contract.py`

**Interfaces:**
- Consumes: `SchemaContractError` (Task 1).
- Produces:
  - `normalize_schema(schema: pa.Schema) -> pa.Schema`: `timestamp[ns]` → `timestamp[us]` (conserva la zona); columnas `null` → `string`; `large_string` → `string`. Solo en el nivel superior.
  - `SchemaPlan(target: pa.Schema, dropped: list[str], added: list[str])` (dataclass): `target` es el esquema final de la tabla; `added`, las columnas a agregar a Iceberg; `dropped`, las que se descartan del lote.
  - `reconcile(existing: pa.Schema | None, incoming: pa.Schema, contract: str) -> SchemaPlan`. Reglas:
    - Sin tabla (`existing is None`): `target = incoming`, nada agregado ni descartado.
    - Columna en los dos con tipo distinto: compatible solo si es idéntico, ensanchamiento de enteros (`int8/16/32 → int64`) o `float32 → float64`. Si no, `SchemaContractError("columna X: tipo existente A, nuevo B")` **con cualquier contrato**.
    - Columna nueva: `evolve` la agrega al final de `target` y a `added`; `freeze` → error que nombra las columnas; `discard_new_columns` → `dropped`.
    - Columna que falta en el lote: `freeze` → error; `evolve` y `discard_new_columns` → queda en `target` y se completa con NULL.
  - `apply_plan(batch: pa.RecordBatch, plan: SchemaPlan) -> pa.RecordBatch`: descarta, completa con NULL, castea a los tipos de `target` y ordena como `target`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
S = lambda **cols: pa.schema([(k, v) for k, v in cols.items()])
def test_sin_tabla_usa_el_esquema_entrante(): ...
def test_evolve_agrega_columnas():
    p = reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "evolve")
    assert p.added == ["b"] and p.target.names == ["a", "b"]
def test_freeze_falla_columna_nueva():
    with pytest.raises(SchemaContractError, match="b"): reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "freeze")
def test_freeze_falla_columna_faltante(): ...
def test_discard_descarta_columnas_nuevas():
    assert reconcile(S(a=pa.string()), S(a=pa.string(), b=pa.string()), "discard_new_columns").dropped == ["b"]
@pytest.mark.parametrize("contract", ["evolve", "freeze", "discard_new_columns"])
def test_cambio_de_tipo_incompatible_siempre_falla(contract):
    with pytest.raises(SchemaContractError, match="a"): reconcile(S(a=pa.int64()), S(a=pa.string()), contract)
def test_ensanchamiento_int32_a_int64_ok(): ...
def test_columna_faltante_se_completa_con_null():
    p = reconcile(S(a=pa.string(), b=pa.string()), S(a=pa.string()), "evolve")
    b = apply_plan(pa.record_batch({"a": ["1"]}), p)
    assert b.schema.names == ["a", "b"] and b.column(1).to_pylist() == [None]
def test_normaliza_ns_null_y_large_string():
    n = normalize_schema(S(t=pa.timestamp("ns", tz="UTC"), x=pa.null(), s=pa.large_string()))
    assert n.types == [pa.timestamp("us", tz="UTC"), pa.string(), pa.string()]
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_contract.py -v` → FAIL.
- [ ] **Step 3: Implementar** las tres funciones.
- [ ] **Step 4: Correr y ver que pasan.** → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): contratos de esquema evolve, freeze y discard_new_columns"`

---

### Task 6: Catálogo, almacenamiento S3, landing y escritor bronze

**Files:**
- Create: `ducto/io/catalog.py`, `ducto/io/storage.py`, `ducto/io/landing.py`, `ducto/io/bronze.py`
- Create: `tests/integration/__init__.py`, `tests/integration/conftest.py`
- Test: `tests/unit/test_landing.py`, `tests/integration/test_storage.py`, `tests/integration/test_bronze.py`

**Interfaces:**
- Consumes: `Profile` (Task 2); `normalize_schema`, `reconcile`, `apply_plan` (Task 5).
- Produces:
  - `load_catalog(profile: Profile) -> pyiceberg.catalog.Catalog`: catálogo REST con las propiedades `s3.*` del perfil (`s3.endpoint` solo si está definido; `s3.path-style-access` según `path_style`), igual que `poc/settings.py`. `auth: sigv4` → `ConfigError` ("fase de nube").
  - `ObjectInfo(key: str, etag: str, size: int)` (dataclass frozen).
  - `ObjectStore(storage: StorageConfig)` sobre `s3fs`: `list(bucket: str, pattern: str) -> list[ObjectInfo]` (glob de fsspec relativo al bucket, claves relativas al bucket, ordenadas, ETag sin comillas), `open(bucket: str, key: str) -> BinaryIO`, `copy(src_bucket: str, src_key: str, dst_bucket: str, dst_key: str) -> None` (copia del lado del servidor), `put(bucket: str, key: str, data: bytes) -> None`, `read(bucket: str, key: str) -> bytes`, `delete_prefix(bucket: str, prefix: str) -> None`.
  - `landing_key(source: str, run_date: date, batch_id: str, filename: str) -> str` → `f"{source}/{run_date:%Y-%m-%d}/{batch_id}/{filename}"`.
  - `BronzeWriter(catalog: Catalog, chunk_rows: int = 250_000)`, con `write(table: str, batches: Iterable[pa.RecordBatch], meta: Mapping[str, str], contract: str) -> int`:
    - Agrega una columna `string` constante por cada entrada de `meta` (`_source`, `_batch_id`, `_file`) y `_ingested_at` (`timestamp[us, UTC]`, un único valor tomado al empezar la llamada).
    - Normaliza y reconcilia el esquema contra la tabla (que crea si no existe, con el esquema del primer lote). Las columnas `added` se agregan con `update_schema().union_by_name(...)`.
    - Escribe todo en **una sola transacción** de PyIceberg (`table.transaction()`), con `append` cada `chunk_rows` filas. Si el iterador falla a mitad, no se commitea nada.
    - Sin filas → no crea ni toca la tabla y devuelve 0. Devuelve las filas escritas.

Fixtures (`tests/integration/conftest.py`): `profile` (`load_profile(REPO, "local")` con `catalog.meta_namespace` reemplazado por el namespace de prueba), `catalog`, `test_ns` (crea `test_<hex8>`, y al final purga sus tablas y lo borra), `store`, `drop_prefix` (prefijo único `tests/<hex8>/` en `landing-drop`, borrado al final). Todos los tests de esta carpeta llevan `pytestmark = pytest.mark.integration`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
# tests/unit/test_landing.py
def test_landing_key():
    assert landing_key("energia_x", date(2026, 12, 2), "b1", "produccion-2021.csv") == \
        "energia_x/2026-12-02/b1/produccion-2021.csv"
```

```python
# tests/integration/test_storage.py
def test_list_glob_y_etag(store, drop_prefix):
    store.put("landing-drop", f"{drop_prefix}produccion-2021.csv", b"a\n1\n")
    store.put("landing-drop", f"{drop_prefix}otro.txt", b"x")
    [o] = store.list("landing-drop", f"{drop_prefix}produccion-*.csv")
    assert o.key.endswith("produccion-2021.csv") and o.etag and '"' not in o.etag and o.size == 4
def test_copy_conserva_los_bytes(store, drop_prefix): ...
def test_etag_cambia_si_cambia_el_contenido(store, drop_prefix): ...
```

```python
# tests/integration/test_bronze.py
META = {"_source": "s", "_batch_id": "b1", "_file": "f.csv"}
def test_escribe_con_columnas_de_metadata(catalog, test_ns):
    n = BronzeWriter(catalog).write(f"{test_ns}.t", [pa.record_batch({"a": ["1", "2"]})], META, "evolve")
    t = catalog.load_table(f"{test_ns}.t").scan().to_arrow()
    assert n == 2 and set(t.column_names) == {"a", "_source", "_batch_id", "_file", "_ingested_at"}
    assert t.schema.field("_ingested_at").type == pa.timestamp("us", tz="UTC")
def test_append_acumula(catalog, test_ns): ...                     # dos write → 4 filas
def test_falla_a_mitad_no_deja_filas(catalog, test_ns):
    def lotes():
        yield pa.record_batch({"a": ["1"]}); raise RuntimeError("corte")
    w = BronzeWriter(catalog, chunk_rows=1)
    w.write(f"{test_ns}.t", [pa.record_batch({"a": ["0"]})], META, "evolve")
    with pytest.raises(RuntimeError): w.write(f"{test_ns}.t", lotes(), META, "evolve")
    assert catalog.load_table(f"{test_ns}.t").scan().to_arrow().num_rows == 1
def test_evolve_agrega_columna_en_iceberg(catalog, test_ns): ...   # 2º lote con columna b → filas viejas con b NULL
def test_freeze_falla_sin_escribir(catalog, test_ns): ...          # SchemaContractError y misma cantidad de filas
def test_texto_no_ascii_ida_y_vuelta(catalog, test_ns): ...        # "Añelo", "Neuquén", "ÑANDÚ"
def test_nulls_se_conservan(catalog, test_ns): ...
def test_sin_filas_no_crea_la_tabla(catalog, test_ns): ...
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_landing.py -v` y, con el compose arriba, `uv run pytest -m integration tests/integration -v` → FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implementar** los cuatro módulos y el `conftest.py`.
- [ ] **Step 4: Correr y ver que pasan.** `uv run pytest -m integration tests/integration -v && uv run pytest tests/unit -v` → PASS (anti-hardcoding incluido).
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): catálogo, almacenamiento S3, landing y escritor bronze"`

---

### Task 7: Metadatos `ducto_meta`: estado incremental y registro de corridas

**Files:**
- Create: `ducto/state/__init__.py`, `ducto/state/store.py`, `ducto/state/runs.py`
- Test: `tests/unit/test_runs.py`, `tests/integration/test_state.py`

**Interfaces:**
- Consumes: `catalog`, `test_ns` (Task 6).
- Produces:
  - `StateStore(catalog: Catalog, namespace: str)`. Tabla `<namespace>.state` (se crea la primera vez): `source string` (requerido), `state string` (JSON), `run_id string`, `updated_at timestamptz`. Es **append-only**: el estado vigente de un source es su fila con el `updated_at` más alto.
    - `get(source: str) -> dict`: `{}` si no hay filas.
    - `save(source: str, state: dict, run_id: str) -> None`.
    - `reset(source: str, run_id: str) -> None`: agrega una fila con `{}`; el historial queda.
  - `new_run_id(now: datetime) -> str` → `f"{now:%Y%m%dT%H%M%S}Z-{uuid4().hex[:8]}"` (con `now` en UTC; ordenable como texto).
  - `RunRecord(run_id: str, kind: Literal["source", "sink"], name: str, started_at: datetime, finished_at: datetime, status: Literal["success", "failed"], rows: int, units: int, error: str | None)` (dataclass).
  - `RunLog(catalog: Catalog, namespace: str)`. Tabla `<namespace>.runs` con las columnas de `RunRecord` (se crea la primera vez). Métodos: `record(r: RunRecord) -> None` y `recent(name: str | None = None, limit: int = 20) -> list[RunRecord]` (las más nuevas primero).

- [ ] **Step 1: Escribir los tests que fallan**

```python
# tests/unit/test_runs.py
def test_new_run_id_ordenable():
    a = new_run_id(datetime(2026, 1, 1, tzinfo=UTC)); b = new_run_id(datetime(2026, 1, 2, tzinfo=UTC))
    assert a < b and a.startswith("20260101T000000Z-")
```

```python
# tests/integration/test_state.py
def test_estado_vacio_si_no_hay(catalog, test_ns):
    assert StateStore(catalog, test_ns).get("x") == {}
def test_guarda_y_lee_el_ultimo(catalog, test_ns):
    s = StateStore(catalog, test_ns); s.save("x", {"files": {"a": "1"}}, "r1"); s.save("x", {"files": {"a": "2"}}, "r2")
    assert s.get("x") == {"files": {"a": "2"}}
def test_estado_separado_por_source(catalog, test_ns): ...
def test_reset_vuelve_a_vacio_y_conserva_historial(catalog, test_ns): ...  # get → {}; la tabla tiene 2 filas
def test_estado_con_texto_no_ascii(catalog, test_ns): ...                   # clave "producción-año.csv"
def test_runlog_registra_y_lista(catalog, test_ns): ...                     # 2 records → recent("x")[0] es el último; error se conserva
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/unit/test_runs.py -v` y `uv run pytest -m integration tests/integration/test_state.py -v` → FAIL.
- [ ] **Step 3: Implementar** `StateStore`, `RunLog` y `new_run_id`. Lectura con `scan(row_filter=EqualTo("source", ...))` y orden en memoria.
- [ ] **Step 4: Correr y ver que pasan.** → PASS.
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): estado incremental y registro de corridas en ducto_meta"`

---

### Task 8: Conector `file`, motor de corridas y `ducto run source` / `ducto state`

**Files:**
- Create: `ducto/connectors/__init__.py`, `ducto/connectors/base.py`, `ducto/connectors/file.py`, `ducto/engine.py`
- Modify: `ducto/cli.py`, `tests/integration/conftest.py` (fixture `test_project`)
- Test: `tests/integration/test_run_source.py`, `tests/integration/test_cli_run.py`

**Interfaces:**
- Consumes: `Project`, `load_project`, `FileSource`, `S3Connection` (Task 3); `load_profile`, `Profile` (Task 2); `read_batches` (Task 4); `load_catalog`, `ObjectStore`, `landing_key`, `BronzeWriter` (Task 6); `StateStore`, `RunLog`, `RunRecord`, `new_run_id` (Task 7).
- Produces:
  - `ExtractUnit(origin: str, meta: dict[str, str], batches: Iterable[pa.RecordBatch], state_after: dict)` (dataclass): una unidad atómica (un archivo). `state_after` es el estado completo a guardar después de commitear esta unidad.
  - `RunContext(run_id: str, run_date: date, project: Project, profile: Profile, store: ObjectStore)` (dataclass).
  - `SourceConnector` (Protocol): `extract(spec: Source, state: dict, ctx: RunContext) -> Iterator[ExtractUnit]`.
  - Registro: `register(type_name: str)` (decorador de clase) y `get_connector(type_name: str) -> SourceConnector` (tipo desconocido → `SpecError`). El motor no conoce los tipos concretos.
  - `FileConnector` (`@register("file")`):
    - Lista `connection.bucket` con el patrón `connection.prefix + spec.pattern`.
    - Saltea los archivos cuyo ETag coincide con `state["files"][key]`.
    - Para cada archivo nuevo o cambiado, en orden de clave: copia a landing (`profile.storage.landing_bucket`, `landing_key(spec.name, run_date, run_id, nombre_base)`), abre **la copia de landing** y produce `ExtractUnit(origin=key, meta={"_file": key}, batches=read_batches(...), state_after={"files": {...previos, ...ya procesados en esta corrida, key: etag}})`.
  - `run_source(project: Project, profile: Profile, name: str, *, now: datetime | None = None) -> RunRecord`:
    - Para cada unidad, `BronzeWriter.write(spec.target.table, unit.batches, {"_source": spec.name, "_batch_id": run_id, **unit.meta}, spec.schema_contract)` y, recién después, `StateStore.save(spec.name, unit.state_after, run_id)`.
    - Al final registra el `RunRecord` en `RunLog`, con `status="success"`, o con `status="failed"` y el mensaje del error. Las unidades ya commiteadas quedan (con su estado guardado).
    - Devuelve el registro; no lanza por una falla de datos.
    - Source inexistente → `SpecError` con los nombres disponibles. Errores de conexión al catálogo o a S3 → `SourceError` con un mensaje que nombra el servicio y el endpoint.
  - CLI (todas con `--project-dir` y `--profile`):
    - `ducto run source NAME`: imprime `<name>: <units> archivos, <rows> filas (run <run_id>)` y sale con 0, o `error: ...` y 1 si `status == "failed"`.
    - `ducto state show NAME`: imprime el JSON del estado.
    - `ducto state reset NAME [--yes]`: pide confirmación si falta `--yes`.

Fixture `test_project(tmp_path, test_ns, drop_prefix)`: copia `profiles/local.yaml` a `tmp_path/profiles/` con `meta_namespace: <test_ns>`, y escribe en `tmp_path/pipelines/` una conexión `drop_test` (`bucket: landing-drop`, `prefix: <drop_prefix>`) y un source `prod_test` (`pattern: "produccion-*.csv"`, `target: <test_ns>.produccion`). Devuelve `tmp_path`. Datos: `tests/fixtures/energia/produccion-2021.csv` y `produccion-2022.csv`, con el **encabezado real** del dataset (sacarlo de la primera línea del CSV 2021 de Internet Archive: `curl -s <url de la Task 10> | head -1`), BOM UTF-8, de 3 a 5 filas cada uno, una empresa con tilde o Ñ, un `prod_gas` vacío y un mismo `idpozo` en los dos años.

- [ ] **Step 1: Escribir los tests que fallan** (`subir(store, drop_prefix, nombre)` sube un fixture; `cargar(...)` = `load_project` + `load_profile` del `test_project`)

```python
def test_run_source_carga_bronze_y_guarda_estado(test_project, store, drop_prefix, catalog, test_ns):
    subir(...2021); subir(...2022)
    r = run_source(*cargar(test_project), "prod_test")
    assert r.status == "success" and r.units == 2 and r.rows == FILAS_2021 + FILAS_2022
    estado = StateStore(catalog, test_ns).get("prod_test")["files"]
    assert set(estado) == {f"{drop_prefix}produccion-2021.csv", f"{drop_prefix}produccion-2022.csv"}
    assert RunLog(catalog, test_ns).recent("prod_test")[0].status == "success"
def test_bronze_tiene_metadata_y_texto_crudo(...): ...      # _source, _batch_id == run_id, _file == clave; columnas string
def test_reejecutar_no_relee_archivos(...): ...             # 2ª corrida: units == 0, rows == 0, success; bronze igual
def test_archivo_republicado_se_vuelve_a_cargar(...): ...   # se pisa 2021 con otro contenido → units == 1
def test_landing_guarda_el_crudo(...): ...                  # store.read(landing, landing_key(...)) == bytes originales
def test_sin_archivos_es_exito_con_cero_filas(...): ...
def test_archivo_malformado_falla_y_no_avanza_estado(...):
    # produccion-2021.csv válido y produccion-2022.csv con una fila de más campos
    # → status "failed", error menciona "produccion-2022.csv"; 2021 en bronze y en el estado; 2022 no
```

```python
# tests/integration/test_cli_run.py
def test_cli_run_source_y_state(test_project, ...):   # run → código 0 y "2 archivos"; state show → JSON con las 2 claves;
                                                      # state reset --yes → state show == {}
def test_cli_falla_claro_sin_catalogo(test_project, monkeypatch):
    monkeypatch.setenv("ICEBERG_CATALOG_URI", "http://localhost:1/catalog")
    r = CliRunner().invoke(app, ["run", "source", "prod_test", "--project-dir", str(test_project)])
    assert r.exit_code == 1 and "catálogo" in r.output.lower() and "Traceback" not in r.output
def test_cli_source_inexistente(test_project): ...    # código 1, lista "prod_test"
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -m integration tests/integration/test_run_source.py tests/integration/test_cli_run.py -v` → FAIL.
- [ ] **Step 3: Implementar** registro, `FileConnector`, `run_source` y los comandos.
- [ ] **Step 4: Correr y ver que pasan.** `uv run pytest -m integration -v && uv run pytest -v && uv run ruff check .` → PASS (los de la PoC también).
- [ ] **Step 5: Commit.** `git commit -m "feat(ducto): conector file, motor de corridas y comandos run/state"`

---

### Task 9: Proyecto dbt `transform/` con `silver.produccion_pozo_mensual`

**Files:**
- Create: `transform/dbt_project.yml` (`name: caudal_transform`, `profile: caudal`), `transform/profiles.yml` (target `local`, el mismo `attach` y `secret` que `poc/dbt_poc/profiles.yml`)
- Create: `transform/macros/iceberg_table.sql`, `transform/macros/generate_schema_name.sql` (copiados de `poc/dbt_poc/macros/`)
- Create: `transform/models/sources.yml`, `transform/models/silver/produccion_pozo_mensual.sql`, `transform/models/silver/produccion_pozo_mensual.yml`
- Create: `tests/integration/dbt.py`
- Modify: `.gitignore` (`transform/target/`, `transform/logs/`, `transform/.user.yml`)
- Test: `tests/integration/test_silver_produccion.py`

**Interfaces:**
- Consumes: `run_source`, `test_project`, `StateStore` (Task 8); fixtures de la Task 6.
- Produces:
  - Variables dbt `bronze_schema` (por defecto `bronze`) y `silver_schema` (por defecto `silver`), usadas en `sources.yml` (`schema: "{{ var('bronze_schema', 'bronze') }}"`) y en `dbt_project.yml` (`+schema` de `models/silver`). Así los tests usan su propio namespace. La tabla bronze es `energia__produccion_pozos`, con identifier `"{{ var('bronze_produccion', 'energia__produccion_pozos') }}"`.
  - `silver.produccion_pozo_mensual`: `materialized='incremental'`, `incremental_strategy='merge'`, `unique_key=['idpozo', 'anio', 'mes']`. Procesa solo `_ingested_at > max(_ingested_at)` de silver y, por clave, gana el `_ingested_at` más reciente (mismo patrón que `poc/dbt_poc/models/silver/poc_produccion.sql`). Columnas y tipos:
    - `idpozo`: `bigint`; `anio`, `mes`: `integer`.
    - `idempresa`, `empresa`, `areayacimiento`, `cuenca`, `provincia`, `tipo_de_recurso`, `sub_tipo_recurso`, `tipopozo`, `tipoextraccion`: `varchar`.
    - `prod_pet`, `prod_gas`, `prod_agua`: `double`; `fecha_data`: `date`.
    - `_file`, `_batch_id`: `varchar`; `_ingested_at`: tal cual.

    Si el encabezado real no tiene alguna de estas columnas, se usa la equivalente y se anota en `docs/adr/notas-fase2.md`.
  - `produccion_pozo_mensual.yml`: descripción y tests `not_null` en `idpozo`, `anio` y `mes`.
  - `tests/integration/dbt.py`: `run_dbt(*args: str, vars: dict[str, str]) -> dbtRunnerResult` sobre `transform/`, que falla con el mensaje de dbt.

- [ ] **Step 1: Escribir los tests que fallan** (fixture `silver_ns`, otro namespace de prueba; `vars = {"bronze_schema": test_ns, "bronze_produccion": "produccion", "silver_schema": silver_ns}`; las fixtures de la Task 8 tienen un mismo `idpozo` en 2021 y 2022, pero en meses distintos)

```python
def test_silver_una_fila_por_pozo_mes(...):
    # run_source + dbt run → count(silver) == count(distinct idpozo, anio, mes) de bronze
def test_republicacion_rectifica_sin_duplicar(...):
    # run_source + dbt run; se pisa produccion-2021.csv con prod_pet de un pozo/mes cambiado
    # → run_source (units == 1) + dbt run → mismo count; prod_pet nuevo para esa clave
def test_reejecutar_todo_no_duplica(...):
    # run_source + dbt run dos veces → mismo count y mismos valores
def test_estado_perdido_duplica_bronze_pero_no_silver(...):
    # run_source + dbt run; StateStore.reset("prod_test"); run_source + dbt run
    # → bronze tiene el doble de filas; silver el mismo count
def test_silver_conserva_nulos(...):
    # la fila con prod_gas vacío → NULL en silver (no 0)
def test_silver_tipa_columnas(...):
    # tipos de idpozo, anio, prod_pet y fecha_data según la lista de arriba
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest -m integration tests/integration/test_silver_produccion.py -v` → FAIL (no existe `transform/`).
- [ ] **Step 3: Implementar** el proyecto dbt y `tests/integration/dbt.py`.
- [ ] **Step 4: Correr y ver que pasan.** `uv run pytest -m integration -v && uv run ruff check .` → PASS (PoC incluida).
- [ ] **Step 5: Commit.** `git commit -m "feat(transform): proyecto dbt con silver incremental de producción por pozo"`

---

### Task 10: Script de descarga, carga real desde 2018 y cierre de la fase

**Files:**
- Create: `scripts/__init__.py`, `scripts/energia/__init__.py`, `scripts/energia/descargar_produccion.py`, `scripts/energia/fuentes.yaml`
- Create: `tests/scripts/__init__.py`, `tests/scripts/test_descargar_produccion.py`, `tests/scripts/fixtures/ckan_package.json`, `tests/scripts/fixtures/cdx.txt`
- Create: `docs/adr/notas-fase2.md`
- Modify: `docs/PLAN.md` (fila 2 ✅ con link a este plan), `CLAUDE.md` (estado y comandos `ducto` y dbt)

**Interfaces:**
- Consumes: la CLI `ducto` (Task 8) y `transform/` (Task 9).
- Produces: el script (fuera del framework; spec 7.1) que deja `s3://landing-drop/energia/produccion-<año>.csv`. Funciones:
  - `elegir_recurso(package: dict, anio: int) -> str | None`: URL del recurso CSV del año en la respuesta `package_show` de CKAN. Usa el nombre de archivo `produccin-de-pozos-de-gas-y-petrleo-<año>.csv` y **excluye** las variantes `-ddjj-abiertas-y-cerradas-`.
  - `elegir_captura(cdx: list[list[str]], anio: int) -> str | None`: la captura más reciente con estado 200 de ese archivo en la respuesta CDX de Internet Archive, como URL `https://web.archive.org/web/<timestamp>id_/<original>`.
  - `parece_csv_de_produccion(primera_linea: bytes) -> bool`: el encabezado contiene `idpozo` y `anio` (descarta páginas de error y capturas truncadas).
  - `main(argv: list[str] | None = None) -> int`, con `--desde` (por defecto 2018), `--hasta` (por defecto el año actual) y `--solo-listar`. Por año: CKAN → si falla, Internet Archive → validar el encabezado → subir con s3fs (credenciales de las variables `S3_*`). Los años que no se consiguen se informan y se saltean. Sale con 0 si consiguió al menos uno.
  - `fuentes.yaml`: `ckan_api` (`http://datos.energia.gob.ar/api/3/action/package_show`), `dataset_id` (`c846e79c-026c-4040-897f-1ad3543b407c`), `cdx_api` (`http://web.archive.org/cdx/search/cdx`), `destino` (`bucket: landing-drop`, `prefijo: energia/`), `archivo_destino: "produccion-{anio}.csv"`. Las URL viven en este YAML, no en el código.

- [ ] **Step 1: Escribir los tests que fallan** con fixtures chicos armados a mano: un `package_show` con los recursos de 2021 normal y `-ddjj-`, y filas CDX con dos capturas de 2021 (una vieja y una nueva) y una de 2024 con estado 404.

```python
def test_elegir_recurso_excluye_ddjj(): assert elegir_recurso(PKG, 2021).endswith("produccin-de-pozos-de-gas-y-petrleo-2021.csv")
def test_elegir_recurso_anio_ausente(): assert elegir_recurso(PKG, 2030) is None
def test_elegir_captura_mas_reciente_con_200(): assert "/web/20220608205736id_/" in elegir_captura(CDX, 2021)
def test_elegir_captura_ignora_no_200(): assert elegir_captura(CDX, 2024) is None
def test_parece_csv(): assert parece_csv_de_produccion(b"\xef\xbb\xbfidempresa,anio,mes,idpozo")
def test_no_parece_csv(): assert not parece_csv_de_produccion(b"<!DOCTYPE html>")
```

- [ ] **Step 2: Correr y ver que fallan.** `uv run pytest tests/scripts -v` → FAIL.
- [ ] **Step 3: Implementar** el script (descarga en streaming a un archivo temporal, no en memoria).
- [ ] **Step 4: Correr y ver que pasan.** `uv run pytest tests/scripts -v` → PASS.
- [ ] **Step 5: Carga real.** Con el compose arriba y `bootstrap.sh` corrido:
  1. `uv run python -m scripts.energia.descargar_produccion --desde 2018`. Expected: al menos 2018 a 2023 subidos; los años salteados se informan.
  2. `uv run ducto validate`. Expected: `OK`.
  3. `/usr/bin/time -v uv run ducto run source energia_produccion_pozos`. Expected: código 0, un archivo por año subido; anotar filas, tiempo y RSS pico.
  4. `uv run dbt run --project-dir transform --profiles-dir transform`. Expected: éxito; anotar el tiempo.
  5. Correr de nuevo el punto 3 (Expected: `0 archivos, 0 filas`) y el 4. Expected: mismo count en silver.
  6. Consulta de control con DuckDB o PyIceberg: filas por `anio` en bronze y silver, y `count(*) == count(distinct idpozo, anio, mes)` en silver.

  Si el RSS pico de un año supera los 2 GB, revisar `chunk_rows` antes de seguir.
- [ ] **Step 6: Documentar.** `docs/adr/notas-fase2.md` con:
  - Versiones nuevas (pydantic, pyyaml, typer, s3fs).
  - Años obtenidos y su origen (CKAN o Internet Archive), y los años faltantes.
  - Columnas que difieren entre años (lo que hizo `evolve`).
  - La tabla de mediciones del Step 5.
  - Decisiones tomadas durante la fase. Ya hay dos: CSV en bronze como texto, y estado append-only.

  Marcar la fila 2 de `docs/PLAN.md` como ✅ con link a este plan, y actualizar "Estado actual" y "Comandos" de `CLAUDE.md` (`uv run ducto ...`, `uv run dbt run --project-dir transform --profiles-dir transform`).
- [ ] **Step 7: Verificación final.** `uv run pytest -v && uv run pytest -m integration -v && uv run ruff check . && uv run ducto validate && uv run ducto schema --check` → todo en verde.
- [ ] **Step 8: Commit.** `git commit -m "feat(scripts): descarga de producción por pozo y carga real desde 2018"` (el script y sus tests) y `git commit -m "docs: cierre de la Fase 2"` (notas, PLAN y CLAUDE.md).
