# CLAUDE.md — caudal-lakehouse

Proyecto personal de **aprendizaje y portfolio**: framework de datos de punta a punta. Ingesta y egreso **declarativos en YAML** con un motor propio (`ducto`); lakehouse **Iceberg** (MinIO + Lakekeeper); transformaciones **dbt + DuckDB**; orquestación **Airflow 3 vía Astro CLI**; dashboard **Evidence** en GitHub Pages. Caso de uso: producción de petróleo y gas de Argentina valorizada en USD/ARS. Nube futura: AWS.

**Respondé siempre en español.**

## Leer primero

1. Diseño aprobado: `docs/superpowers/specs/2026-12-02-caudal-lakehouse-design.md`
2. Roadmap por fases: `docs/PLAN.md`
3. Plan detallado de la fase en curso: `docs/superpowers/plans/` (el de fecha más reciente)
4. Decisiones tomadas después del diseño: `docs/adr/` (cuando existan)

No reabras decisiones del diseño ni de los ADR sin que el usuario lo pida.

## Estado actual

<!-- Actualizar al cerrar cada tarea o fase. -->
- Diseño y plan de las Fases 0-1 aprobados (2026-12-02).
- Fase 0, Task 1 completa (2026-12-02): repo en `~/projects/caudal-lakehouse`, `uv` + Python 3.12, Astro CLI 1.48, Docker Engine 29.10 en WSL (usuario en grupo `docker`), `.wslconfig` con `memory=8GB` (requiere `wsl --shutdown` para aplicar).
- Fase 0, Task 2 completa: compose local (Silo como MinIO, Lakekeeper 0.15.1), bootstrap idempotente y smoke test. Notas para el ADR-001 en `docs/adr/notas-poc-fase0-1.md`.
- Fase 1, Task 3 completa: bronze con PyIceberg (`poc/bronze.py`). Endpoint S3 único `caudal-minio` (alias en Docker + `/etc/hosts` en WSL); ver notas del ADR.
- Fase 1, Task 4 completa: dbt-duckdb lee bronze y escribe silver en Iceberg (plan A para tablas) con la materialización propia `iceberg_table`. Warehouse sin remote signing ni STS (bug de PyIceberg). Detalle en las notas del ADR.
- Fase 1, Task 5 completa: silver incremental con `merge` (plan A confirmado) y medición con 2021 real (961k filas, segundos, <1,6 GB).
- Proyecto renombrado (2026-12-02): **caudal-lakehouse** (antes `data-mini-framework`), motor y CLI **`ducto`** (antes `dmf`), proyecto dbt en `transform/` (`caudal_transform`), namespace `ducto_meta`, endpoint `caudal-minio`. La PoC (`poc/dbt_poc`) conserva su nombre.
- Fase 1, Task 6 completa: **ADR-001 aceptado, plan A** (`docs/adr/0001-escritura-iceberg.md`). Fases 0 y 1 cerradas.
- Siguiente: escribir el plan detallado de la Fase 2 (núcleo `ducto` + conector `file`) con `superpowers:writing-plans`, según las consecuencias del ADR-001.
- Ejecución: directa con `superpowers:executing-plans`.

## Reglas fijas

- Todo corre **dentro de WSL2 Ubuntu**, en `~/projects/caudal-lakehouse`. Nunca bajo `/mnt/c/...`.
- Python solo vía `uv`, versión fijada en `.python-version` (3.12). Nada de `pip` global.
- **Puertos 8080 y 5432 reservados para Astro CLI.** El compose local usa MinIO `9000`/`9001` y Lakekeeper `8181`. El Postgres de Lakekeeper no se publica.
- **Cero secretos en el repo.** Credenciales en `.env` (ignorado por git). En los YAML, los secretos se referencian como `${secret:NOMBRE}`.
- El endpoint S3 local es `http://caudal-minio:9000` desde todos lados (WSL y contenedores). No usar `localhost:9000` ni `minio:9000`.
- En dbt sobre Iceberg usar `materialized='iceberg_table'`, no `table`: la de dbt-duckdb renombra dentro de una transacción y el catálogo REST no lo soporta.
- **Nada de hosts, puertos ni rutas locales en el código.** Todo sale de variables de entorno o de perfiles de configuración (`local` / `aws`).
- Versiones de imágenes y librerías **fijadas**, nunca `latest`.
- TDD: el test primero, y commits chicos por tarea, como indica el plan.
- No agrandar el alcance de los conectores más allá de la sección 6.3 del diseño.

## Comandos

```bash
uv sync                                   # instalar dependencias
uv run pytest -v                          # tests unitarios
uv run pytest -m integration -v           # integración (requiere el compose local arriba)
uv run ruff check .                       # lint
docker compose -f infra/local/docker-compose.yml --env-file .env up -d   # MinIO + Lakekeeper
bash infra/local/bootstrap.sh             # buckets, warehouse "lake" y namespaces (idempotente)
```

(Los archivos de infra y de Python se crean en la Task 2. Si algún comando todavía no aplica, seguí el plan.)
