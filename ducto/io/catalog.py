"""Catálogo Iceberg REST a partir del perfil."""

from __future__ import annotations

from pyiceberg.catalog import Catalog
from pyiceberg.catalog import load_catalog as _load_catalog

from ducto.config import Profile


def catalog_properties(profile: Profile) -> dict[str, str]:
    """Propiedades de PyIceberg para el catálogo REST del perfil.

    Local: credenciales S3 propias del cliente (ADR-001: sin remote signing). AWS (`sigv4`):
    los pedidos al catálogo se firman con la credential chain del worker y S3 usa esa misma
    cadena, sin endpoint ni claves.
    """
    storage = profile.storage
    props = {
        "uri": profile.catalog.uri,
        "warehouse": profile.catalog.warehouse,
        "s3.region": storage.region,
    }
    if profile.catalog.auth == "sigv4":
        props |= {
            "rest.sigv4-enabled": "true",
            "rest.signing-region": storage.region,
            "rest.signing-name": profile.catalog.signing_name,
        }
        return props
    props["s3.path-style-access"] = "true" if storage.path_style else "false"
    if storage.endpoint:
        props["s3.endpoint"] = storage.endpoint
    if storage.access_key and storage.secret_key:
        props["s3.access-key-id"] = storage.access_key
        props["s3.secret-access-key"] = storage.secret_key
    return props


def load_catalog(profile: Profile) -> Catalog:
    return _load_catalog(profile.catalog.warehouse, type="rest", **catalog_properties(profile))
