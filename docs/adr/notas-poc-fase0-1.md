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

## Endpoint S3 único: `dmf-minio` (Task 3, 2026-12-02)

**Problema.** El riesgo anotado en la Task 2 se confirmó. Lakekeeper devuelve en la config de cada tabla el `s3.endpoint` del storage profile del warehouse (con cualquier valor de `X-Iceberg-Access-Delegation`), y PyIceberg lo aplica por encima de la config del cliente (`{**config del cliente, **config del servidor}`). Con el endpoint `http://minio:9000`, los clientes que corren en WSL fallaban con `EndpointConnectionError`, porque ese nombre solo existe en la red de Docker.

**Opciones evaluadas.**

| Opción | WSL | Compose | Airflow en contenedores | Comentario |
|---|---|---|---|---|
| A. Nombre único resoluble en WSL y en Docker | ✅ | ✅ | ✅ | Requiere un setup con sudo, una vez |
| B. Lakekeeper en la red de MinIO, endpoint `localhost:9000` | ✅ | ✅ | ❌ | Se rompe en la fase de orquestación |
| C. Pisar `s3.endpoint` en cada cliente | ✅ | ✅ | ✅ | Lógica de entorno en el código, un parche por cliente |
| D. Desarrollo dentro de un contenedor | ✅ | ✅ | ✅ | Cambia el flujo de trabajo (loop más lento) |

**Decisión: A.**
- El servicio MinIO tiene el alias de red `dmf-minio`.
- En WSL, `scripts/setup/configure-hosts-wsl.sh` agrega `127.0.0.1 dmf-minio` a `/etc/hosts` y pone `generateHosts=false` en `/etc/wsl.conf`.
- `S3_ENDPOINT=http://dmf-minio:9000` es el único endpoint: lo usan los clientes y también el storage profile del warehouse. Desaparece `LAKEKEEPER_S3_ENDPOINT`.
- El catálogo sigue siendo la fuente de verdad sobre dónde viven los datos, igual que en AWS, donde el endpoint de S3 es un DNS público y el problema no existe.
- Para la fase de orquestación, los contenedores de Astro tienen que unirse a la red del compose para resolver `dmf-minio`.

Nota: `signer.uri` sale del `Host` del request (`http://localhost:8181/catalog/` desde WSL), así que no tiene el mismo problema.
