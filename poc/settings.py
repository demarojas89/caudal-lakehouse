"""Configuración de la PoC: todo sale de variables de entorno, nada embebido en el código."""

from __future__ import annotations

import os
from dataclasses import dataclass

from pyiceberg.catalog import Catalog
from pyiceberg.catalog import load_catalog as _load_catalog

_ENV_VARS = {
    "s3_endpoint": "S3_ENDPOINT",
    "s3_access_key": "S3_ACCESS_KEY",
    "s3_secret_key": "S3_SECRET_KEY",
    "s3_region": "S3_REGION",
    "catalog_uri": "ICEBERG_CATALOG_URI",
    "warehouse": "ICEBERG_WAREHOUSE",
}


@dataclass(frozen=True)
class Settings:
    s3_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_region: str
    catalog_uri: str
    warehouse: str

    @classmethod
    def from_env(cls) -> Settings:
        """Lee la configuración del entorno. Lanza KeyError con la variable faltante."""
        values = {}
        for field, var in _ENV_VARS.items():
            value = os.environ.get(var)
            if not value:
                raise KeyError(var)
            values[field] = value
        return cls(**values)


def load_catalog(settings: Settings) -> Catalog:
    """Catálogo Iceberg REST (Lakekeeper) con acceso S3 path-style."""
    return _load_catalog(
        settings.warehouse,
        type="rest",
        uri=settings.catalog_uri,
        warehouse=settings.warehouse,
        **{
            "s3.endpoint": settings.s3_endpoint,
            "s3.access-key-id": settings.s3_access_key,
            "s3.secret-access-key": settings.s3_secret_key,
            "s3.region": settings.s3_region,
            "s3.path-style-access": "true",
        },
    )
