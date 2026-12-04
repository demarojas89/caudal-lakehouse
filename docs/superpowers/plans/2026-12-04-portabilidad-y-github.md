# Portabilidad (Linux, macOS, WSL) y publicación en GitHub — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el proyecto se clone y levante en Ubuntu, macOS y Windows con WSL2, y publicarlo como repo público en `github.com/demarojas89/caudal-lakehouse`, con la CI y el dashboard andando.

**Architecture:** Cambios chicos y localizados en `scripts/` (un script de hosts multiplataforma, un verificador del entorno y el arreglo de `harlequin.sh`), tests que impiden volver a usar comandos exclusivos de GNU, y documentación por sistema. La publicación es un escaneo de secretos de toda la historia, seguido de `gh repo create --push` y la activación de Pages.

**Tech Stack:** bash (compatible con el 3.2 de macOS), pytest, `gh` 2.46 (logueado como `demarojas89`), gitleaks `v8.30.1` (`ghcr.io/gitleaks/gitleaks:v8.30.1`).

**Spec:** `docs/superpowers/specs/2026-12-04-portabilidad-y-github-design.md` (aprobado el 2026-12-04).

## Global Constraints

- Los `.sh` del repo corren con bash 3.2: sin `declare -A`, `mapfile`/`readarray` ni `${var,,}`. Tampoco usan comandos exclusivos de GNU: `sed -i`, `mktemp --…`, `readlink -f`, `date -d`, `grep -P`.
- `getent` solo puede aparecer en `scripts/setup/configure-hosts.sh`, dentro de la rama de Linux.
- El endpoint S3 local sigue siendo `http://caudal-minio:9000` desde todos lados; la entrada de hosts es exactamente `127.0.0.1<TAB>caudal-minio<TAB># caudal-lakehouse: endpoint S3 local`.
- Versiones fijadas: gitleaks `v8.30.1`; las dependencias de `mock_api/requirements.txt` iguales a `uv.lock`.
- Repo **público**, `demarojas89/caudal-lakehouse`. **No se reescribe la historia**: los commits conservan el email del autor.
- El push y el alta en GitHub se hacen con `gh`. Antes de correr `gh repo create` se le pide al usuario un OK final en la conversación, porque publicar es irreversible.
- Trabajo en la rama `portabilidad`; se integra a `main` (fast-forward) antes de publicar. Commits chicos por task.
- Memoria: estos tests son livianos, pero no se corren mientras haya un `dbt build` andando (la recarga del lakehouse va en paralelo).

## Review Focus

1. **`/etc/hosts` con la entrada vieja `dmf-minio` o con `caudal-minio` apuntando a otra IP:** el script quita `dmf-minio`. Si `caudal-minio` ya existe apuntando a otra IP, no la duplica: avisa y sale con código 1. Lo cubre `test_configure_hosts_otra_ip_avisa_y_falla` (Task 2).
2. **Correrlo dos veces:** tiene que quedar una sola entrada y un solo `generateHosts`. Lo cubre `test_configure_hosts_es_idempotente` (Task 2).
3. **`.env` con `EIA_API_KEY` vacío:** es un uso válido (todo menos la valorización), así que el verificador da AVISO, no FALTA. Lo cubre `test_verificar_eia_vacia_es_aviso` (Task 3).
4. **Puerto ocupado por el propio proyecto** (el compose arriba): no es un problema. Solo avisa si lo ocupa algo que no es un contenedor `caudal-*` ni de Astro. Lo cubre `test_verificar_puerto_del_proyecto_no_avisa` (Task 3).
5. **Un secreto en la historia** (no en el árbol actual): gitleaks escanea todos los commits; si encuentra algo, **no se publica** y se le muestra al usuario (Task 5, Step 1).

---

### Task 1: API simulada con todas las dependencias fijadas

El arreglo ya está aplicado en el árbol de trabajo (sin commitear): `mock_api/requirements.txt` fija FastAPI, uvicorn y sus 12 dependencias transitivas con las versiones de `uv.lock`. Falta el test que lo sostiene.

**Files:**
- Create: `tests/unit/test_mock_api_requirements.py`
- Modify (ya hecho): `mock_api/requirements.txt`

- [ ] **Step 1: Crear la rama** — `git switch -c portabilidad`. Los cambios sin commitear viajan con la rama.

- [ ] **Step 2: Escribir el test**

```python
def test_requirements_de_mock_api_fijados_como_en_uv_lock():
    # cada línea no comentada es `paquete==versión`, y la versión es la de uv.lock
    ...
def test_requirements_de_mock_api_incluyen_las_transitivas():
    # están starlette, pydantic, pydantic-core, anyio y opentelemetry-api
    ...
```

Lee `uv.lock` con `tomllib` (`[[package]]` → `name`, `version`) y normaliza los nombres (`_` → `-`, minúsculas).

- [ ] **Step 3: Verificar que pasa y que detecta el error.** Correr `uv run pytest tests/unit/test_mock_api_requirements.py -v` → PASS. Cambiar a mano `opentelemetry-api==1.46.0` → FAIL con el nombre del paquete. Revertir.

- [ ] **Step 4: Commit**

```bash
git add mock_api/requirements.txt tests/unit/test_mock_api_requirements.py docs/superpowers/specs/2026-12-04-*.md docs/superpowers/plans/2026-12-04-portabilidad-y-github.md
git commit -m "fix(mock_api): fijar las dependencias transitivas como en uv.lock"
```

---

### Task 2: Scripts portables y `configure-hosts.sh`

**Files:**
- Create: `scripts/setup/configure-hosts.sh`
- Delete: `scripts/setup/configure-hosts-wsl.sh` (`git rm`)
- Modify: `scripts/dev/harlequin.sh:25` (`mktemp` sin `--suffix`)
- Create: `tests/unit/test_scripts_portables.py`

**Interfaces:**
- Produces: `sudo bash scripts/setup/configure-hosts.sh`. Para los tests acepta las variables de entorno `CAUDAL_OS` (`linux` | `macos` | `wsl`; si falta, se detecta), `CAUDAL_HOSTS_FILE` (por defecto `/etc/hosts`) y `CAUDAL_WSL_CONF` (por defecto `/etc/wsl.conf`).

Comportamiento de `configure-hosts.sh`:
- **Detección del sistema:** `uname -s` = `Darwin` → `macos`. Si `/proc/version` contiene `microsoft` → `wsl`. Si no → `linux`.
- **Permisos:** si el archivo de hosts no se puede escribir → `correlo con sudo`, código 1. Ya no se exige root.
- **Solo en WSL:** asegura `generateHosts = false` en la sección `[network]` del `wsl.conf` (la crea si falta, sin duplicarla).
- **Hosts:**
  - quita las líneas `127.0.0.1 … dmf-minio`.
  - si `caudal-minio` ya está con `127.0.0.1`, no hace nada; si está con otra IP, avisa y sale con 1.
  - si no está, agrega la línea de Global Constraints.
- **Cómo edita:** escribe a un temporal (`mktemp`) y lo copia con `cat tmp > destino`. Así respeta permisos y enlaces simbólicos, sin `sed -i`.
- **Verificación final:** solo con el `/etc/hosts` real. `getent hosts` en Linux y WSL; `dscacheutil -q host -a name caudal-minio` en macOS.

- [ ] **Step 1: Escribir los tests** en `tests/unit/test_scripts_portables.py`

```python
PROHIBIDOS = [r"sed -i", r"mktemp --", r"readlink -f", r"date -d", r"grep -P",
              r"declare -A", r"\bmapfile\b", r"\breadarray\b", r"\$\{\w+,,\}"]

def test_scripts_sin_comandos_exclusivos_de_gnu():   # todos los `git ls-files '*.sh'`
def test_getent_solo_en_configure_hosts():
def test_scripts_sintaxis_bash():                    # `bash -n` de cada uno
def test_configure_hosts_agrega_la_linea(tmp_path):  # CAUDAL_OS=linux, hosts temporal → una línea exacta
def test_configure_hosts_es_idempotente(tmp_path):   # dos corridas, wsl → 1 línea caudal-minio, 1 generateHosts
def test_configure_hosts_quita_dmf_minio(tmp_path):
def test_configure_hosts_otra_ip_avisa_y_falla(tmp_path):  # "10.0.0.5 caudal-minio" → returncode 1, archivo intacto
def test_configure_hosts_wsl_toca_wsl_conf(tmp_path):      # wsl.conf con [boot] → suma [network] generateHosts = false
def test_configure_hosts_macos_no_toca_wsl_conf(tmp_path): # CAUDAL_OS=macos → wsl.conf no se crea
```

Los tests corren el script con `subprocess.run(["bash", script], env=…)`, sin `sudo`: los archivos temporales se pueden escribir.

- [ ] **Step 2: Verificar que fallan.** `uv run pytest tests/unit/test_scripts_portables.py -v` → FAIL: el script no existe, y `configure-hosts-wsl.sh` y `harlequin.sh` violan los prohibidos.

- [ ] **Step 3: Escribir `configure-hosts.sh`**, borrar `configure-hosts-wsl.sh` y en `harlequin.sh` usar `init="$(mktemp "${TMPDIR:-/tmp}/caudal-harlequin.XXXXXX")"`. Harlequin no necesita la extensión `.sql`: comprobarlo con `bash scripts/dev/harlequin.sh --help`.

- [ ] **Step 4: Verificar.**
  - `uv run pytest tests/unit/test_scripts_portables.py -v` → PASS.
  - `uv run pytest -q` → todo PASS.
  - En esta máquina: `sudo bash scripts/setup/configure-hosts.sh` → "ya estaba" para las dos cosas, y `getent` → `127.0.0.1 caudal-minio`. Lo corre el usuario si `sudo` pide contraseña.

- [ ] **Step 5: Commit** — `feat(setup): configure-hosts.sh para Linux, macOS y WSL; scripts sin GNU`

---

### Task 3: `verificar-entorno.sh`

**Files:**
- Create: `scripts/dev/verificar-entorno.sh`
- Create: `tests/unit/test_verificar_entorno.py`

**Interfaces:**
- Produces: `bash scripts/dev/verificar-entorno.sh`.
  - Salida: una línea por chequeo, que empieza con `OK `, `AVISO ` o `FALTA `, seguida del nombre del chequeo, `: ` y, si no está OK, qué hacer.
  - Código de salida: 1 si hubo algún `FALTA`; 0 si no.
  - Variables de entorno: `CAUDAL_ENV_FILE` (por defecto `<raíz>/.env`).

| Chequeo | OK | AVISO | FALTA |
|---|---|---|---|
| `docker` | `docker info` responde | — | no instalado o no responde |
| `docker compose` | `docker compose version` es v2 | — | no está |
| `memoria de Docker` | `docker info --format '{{.MemTotal}}'` ≥ 7,5 GiB | menos (indica dónde subirla: `.wslconfig` o Docker Desktop / OrbStack) | — |
| `uv` | `uv --version` | — | no está |
| `astro` | versión 1.48.x | otra versión | no está |
| `node` | v22.x | otra versión o no está (es opcional: solo el dashboard) | — |
| `caudal-minio` | resuelve a `127.0.0.1` (con `uv run --no-project python -c "import socket; …"`) | — | no resuelve (indica `configure-hosts.sh`) |
| `.env` | existe y tiene todas las claves no comentadas de `.env.example`, no vacías | `EIA_API_KEY` vacía (todo menos la valorización); `CAUDAL_DBT_EXCLUDE` puede estar vacía sin aviso | falta el archivo o una clave obligatoria |
| `puerto N` (8080, 5432, 9000, 9001, 8181, 8090) | libre, o publicado por un contenedor (`docker ps --format '{{.Names}} {{.Ports}}'` contiene `:N->`) | ocupado por otra cosa (se detecta con `/dev/tcp` de bash, sin `lsof` ni `ss`) | — |

- [ ] **Step 1: Escribir los tests.** Usan stubs: un directorio temporal con scripts falsos de `docker`, `uv`, `astro` y `node`, que va primero en `PATH`. El `PATH` del test es `stubs:/usr/bin:/bin`; si en `/usr/bin` hay un `uv` real, se saltean los tests que necesitan que falte.

```python
def test_verificar_todo_ok(tmp_path):                       # returncode 0; "OK docker", "OK uv", "OK caudal-minio", "OK .env"
def test_verificar_sin_uv_falta(tmp_path):                  # sin stub de uv → returncode 1, línea "FALTA uv"
def test_verificar_poca_memoria_es_aviso(tmp_path):         # MemTotal 4 GiB → "AVISO memoria de Docker", returncode 0
def test_verificar_sin_env_falta(tmp_path):                 # CAUDAL_ENV_FILE inexistente → "FALTA .env", returncode 1
def test_verificar_eia_vacia_es_aviso(tmp_path):            # EIA_API_KEY= → "AVISO .env", returncode 0
def test_verificar_clave_obligatoria_vacia_falta(tmp_path): # ICEBERG_WAREHOUSE= → "FALTA .env" que nombra la clave
def test_verificar_puerto_del_proyecto_no_avisa(tmp_path):  # puerto abierto por el test + docker ps con ":N->" → sin "AVISO puerto N"
def test_verificar_astro_otra_version_es_aviso(tmp_path):
```

Para el test de puertos: abrir un socket en `127.0.0.1` en un puerto de la lista que esté libre (si ninguno está libre, `skip`) y hacer que el stub de `docker ps` lo informe.

- [ ] **Step 2: Verificar que fallan.** `uv run pytest tests/unit/test_verificar_entorno.py -v` → FAIL (no existe el script).

- [ ] **Step 3: Escribir el script.** Con bash 3.2, y que también pase `test_scripts_portables.py`.

- [ ] **Step 4: Verificar.**
  - `uv run pytest -q` → PASS.
  - En esta máquina, `bash scripts/dev/verificar-entorno.sh` → sin `FALTA`. Los puertos del compose cuentan como del proyecto y Node 22 está en `~/.local`.

- [ ] **Step 5: Commit** — `feat(dev): verificar-entorno.sh`

---

### Task 4: Documentación por sistema

**Files:**
- Modify: `README.md` (secciones "Requisitos", "Arranque" y "Desarrollo", la nota de memoria y "Estado y limitaciones")
- Modify: `.env.example:5-7` (comentario de `caudal-minio`)
- Modify: `CLAUDE.md` (regla de WSL, regla de memoria, comandos y estado)
- Modify: `tests/unit/test_docs.py`
- Create: `docs/adr/notas-portabilidad.md`

- [ ] **Step 1: Test.** En `test_docs.py`, agregar `test_readme_cubre_los_tres_sistemas`. Comprueba que el README:
  - contiene `scripts/setup/configure-hosts.sh` y `scripts/dev/verificar-entorno.sh`.
  - no contiene `configure-hosts-wsl.sh`.
  - menciona `macOS`, `Ubuntu` y `WSL2`.

  Correrlo → FAIL.

- [ ] **Step 2: README.**
  - **Requisitos por sistema:**
    - Ubuntu: Docker Engine, con `scripts/setup/install-docker-wsl.sh` (sirve en Ubuntu, con o sin WSL) o con la guía oficial.
    - macOS: Docker Desktop u OrbStack con ≥ 8 GB asignados, y `brew install uv` y `astro`. Apple Silicon funciona porque todas las imágenes tienen arm64.
    - Windows: WSL2, con el texto actual (`.wslconfig`, nunca `/mnt/c`).
    - Comunes a todos: `uv`, Astro CLI 1.48, Node 22 opcional y la clave de la EIA.
  - **Arranque:** `sudo bash scripts/setup/configure-hosts.sh` y `bash scripts/dev/verificar-entorno.sh` antes de `levantar.sh`.
  - **Nota de memoria:** "8 GB para Docker" en lugar de "8 GB en WSL".

- [ ] **Step 3: `.env.example` y `CLAUDE.md`.**
  - En `.env.example`, el comentario apunta a `configure-hosts.sh` y dice "desde el host (Linux, macOS o WSL)".
  - En `CLAUDE.md`, la regla pasa a ser: "En Windows, todo corre dentro de WSL2 en `~/projects/caudal-lakehouse`, nunca bajo `/mnt/c`. El proyecto también corre en Linux y macOS".
  - En `CLAUDE.md`, sumar `verificar-entorno.sh` a Comandos.

- [ ] **Step 4: Notas.** Crear `docs/adr/notas-portabilidad.md` con el formato de las notas de fase: qué cambió, las decisiones de Claude del diseño y una sección "Prueba en macOS" pendiente, que completa la Task 6. Enlazarla desde `docs/adr/README.md`.

- [ ] **Step 5: Verificar.** `uv run pytest -q` y `uv run ruff check .` → PASS.

- [ ] **Step 6: Commit** — `docs: requisitos y arranque para Ubuntu, macOS y WSL2`

---

### Task 5: Publicación en GitHub

**Files:**
- Modify: `README.md` ("Estado y limitaciones": quitar "todavía no está publicado"; agregar el link al dashboard)
- Modify: `CLAUDE.md` (estado: repo público y URL)
- Modify: `docs/adr/notas-portabilidad.md` (resultado de la publicación)

- [ ] **Step 1: Escanear los secretos de toda la historia**

```bash
docker run --rm -v "$PWD:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --no-banner -v
git ls-files | grep -E '(^|/)\.env$|node_modules/|orchestration/include/caudal/' || echo "nada sensible versionado"
```

Expected: `no leaks found` y "nada sensible versionado". **Si gitleaks encuentra algo, se frena todo**, se le muestra al usuario y no se publica. Un falso positivo en un fixture se documenta en `.gitleaksignore` solo con el OK del usuario.

- [ ] **Step 2: Integrar la rama.** Cuando `uv run pytest -q` está en verde: `git switch main && git merge --ff-only portabilidad`.

- [ ] **Step 3: OK final del usuario y publicación**

```bash
gh repo create demarojas89/caudal-lakehouse --public --source . --remote origin --push \
  --description "Lakehouse de punta a punta: ingesta declarativa en YAML, Iceberg, dbt + DuckDB, Airflow 3 y Evidence. Producción de petróleo y gas de Argentina valorizada en USD/ARS."
gh repo edit demarojas89/caudal-lakehouse --add-topic data-engineering,lakehouse,iceberg,dbt,duckdb,airflow,evidence
```

Expected: `git remote -v` muestra `origin` y `git status -sb` dice `## main...origin/main`.

- [ ] **Step 4: Pages y workflows**

```bash
gh api -X POST repos/demarojas89/caudal-lakehouse/pages -f build_type=workflow
gh workflow run dashboard.yml --repo demarojas89/caudal-lakehouse
gh run list --repo demarojas89/caudal-lakehouse --limit 5
```

Expected:
- La corrida de `ci` disparada por el push y la de `dashboard` terminan en `success` (seguirlas con `gh run watch <id>`). Si alguna falla, se diagnostica con `gh run view --log-failed` antes de tocar nada (`superpowers:systematic-debugging`).
- `curl -sI https://demarojas89.github.io/caudal-lakehouse/` → `200`.

- [ ] **Step 5: Actualizar el estado en el repo.**
  - README: el link al dashboard y la línea de "Estado" sin la frase "todavía no está publicado en GitHub".
  - `CLAUDE.md`: el estado.
  - Las notas: URLs y corridas.

  Commit `docs: repo publicado en GitHub` y `git push`.

---

### Task 6: Prueba en la Mac (la hace el usuario; Claude acompaña)

- [ ] **Step 1: Lista de pasos para el usuario**

```bash
git clone https://github.com/demarojas89/caudal-lakehouse.git && cd caudal-lakehouse
git config user.email "<el mismo email que en esta máquina>"
cp .env.example .env            # completar EIA_API_KEY
sudo bash scripts/setup/configure-hosts.sh
bash scripts/dev/verificar-entorno.sh
uv sync && uv run pytest -q
uv run dbt seed --project-dir transform --profiles-dir transform --target ci && uv run dbt build --project-dir transform --profiles-dir transform --target ci
bash scripts/dev/levantar.sh
uv run ducto run source bcra_tipo_cambio_a3500
bash scripts/dev/bajar.sh
```

- [ ] **Step 2: Lo que falle vuelve como corrección.** El usuario pega el error; se arregla con test primero en una rama, igual que las tasks 2 y 3.

- [ ] **Step 3: Anotar el resultado** en la sección "Prueba en macOS" de `docs/adr/notas-portabilidad.md`: modelo de Mac, chip, versión de macOS, runtime de Docker y qué anduvo. Commit y push.
