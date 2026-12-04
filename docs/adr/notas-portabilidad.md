# Notas — portabilidad (Linux, macOS, WSL) y publicación en GitHub

Registro de decisiones y resultados ([diseño](../superpowers/specs/2026-12-04-portabilidad-y-github-design.md), [plan](../superpowers/plans/2026-12-04-portabilidad-y-github.md)). Se ejecutó el 2026-12-04.

## Qué cambió

- **`scripts/setup/configure-hosts.sh`** reemplaza a `configure-hosts-wsl.sh`:
  - Detecta el sistema (`uname -s` y `/proc/version`). En WSL además asegura `generateHosts = false` en `/etc/wsl.conf`.
  - Edita sin `sed -i`: escribe a un temporal y lo vuelca con `cat`.
  - Si `caudal-minio` ya apunta a otra IP, no toca nada y sale con 1.
  - Para los tests acepta `CAUDAL_OS`, `CAUDAL_HOSTS_FILE` y `CAUDAL_WSL_CONF`.
- **`scripts/dev/verificar-entorno.sh`** (nuevo): una línea `OK` / `AVISO` / `FALTA` por chequeo (Docker, `docker compose`, memoria de Docker, `uv`, Astro, Node, `caudal-minio`, `.env` contra `.env.example` y puertos). Sale con 1 si algo falta. No cambia nada.
- **`scripts/dev/harlequin.sh`:** `mktemp` sin `--suffix`, que el de macOS no tiene. Harlequin lee el archivo de inicio por su ruta, sin mirar la extensión.
- **`mock_api/requirements.txt`:** todas las dependencias fijadas, transitivas incluidas, con las versiones de `uv.lock`. Al reconstruir la imagen entró `opentelemetry-api` 1.46.0, que rompe FastAPI 0.165: `/health` daba 500 y el contenedor quedaba `unhealthy`. Lo cubre `tests/unit/test_mock_api_requirements.py`.
- **README:** requisitos por sistema y arranque con `configure-hosts.sh` y `verificar-entorno.sh`. `.env.example`, `CLAUDE.md` y el encabezado de `install-docker-wsl.sh` dejan de decir "solo WSL".

## Decisiones tomadas durante la ejecución

1. **`verificar-entorno.sh` es una ayuda aparte**: `levantar.sh` no lo llama. *Costo si es incorrecto:* quien no lo corra ve el error recién al levantar.
2. **"Compose v2" = el plugin `docker compose`**, en cualquier versión (en esta máquina es la v5.8.1). Lo que se descarta es el `docker-compose` v1. *Costo:* ninguno práctico.
3. **Puertos publicados en rango:** Docker informa MinIO como `0.0.0.0:9000-9001->9000-9001/tcp`, y la primera versión los marcaba como "ajenos". El verificador lee los rangos. *Costo:* ninguno.
4. **El test de portabilidad es por patrones**: rechaza `sed -i`, `mktemp --`, `readlink -f`, `date -d`, `grep -P`, `declare -A`, `mapfile`/`readarray` y `${var,,}`, y exige que `getent` aparezca solo en `configure-hosts.sh`. Además se verificó a mano la sintaxis de los scripts y el funcionamiento de `configure-hosts.sh` con la imagen `bash:3.2`, que trae el `awk` de busybox. *Costo:* un comando de GNU que no está en la lista pasaría; la prueba en la Mac lo mostraría.
5. **`install-docker-wsl.sh` conserva el nombre.** Sirve en Ubuntu con o sin WSL (repo oficial de Docker y systemd), y así lo dicen su encabezado y el README.
6. **El `/etc/hosts` real de esta máquina no se tocó**: `sudo` pide contraseña. El script se corrió sobre copias de `/etc/hosts` y `/etc/wsl.conf`, con detección automática: detectó WSL e informó "ya estaba" en los dos.
7. **macOS no se suma a la CI:** sin Docker en esos runners solo correrían los tests unitarios, que no tienen nada propio del sistema operativo.

## Publicación en GitHub

Pendiente (Task 5 del plan).

## Prueba en macOS

Pendiente (Task 6 del plan; la hace el autor en su Mac).
