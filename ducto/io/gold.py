"""Conexión DuckDB al lakehouse; la usa el snapshot del dashboard.

El catálogo Iceberg se adjunta como `lake` (igual que en `transform/profiles.yml`).
"""

from __future__ import annotations

import duckdb

from ducto.config import Profile
from ducto.errors import SourceError

CATALOG_ALIAS = "lake"


_ENDPOINT_TYPES = {"glue": "glue", "s3tables": "s3_tables"}


def lake_attach_sql(profile: Profile) -> tuple[list[str], list]:
    """Sentencias de DuckDB para adjuntar el catálogo del perfil como `lake`.

    Devuelve las sentencias y los parámetros de la que crea el secreto S3 (la segunda).
    Local: secreto con claves y endpoint, catálogo REST sin auth. AWS (`sigv4`): secreto con
    la credential chain y `endpoint_type` de Glue o S3 Tables (DuckDB firma solo).
    """
    storage = profile.storage
    catalog = profile.catalog
    if catalog.auth == "sigv4":
        return [
            "install httpfs; load httpfs; install iceberg; load iceberg; install aws; load aws;",
            "create secret ducto_s3 (type s3, provider credential_chain, region ?)",
            f"attach {_literal(catalog.warehouse)} as {CATALOG_ALIAS} (type iceberg, "
            f"endpoint_type {_ENDPOINT_TYPES[catalog.signing_name]}, secret ducto_s3)",
        ], [storage.region]
    secret = ["type s3", "region ?"]
    args: list = [storage.region]
    if storage.access_key and storage.secret_key:
        secret += ["key_id ?", "secret ?"]
        args += [storage.access_key, storage.secret_key]
    if storage.endpoint:
        scheme, _, host = storage.endpoint.partition("://")
        secret += ["endpoint ?", "use_ssl ?"]
        args += [host, scheme == "https"]
    if storage.path_style:
        secret.append("url_style 'path'")
    return [
        "install httpfs; load httpfs; install iceberg; load iceberg;",
        f"create secret ducto_s3 ({', '.join(secret)})",
        f"attach {_literal(catalog.warehouse)} as {CATALOG_ALIAS} (type iceberg, "
        f"endpoint {_literal(catalog.uri)}, authorization_type none, "
        "access_delegation_mode none)",
    ], args


def connect_lake(profile: Profile) -> duckdb.DuckDBPyConnection:
    """DuckDB con el catálogo Iceberg del perfil adjunto como `lake`."""
    statements, secret_args = lake_attach_sql(profile)
    con = duckdb.connect()
    try:
        con.execute(statements[0])
        con.execute(statements[1], secret_args)
        con.execute(statements[2])
    except duckdb.Error as e:
        con.close()
        raise SourceError(f"no se pudo adjuntar el catálogo en {profile.catalog.uri}: {e}") from e
    return con


def _literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
