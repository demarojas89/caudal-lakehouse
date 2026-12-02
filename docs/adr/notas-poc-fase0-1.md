# Notas de la PoC (fases 0-1) — insumo para el ADR-001

Registro de decisiones y resultados a medida que avanzan las tasks. Se consolida en el ADR-001 (Task 6).

## Versiones fijadas (Task 2, 2026-12-02)

| Componente | Versión |
|---|---|
| Docker Engine (WSL) | 29.10.1, Compose 5.8.1 |
| Astro CLI | 1.48.0 |
| Almacenamiento S3 | `pgsty/silo:RELEASE.2026-11-12T00-00-00Z` |
| Lakekeeper | `quay.io/lakekeeper/catalog:v0.15.1` |
| Postgres de Lakekeeper | `postgres:17.7-alpine` |
| Python | 3.12 (vía `uv`) |
| pyiceberg[pyarrow,s3fs] | 0.12.0 |
| duckdb | 2.0.1 |
| pytest / ruff | 9.2.0 / 0.17.6 |

## Imagen de MinIO: Silo en lugar de `minio/minio`

MinIO dejó de publicar imágenes Docker de la edición comunitaria en octubre de 2025 y el repo open source quedó archivado. La última imagen oficial (`RELEASE.2025-09-07T16-13-09Z`) ya no se puede descargar de los registries consultados y además tiene CVEs sin parchear (p. ej. CVE-2025-62506).

Se usa **Silo** (`pgsty/silo`), fork mantenido de MinIO: mismo binario, misma API S3, mismas variables `MINIO_ROOT_*` e incluye `mc`. Es además lo que usa el ejemplo oficial de Lakekeeper 0.15 y contra lo que Lakekeeper prueba STS. El servicio del compose se sigue llamando `minio`, así que el diseño no cambia: es solo la elección de imagen.

Fuentes: [Dokploy/templates#1012](https://github.com/Dokploy/templates/pull/1012), [Chainguard sobre el cambio de MinIO](https://www.chainguard.dev/unchained/secure-and-free-minio-chainguard-containers), [vonng.com: Silo](https://vonng.com/en/db/silo-is-coming/).

## Convivencia con Astro CLI (Task 2, paso 7)

Resultado: **sin conflicto.** Con el compose local arriba, `astro dev start` (Astro CLI 1.48, proyecto vacío) levantó todo:

- Astro publica `127.0.0.1:8080` (api-server de Airflow 3) y `127.0.0.1:5432` (Postgres de metadata). Además expone la UI vía proxy en `http://<proyecto>.localhost:6563`.
- El compose publica `9000`, `9001` y `8181`. El Postgres de Lakekeeper no publica puertos.
- Con los dos stacks arriba, `python -m poc.smoke` devolvió OK y WSL quedó con ~5 GB disponibles (de 7,5 GB).

## Riesgo abierto para la Task 3

El storage profile del warehouse `lake` usa el endpoint de la red de Docker (`http://minio:9000`). Si Lakekeeper devuelve ese endpoint en la config de la tabla, un cliente que corre en el host (PyIceberg desde WSL) puede intentar usarlo y no resolver `minio`. A verificar al escribir bronze. Alternativas si pasa: que el cliente fuerce `s3.endpoint`, o usar un endpoint que sirva tanto desde el host como desde Docker.
