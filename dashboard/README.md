# dashboard/ — Evidence

Dashboard estático (Evidence 40.1.8) con cuatro páginas: producción, valorización, declinación y salud del pipeline. GitHub Pages no tiene acceso al lakehouse, así que el sitio se construye desde un **snapshot agregado** de gold (Parquet, ~170 KiB) versionado en `sources/caudal/data/`. El snapshot se actualiza **a mano**: el pipeline nunca escribe en git.

Requisitos: Node 22 (probado con 22.23.5) y, para actualizar el snapshot, el compose local arriba con gold construido.

## Actualizar el snapshot

Desde la raíz del repo:

```bash
set -a && . ./.env && set +a
uv run python -m scripts.dashboard.snapshot          # escribe dashboard/sources/caudal/data/*.parquet
git add dashboard/sources/caudal/data && git commit -m "data(dashboard): snapshot AAAA-MM-DD"
```

Si falta un modelo gold (por ejemplo la valorización sin la clave de la EIA), el comando falla y no toca los archivos anteriores.

## Ver en local

```bash
cd dashboard
npm ci
npm run sources        # carga el snapshot
npm run dev            # http://localhost:3000/caudal-lakehouse/
npm run build:strict   # sitio estático en build/ (usa ~3 GB de RAM: no correrlo junto con dbt o Airflow)
```

## Publicar

El workflow `.github/workflows/dashboard.yml` construye y publica en GitHub Pages con cada push a `main` que toque `dashboard/`. Una sola vez, en el repo de GitHub: *Settings → Pages → Source: GitHub Actions*. El sitio queda en `https://<usuario>.github.io/caudal-lakehouse/`; si el repo tiene otro nombre, cambiar `deployment.basePath` en `evidence.config.yaml`.

## Estructura

- `sources/caudal/`: fuente DuckDB en memoria; cada `.sql` lee un Parquet del snapshot. Las consultas del snapshot están en `scripts/dashboard/snapshot.py` (`CONSULTAS`), y `tests/scripts/test_dashboard.py` verifica que coincidan con la fuente y con las tablas que usan las páginas.
- `pages/`: Markdown + SQL de Evidence.
