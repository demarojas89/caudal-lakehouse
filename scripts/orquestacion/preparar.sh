#!/usr/bin/env bash
# Copia a orchestration/include/caudal/ lo que la imagen de Airflow necesita del repo:
# el wheel de ducto, el lock de dependencias y los directorios pipelines/, profiles/, transform/.
# Idempotente. En desarrollo, Astro monta include/: un YAML nuevo + este script crea un DAG
# sin reconstruir la imagen (ducto o dependencias nuevas sí requieren `astro dev restart`).
set -euo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
destino="$raiz/orchestration/include/caudal"
cd "$raiz"

mkdir -p "$destino"
rm -rf "$destino/dist"
uv build --wheel -q -o "$destino/dist"
uv export --frozen --no-dev --no-hashes --no-emit-project -q -o "$destino/requirements.lock"

for dir in pipelines profiles transform; do
  rsync -a --delete \
    --exclude target/ --exclude logs/ --exclude dbt_packages/ --exclude .user.yml \
    "$raiz/$dir/" "$destino/$dir/"
done

echo "preparado: $destino"
