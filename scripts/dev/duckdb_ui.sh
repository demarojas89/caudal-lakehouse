#!/usr/bin/env bash
# UI web de DuckDB (http://localhost:4213) sobre el lakehouse local, con el catálogo como `lake`.
#
# Uso (desde cualquier lado): bash scripts/dev/duckdb_ui.sh    — Ctrl-C para terminar.
#
# Corre con DuckDB 1.5.6 en un entorno aparte (uvx): la interfaz de ui.duckdb.org no funciona
# con DuckDB 2.0.1, la versión del proyecto. El estado de la UI (ui.db) y las extensiones de
# esta versión viven en un HOME propio, para no mezclarse con los de la 2.0.1.
set -euo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
set -a
# shellcheck disable=SC1091
. "$raiz/.env"
set +a

export AWS_ACCESS_KEY_ID="$S3_ACCESS_KEY"
export AWS_SECRET_ACCESS_KEY="$S3_SECRET_KEY"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}"
export HOME="$HOME/.cache/caudal-lakehouse/duckdb-ui"
mkdir -p "$HOME"

exec uvx --python 3.12 --with duckdb==1.5.6 python "$raiz/scripts/dev/duckdb_ui.py"
