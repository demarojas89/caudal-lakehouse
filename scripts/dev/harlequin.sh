#!/usr/bin/env bash
# IDE SQL en la terminal (Harlequin) sobre el lakehouse local: DuckDB con el catálogo Iceberg
# adjunto como `lake`. Usa la misma versión de DuckDB que el proyecto, sin instalar nada global.
#
# Uso (desde cualquier lado): bash scripts/dev/harlequin.sh
#
# Las claves de S3 no se escriben en disco: viajan como AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY
# en el entorno de Harlequin y DuckDB las toma con `provider credential_chain`. El init temporal
# solo lleva endpoint, región y el attach del catálogo.
set -euo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
set -a
# shellcheck disable=SC1091
. "$raiz/.env"
set +a

export AWS_ACCESS_KEY_ID="$S3_ACCESS_KEY"
export AWS_SECRET_ACCESS_KEY="$S3_SECRET_KEY"

host="${S3_ENDPOINT#*://}"
ssl=false
[[ "$S3_ENDPOINT" == https://* ]] && ssl=true

init="$(mktemp "${TMPDIR:-/tmp}/caudal-harlequin.XXXXXX")"
trap 'rm -f "$init"' EXIT
cat > "$init" <<SQL
install httpfs; load httpfs;
install iceberg; load iceberg;
create secret s3 (type s3, provider credential_chain, chain 'env', region '$S3_REGION',
  endpoint '$host', use_ssl $ssl, url_style 'path');
attach '$ICEBERG_WAREHOUSE' as lake (type iceberg, endpoint '$ICEBERG_CATALOG_URI',
  authorization_type none, access_delegation_mode none);
SQL

uvx --python 3.12 --from harlequin==2.18.0 --with duckdb==2.0.1 \
  harlequin --init-path "$init" "$@"
