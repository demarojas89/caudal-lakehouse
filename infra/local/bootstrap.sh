#!/usr/bin/env bash
# Bootstrap idempotente de la infra local:
#   1. buckets en el almacenamiento S3
#   2. bootstrap de Lakekeeper
#   3. warehouse Iceberg sobre s3://warehouse/
#   4. namespaces bronze, silver, gold y ducto_meta
# Requiere el compose local arriba. Se puede correr las veces que haga falta.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
COMPOSE_FILE="$REPO_ROOT/infra/local/docker-compose.yml"
ENV_FILE="${ENV_FILE:-$REPO_ROOT/.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: no existe $ENV_FILE (copiá .env.example a .env)" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

for var in S3_ACCESS_KEY S3_SECRET_KEY S3_ENDPOINT S3_REGION ICEBERG_CATALOG_URI ICEBERG_WAREHOUSE; do
  if [[ -z "${!var:-}" ]]; then
    echo "ERROR: falta la variable $var en $ENV_FILE" >&2
    exit 1
  fi
done

BUCKETS=(landing landing-drop warehouse partner-exports)
NAMESPACES=(bronze silver gold ducto_meta)
WAREHOUSE_BUCKET=warehouse
LAKEKEEPER_URL="${ICEBERG_CATALOG_URI%/catalog}"

compose() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

# Devuelve el código HTTP y deja el cuerpo en $BODY_FILE.
BODY_FILE="$(mktemp)"
trap 'rm -f "$BODY_FILE"' EXIT
http() {
  local method="$1" url="$2" data="${3:-}"
  local args=(-sS -o "$BODY_FILE" -w '%{http_code}' -X "$method" "$url" -H 'Content-Type: application/json')
  [[ -n "$data" ]] && args+=(--data "$data")
  curl "${args[@]}"
}
fail() { echo "ERROR: $1 (HTTP $2): $(cat "$BODY_FILE")" >&2; exit 1; }

echo "==> Esperando a Lakekeeper en $LAKEKEEPER_URL"
for _ in $(seq 1 30); do
  curl -sf "$LAKEKEEPER_URL/health" >/dev/null 2>&1 && break
  sleep 2
done
curl -sf "$LAKEKEEPER_URL/health" >/dev/null || { echo "ERROR: Lakekeeper no responde en $LAKEKEEPER_URL" >&2; exit 1; }

echo "==> Buckets"
compose exec -T minio sh -c "mc alias set local http://localhost:9000 \"\$MINIO_ROOT_USER\" \"\$MINIO_ROOT_PASSWORD\" >/dev/null"
for b in "${BUCKETS[@]}"; do
  compose exec -T minio mc mb --ignore-existing "local/$b"
done

echo "==> Bootstrap de Lakekeeper"
code=$(http GET "$LAKEKEEPER_URL/management/v1/info")
[[ "$code" == 200 ]] || fail "no se pudo leer /management/v1/info" "$code"
if python3 -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1]))["bootstrapped"] else 1)' "$BODY_FILE"; then
  echo "ya estaba hecho"
else
  code=$(http POST "$LAKEKEEPER_URL/management/v1/bootstrap" '{"accept-terms-of-use": true}')
  [[ "$code" =~ ^20[0-9]$ ]] || fail "falló el bootstrap" "$code"
  echo "listo"
fi

echo "==> Warehouse '$ICEBERG_WAREHOUSE'"
# Storage profile: los clientes (PyIceberg, DuckDB) usan sus propias credenciales S3.
# Sin STS ni remote signing: el remote signing de PyIceberg 0.12 tiene una condición de
# carrera (pedidos sin firmar → 403 intermitentes); ver docs/adr/notas-poc-fase0-1.md.
storage=$(python3 - <<PY
import json, os
print(json.dumps({
    "storage-profile": {
        "type": "s3",
        "bucket": "$WAREHOUSE_BUCKET",
        "endpoint": os.environ["S3_ENDPOINT"],
        "region": os.environ["S3_REGION"],
        "path-style-access": True,
        "flavor": "s3-compat",
        "sts-enabled": False,
        "remote-signing-enabled": False,
    },
    "storage-credential": {
        "type": "s3",
        "credential-type": "access-key",
        "access-key-id": os.environ["S3_ACCESS_KEY"],
        "secret-access-key": os.environ["S3_SECRET_KEY"],
    },
}))
PY
)
code=$(http GET "$LAKEKEEPER_URL/management/v1/warehouse")
[[ "$code" == 200 ]] || fail "no se pudo listar los warehouses" "$code"
warehouse_id=$(python3 -c 'import json,sys; ws=json.load(open(sys.argv[1]))["warehouses"]; print(next((w["id"] for w in ws if w["name"]==sys.argv[2]), ""))' "$BODY_FILE" "$ICEBERG_WAREHOUSE")
if [[ -n "$warehouse_id" ]]; then
  # Ya existe: se reaplica el storage profile para que los cambios de config tomen efecto.
  code=$(http POST "$LAKEKEEPER_URL/management/v1/warehouse/$warehouse_id/storage" "$storage")
  [[ "$code" =~ ^20[0-9]$ ]] || fail "no se pudo actualizar el storage del warehouse" "$code"
  echo "ya existía (storage profile actualizado)"
else
  payload=$(python3 -c 'import json,sys,os; d=json.loads(sys.argv[1]); d["warehouse-name"]=os.environ["ICEBERG_WAREHOUSE"]; print(json.dumps(d))' "$storage")
  code=$(http POST "$LAKEKEEPER_URL/management/v1/warehouse" "$payload")
  [[ "$code" =~ ^20[0-9]$ ]] || fail "no se pudo crear el warehouse" "$code"
  echo "creado"
fi

echo "==> Namespaces"
code=$(http GET "$ICEBERG_CATALOG_URI/v1/config?warehouse=$ICEBERG_WAREHOUSE")
[[ "$code" == 200 ]] || fail "no se pudo leer la config del catálogo" "$code"
prefix=$(python3 -c 'import json,sys; c=json.load(open(sys.argv[1])); print({**c.get("defaults",{}), **c.get("overrides",{})}["prefix"])' "$BODY_FILE")
for ns in "${NAMESPACES[@]}"; do
  code=$(http POST "$ICEBERG_CATALOG_URI/v1/$prefix/namespaces" "{\"namespace\": [\"$ns\"]}")
  case "$code" in
    200) echo "$ns: creado" ;;
    409) echo "$ns: ya existía" ;;
    *) fail "no se pudo crear el namespace $ns" "$code" ;;
  esac
done

echo "==> Bootstrap completo"
