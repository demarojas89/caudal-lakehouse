"""Smoke test de la infra local: almacenamiento S3 y catálogo Lakekeeper.

Uso: uv run python -m poc.smoke
"""

from __future__ import annotations

import sys

from pyarrow import fs

from poc.settings import Settings, load_catalog

EXPECTED_NAMESPACES = {"bronze", "silver", "gold", "ducto_meta"}
WAREHOUSE_BUCKET = "warehouse"


def _error(msg: str) -> int:
    print(f"ERROR: {msg}", file=sys.stderr)
    return 1


def main() -> int:
    try:
        settings = Settings.from_env()
    except KeyError as exc:
        return _error(f"falta la variable de entorno {exc.args[0]} (revisá .env)")

    try:
        s3 = fs.S3FileSystem(
            endpoint_override=settings.s3_endpoint,
            access_key=settings.s3_access_key,
            secret_key=settings.s3_secret_key,
            region=settings.s3_region,
            force_virtual_addressing=False,
            connect_timeout=3,
            request_timeout=5,
        )
        info = s3.get_file_info(WAREHOUSE_BUCKET)
    except Exception as exc:  # noqa: BLE001 - se informa sin traceback
        return _error(
            f"no se pudo conectar al almacenamiento S3 (MinIO) en {settings.s3_endpoint}: "
            f"{exc}. Revisá S3_ENDPOINT y las credenciales S3_*."
        )
    if info.type != fs.FileType.Directory:
        return _error(
            f"el bucket '{WAREHOUSE_BUCKET}' no existe en MinIO; "
            "corré infra/local/bootstrap.sh"
        )

    try:
        catalog = load_catalog(settings)
        found = {ns[0] for ns in catalog.list_namespaces()}
    except Exception as exc:  # noqa: BLE001 - se informa sin traceback
        return _error(
            f"no se pudo consultar el catálogo Lakekeeper en {settings.catalog_uri} "
            f"(warehouse '{settings.warehouse}'): {type(exc).__name__}. "
            "Revisá ICEBERG_CATALOG_URI e ICEBERG_WAREHOUSE."
        )

    missing = EXPECTED_NAMESPACES - found
    if missing:
        return _error(
            f"faltan namespaces en Lakekeeper: {sorted(missing)}; corré infra/local/bootstrap.sh"
        )

    print(f"OK: MinIO y Lakekeeper responden; namespaces: {sorted(found)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
