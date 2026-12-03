#!/usr/bin/env bash
# Levanta todo el entorno local: MinIO + Lakekeeper + API simulada (compose), el bootstrap del
# lakehouse y Airflow (Astro CLI). Idempotente.
set -euo pipefail

raiz="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$raiz"

docker compose -f infra/local/docker-compose.yml --env-file .env up -d --build --wait
bash infra/local/bootstrap.sh
bash scripts/orquestacion/preparar.sh
cd orchestration
if astro dev ps 2>/dev/null | grep -q scheduler; then
  astro dev restart --env ../.env
else
  astro dev start --env ../.env
fi
