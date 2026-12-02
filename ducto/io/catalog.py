"""Catálogo Iceberg REST a partir del perfil."""

from __future__ import annotations

from pyiceberg.catalog import Catalog
from pyiceberg.catalog import load_catalog as _load_catalog

from ducto.config import Profile
from ducto.errors import ConfigError


def load_catalog(profile: Profile) -> Catalog:
    """Catálogo REST con las credenciales S3 propias del cliente (ADR-001: sin remote signing)."""
    if profile.catalog.auth == "sigv4":
        raise ConfigError("la autenticación sigv4 del catálogo se implementa en la fase de nube")
    storage = profile.storage
    props = {
        "uri": profile.catalog.uri,
        "warehouse": profile.catalog.warehouse,
        "s3.region": storage.region,
        "s3.path-style-access": "true" if storage.path_style else "false",
    }
    if storage.endpoint:
        props["s3.endpoint"] = storage.endpoint
    if storage.access_key and storage.secret_key:
        props["s3.access-key-id"] = storage.access_key
        props["s3.secret-access-key"] = storage.secret_key
    return _load_catalog(profile.catalog.warehouse, type="rest", **props)
