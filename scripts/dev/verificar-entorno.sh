#!/usr/bin/env bash
# Revisa que la máquina tenga lo necesario para levantar caudal-lakehouse (Linux, macOS o WSL)
# y dice qué hacer con lo que falte. No cambia nada.
#
#   bash scripts/dev/verificar-entorno.sh
#
# Cada línea empieza con OK, AVISO (funciona, pero conviene mirarlo) o FALTA (hay que
# resolverlo). Sale con código 1 si algo falta. CAUDAL_ENV_FILE cambia el .env revisado.
set -uo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
ENV_FILE="${CAUDAL_ENV_FILE:-$raiz/.env}"
MEMORIA_MINIMA=8053063680   # 7,5 GiB: lo que queda visible de 8 GB asignados a Docker
PUERTOS="8080 5432 9000 9001 8181 8090"
faltas=0

ok() { echo "OK $1"; }
aviso() { echo "AVISO $1: $2"; }
falta() {
  echo "FALTA $1: $2"
  faltas=$((faltas + 1))
}
hay() { command -v "$1" > /dev/null 2>&1; }

# Docker
if hay docker && docker info > /dev/null 2>&1; then
  ok "docker"
  if docker compose version > /dev/null 2>&1; then
    ok "docker compose"
  else
    falta "docker compose" "falta el plugin 'docker compose' (viene con Docker Desktop, OrbStack y docker-compose-plugin)"
  fi
  memoria="$(docker info --format '{{.MemTotal}}' 2> /dev/null || echo 0)"
  if [ "${memoria:-0}" -ge "$MEMORIA_MINIMA" ] 2> /dev/null; then
    ok "memoria de Docker"
  else
    gib="$(awk -v b="${memoria:-0}" 'BEGIN { printf "%.1f", b / 1073741824 }')"
    aviso "memoria de Docker" "Docker tiene ${gib} GiB; se recomiendan 8 GB (Windows: memory=8GB en .wslconfig; macOS: recursos de Docker Desktop u OrbStack)"
  fi
else
  falta "docker" "Docker no está instalado o no responde (Ubuntu: scripts/setup/install-docker-wsl.sh; macOS: Docker Desktop u OrbStack)"
fi

# uv y Python
if hay uv; then
  ok "uv"
else
  falta "uv" "instalar uv: https://docs.astral.sh/uv/ (macOS: brew install uv)"
fi

# Astro CLI
if hay astro; then
  version="$(astro version 2> /dev/null | awk '/Version/ { print $NF }')"
  case "$version" in
    1.48.*) ok "astro" ;;
    *) aviso "astro" "Astro CLI ${version:-desconocida}; el proyecto está probado con 1.48" ;;
  esac
else
  falta "astro" "instalar Astro CLI 1.48: https://www.astronomer.io/docs/astro/cli/install-cli (macOS: brew install astro)"
fi

# Node (solo para el dashboard)
if hay node; then
  case "$(node --version 2> /dev/null)" in
    v22.*) ok "node" ;;
    *) aviso "node" "Node $(node --version 2> /dev/null); el dashboard usa Node 22 (opcional)" ;;
  esac
else
  aviso "node" "sin Node: solo hace falta para el dashboard (Node 22)"
fi

# caudal-minio → 127.0.0.1
ip=""
if hay uv; then
  ip="$(uv run --no-project python -c "import socket; print(socket.gethostbyname('caudal-minio'))" 2> /dev/null)"
fi
if [ "$ip" = "127.0.0.1" ]; then
  ok "caudal-minio"
else
  falta "caudal-minio" "no resuelve a 127.0.0.1 (${ip:-sin respuesta}): correr sudo bash scripts/setup/configure-hosts.sh"
fi

# .env con las claves de .env.example
valor() { grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | tr -d "\"'"; }
if [ ! -f "$ENV_FILE" ]; then
  falta ".env" "no existe $ENV_FILE: cp .env.example .env y completarlo"
else
  vacias=""
  for clave in $(grep -E '^[A-Za-z_][A-Za-z0-9_]*=' "$raiz/.env.example" | cut -d= -f1); do
    case "$clave" in
      EIA_API_KEY | CAUDAL_DBT_EXCLUDE) continue ;;
    esac
    [ -n "$(valor "$clave")" ] || vacias="$vacias $clave"
  done
  if [ -n "$vacias" ]; then
    falta ".env" "faltan o están vacías:$vacias (ver .env.example)"
  elif [ -z "$(valor EIA_API_KEY)" ]; then
    aviso ".env" "EIA_API_KEY vacía: todo funciona menos la valorización (dejar CAUDAL_DBT_EXCLUDE=tag:eia+)"
  else
    ok ".env"
  fi
fi

# Puertos: libres o publicados por un contenedor del proyecto. El compose se llama caudal-local y
# Astro caudal-lakehouse_<hash>: los dos empiezan con "caudal". Otro contenedor (el Postgres de otro
# proyecto, por ejemplo) impediría levantar el nuestro.
publicados=""
if hay docker; then
  publicados="$(docker ps --format '{{.Names}} {{.Ports}}' 2> /dev/null | grep '^caudal')"
fi
# Docker informa "0.0.0.0:9000->9000/tcp" o, si son seguidos, "0.0.0.0:9000-9001->9000-9001/tcp".
publicado() {
  echo "$publicados" | awk -v p="$1" '
    {
      while (match($0, /:[0-9]+(-[0-9]+)?->/)) {
        n = split(substr($0, RSTART + 1, RLENGTH - 3), r, "-")
        if (p + 0 >= r[1] + 0 && p + 0 <= r[n] + 0) encontrado = 1
        $0 = substr($0, RSTART + RLENGTH)
      }
    }
    END { exit !encontrado }'
}
for puerto in $PUERTOS; do
  if (exec 3<> "/dev/tcp/127.0.0.1/$puerto") 2> /dev/null; then
    if publicado "$puerto"; then
      ok "puerto $puerto"
    else
      aviso "puerto $puerto" "lo usa otro proceso o un contenedor ajeno al proyecto; hay que liberarlo"
    fi
  else
    ok "puerto $puerto"
  fi
done

if [ "$faltas" -gt 0 ]; then
  echo "Faltan $faltas cosas: resolverlas antes de bash scripts/dev/levantar.sh"
  exit 1
fi
echo "Listo para bash scripts/dev/levantar.sh"
