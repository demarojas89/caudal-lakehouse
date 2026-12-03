#!/usr/bin/env bash
# Baja todo el entorno local: Airflow (Astro CLI) y el compose (MinIO, Lakekeeper, API simulada).
# Por defecto conserva los datos (lakehouse, catálogo, metadata de Airflow) y solo libera memoria.
#
#   bash scripts/dev/bajar.sh                  # apaga todo, los datos quedan
#   bash scripts/dev/bajar.sh --borrar-datos   # además borra los volúmenes: el lakehouse entero
#
# Volver a levantar: bash scripts/dev/levantar.sh (con --borrar-datos hay que recargar las fuentes).
set -euo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$raiz"

borrar=false
case "${1:-}" in
  "") ;;
  --borrar-datos) borrar=true ;;
  -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  *) echo "opción desconocida: $1 (ver --help)" >&2; exit 2 ;;
esac

if $borrar; then
  echo "Esto borra los volúmenes: todo el lakehouse (bronze, silver, gold, ducto_meta),"
  echo "el catálogo de Lakekeeper y la metadata de Airflow. Recargar la producción lleva tiempo."
  read -r -p "Escribí 'borrar' para confirmar: " respuesta
  if [ "$respuesta" != "borrar" ]; then
    echo "Cancelado: no se borró nada."
    exit 1
  fi
fi

echo "== Airflow (Astro)"
(
  cd orchestration
  if $borrar; then
    astro dev kill   # contenedores y volúmenes (Postgres de Airflow)
  else
    astro dev stop
  fi
) || echo "   (Airflow no estaba arriba o Astro no respondió; sigo)"

echo "== Compose local (MinIO, Lakekeeper, API simulada)"
if $borrar; then
  docker compose -f infra/local/docker-compose.yml --env-file .env down -v --remove-orphans
else
  docker compose -f infra/local/docker-compose.yml --env-file .env down --remove-orphans
fi

echo "Listo. Contenedores que siguen corriendo:"
docker ps --format '  {{.Names}}' | grep -E "caudal" || echo "  ninguno del proyecto"
