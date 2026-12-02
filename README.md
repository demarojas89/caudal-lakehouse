# data-mini-framework

Framework de datos de punta a punta, como proyecto de aprendizaje y portfolio: ingesta y egreso declarativos en YAML (motor `dmf`), lakehouse Iceberg (MinIO + Lakekeeper), transformaciones dbt + DuckDB, orquestación Airflow 3 (Astro CLI) y dashboard Evidence.

Caso de uso: producción de petróleo y gas de Argentina valorizada en USD/ARS.

## Requisitos

- Windows con WSL2 (Ubuntu) y al menos 8 GB asignados a WSL (`%UserProfile%\.wslconfig`).
- Docker Engine dentro de WSL (`scripts/setup/install-docker-wsl.sh`).
- [`uv`](https://docs.astral.sh/uv/) con Python 3.12.
- Astro CLI.

El repo vive en el filesystem de Linux (`~/projects/data-mini-framework`), nunca bajo `/mnt/c`.

## Arranque

Una sola vez, para que el endpoint S3 local (`dmf-minio`) resuelva también desde WSL:

```bash
sudo bash scripts/setup/configure-hosts-wsl.sh
```

Después:

```bash
cp .env.example .env
uv sync
docker compose -f infra/local/docker-compose.yml --env-file .env up -d
bash infra/local/bootstrap.sh
uv run pytest -v
```

## Documentación

- Diseño: `docs/superpowers/specs/2026-12-02-data-mini-framework-design.md`
- Roadmap: `docs/PLAN.md`
