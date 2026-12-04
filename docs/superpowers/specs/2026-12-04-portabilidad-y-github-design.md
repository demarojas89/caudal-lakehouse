# Portabilidad (Linux, macOS, WSL) y publicación en GitHub: diseño corto

- **Fecha:** 2026-12-04
- **Estado:** aprobado por el autor (2026-12-04)
- **Después:** la documentación (`2026-12-04-documentacion-design.md`), que ya va a poder explicar los tres sistemas

## Intención

1. Que el proyecto se pueda clonar y levantar en **Ubuntu, macOS (también Apple Silicon) y Windows con WSL2**, no solo en WSL. El autor quiere trabajar también desde su Mac, y alguien que llegue desde el portfolio no tiene por qué usar Windows.
2. **Subirlo al GitHub personal del autor**, para sincronizar las dos computadoras y para que se activen la CI y el dashboard en GitHub Pages.

## Lo que hay hoy (relevado el 2026-12-04)

- **Imágenes Docker:** todas existen para `linux/arm64` y `linux/amd64` (Silo, Postgres, Lakekeeper, Astro Runtime `3.4-1`, uv y `python:3.12.16-slim`). Python, dbt, DuckDB y Node no dependen del sistema operativo. El código Python no tiene rutas propias de un sistema operativo.
- **Lo atado a WSL o a GNU:**
  - `scripts/setup/configure-hosts-wsl.sh`: además de agregar `127.0.0.1 caudal-minio` a `/etc/hosts`, toca `/etc/wsl.conf` y usa `sed -i` y `getent`, que en macOS no funcionan igual.
  - `scripts/dev/harlequin.sh`: usa `mktemp --suffix`, que el `mktemp` de macOS no tiene.
  - El README pide "Windows con WSL2" y la memoria se configura en `.wslconfig`.
  - `.env.example` y `CLAUDE.md` hablan solo de WSL.
- **GitHub:**
  - El repo no tiene remote; tiene 96 commits, todos con el email personal del autor.
  - `.env` nunca se commiteó.
  - No hay `gh` ni claves SSH en esta máquina.
  - El dashboard ya espera publicarse en `/caudal-lakehouse` (`dashboard/evidence.config.yaml`).

## Diseño

**Portabilidad**
- `scripts/setup/configure-hosts.sh` reemplaza a `configure-hosts-wsl.sh`. Detecta el sistema:
  - En WSL (`/proc/version` contiene `microsoft`) sigue tocando `/etc/wsl.conf`.
  - En Linux y macOS solo agrega la línea a `/etc/hosts`.
  - Edita sin `sed -i`: escribe a un archivo temporal y lo copia encima.
  - Verifica la resolución con `getent` en Linux y `dscacheutil` en macOS.
  - Sigue siendo idempotente.
- `harlequin.sh`: `mktemp` sin `--suffix`.
- `scripts/setup/install-docker-wsl.sh` queda como está. Es para Ubuntu, en WSL o no; se aclara en el README. En macOS se usa Docker Desktop u OrbStack.
- **`scripts/dev/verificar-entorno.sh`** (nuevo, compatible con el bash 3.2 de macOS). Comprueba y explica qué falta:
  - Docker corriendo, con Compose v2.
  - Memoria asignada a Docker ≥ 7,5 GB (si hay menos, avisa).
  - `uv` y Astro CLI 1.48.
  - Node 22, como opcional.
  - `caudal-minio` → `127.0.0.1`.
  - `.env` presente con sus variables obligatorias.
  - Puertos 8080, 5432, 9000, 9001, 8181 y 8090 libres o usados por el proyecto.

  Sale con código distinto de cero si falta algo obligatorio. `levantar.sh` no lo llama: es una ayuda aparte.
- **Test de portabilidad de los scripts** (`tests/unit/test_scripts_portables.py`, al estilo de `test_sin_hardcoding.py`):
  - Ningún `.sh` del repo usa `sed -i`, `mktemp --`, `readlink -f`, `date -d`, `grep -P`, `declare -A`, `mapfile`/`readarray` ni `${var,,}`.
  - `getent` solo puede aparecer dentro de una rama de Linux.
  - Todos los `.sh` pasan `bash -n`.
- **README:** requisitos por sistema (Ubuntu / macOS / Windows con WSL2), con la memoria para Docker en cada caso: `.wslconfig` en Windows, la configuración de recursos en Docker Desktop u OrbStack en macOS. Arranque con `configure-hosts.sh` y `verificar-entorno.sh`.
- `.env.example` y `CLAUDE.md` dejan de decir "solo WSL". En `CLAUDE.md` la regla pasa a ser: "en Windows, dentro de WSL2 y nunca bajo `/mnt/c`".
- **Prueba en la Mac (la hace el autor):** `git clone`, `configure-hosts.sh`, `verificar-entorno.sh`, `levantar.sh`, una fuente, `dbt build --target ci` y `uv run pytest`. Lo que falle vuelve como corrección. El resultado se anota en las notas.

**Publicación en GitHub**
- Antes del primer push:
  - Escaneo de secretos de **toda la historia** con gitleaks, en una imagen Docker de versión fijada.
  - Revisar que `.gitignore` cubra `.env`, `orchestration/include/caudal/`, `target/`, `logs/` y `node_modules/`.
- Repo `caudal-lakehouse` en la cuenta personal del autor. Remote `origin` y push de `main`.
- Después del push, en GitHub:
  - Settings → Pages → Source: *GitHub Actions*.
  - Verificar que corran la CI (`ci.yml`) y el dashboard (`dashboard.yml`).
- En la Mac: `git clone`, copiar `.env.example` a `.env` y completar la clave de la EIA. El lakehouse se carga en cada máquina por su cuenta; el snapshot del dashboard viaja con git.

## Alternativas descartadas

- **Un `Makefile` o `justfile` en lugar de los scripts:** suma una herramienta y no resuelve las diferencias entre GNU y BSD.
- **Correr las herramientas de desarrollo en un devcontainer:** sería el mismo entorno en todos lados, pero suma una capa sobre Docker en una máquina de 8 GB y cambia el flujo de trabajo del autor.
- **Un job de macOS en la CI:** sin Docker en esos runners solo probaría los tests unitarios, que no tienen nada específico del sistema operativo. Queda para más adelante, si aparece un problema real en Mac.

## Lo que decidió el autor

- Repo **público** (Pages gratis y visible desde el portfolio).
- Los commits **conservan el email personal**: no se reescribe la historia.
- Autenticación con **`gh`** (ya logueado como `demarojas89`, permisos `repo` y `workflow`): Claude crea el repo y hace el push.

## Decisiones de Claude (a revisar)

`verificar-entorno.sh` como ayuda aparte (no bloquea `levantar.sh`), el test de portabilidad por patrones, mantener `install-docker-wsl.sh` sin cambiar el nombre y no sumar macOS a la CI.
