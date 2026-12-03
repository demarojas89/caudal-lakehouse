"""Propiedades del catálogo Iceberg (PyIceberg) y SQL de DuckDB según el perfil."""

import pytest

from ducto.config import Profile
from ducto.io.catalog import catalog_properties
from ducto.io.gold import lake_attach_sql


def _profile(**catalog) -> Profile:
    local = catalog.get("auth", "none") == "none"
    return Profile.model_validate(
        {
            "name": "t",
            "secrets": {"provider": "env" if local else "aws_secrets_manager"},
            "storage": {
                "region": "us-east-1",
                "landing_bucket": "landing",
                **(
                    {
                        "endpoint": "http://h:9000",
                        "access_key": "ak",
                        "secret_key": "sk",
                        "path_style": True,
                    }
                    if local
                    else {}
                ),
            },
            "catalog": {"uri": "https://cat/iceberg", "warehouse": "wh", **catalog},
        }
    )


def test_local_sin_sigv4_y_con_claves():
    props = catalog_properties(_profile())
    assert props["s3.endpoint"] == "http://h:9000"
    assert props["s3.access-key-id"] == "ak"
    assert props["s3.path-style-access"] == "true"
    assert not [k for k in props if "sigv4" in k or "signing" in k]


def test_aws_firma_con_glue_y_sin_claves():
    props = catalog_properties(_profile(auth="sigv4"))
    assert props["rest.sigv4-enabled"] == "true"
    assert props["rest.signing-region"] == "us-east-1"
    assert props["rest.signing-name"] == "glue"
    assert props["uri"] == "https://cat/iceberg"
    assert props["warehouse"] == "wh"
    assert "s3.endpoint" not in props
    assert "s3.access-key-id" not in props


def test_aws_s3tables():
    props = catalog_properties(_profile(auth="sigv4", signing_name="s3tables"))
    assert props["rest.signing-name"] == "s3tables"


def test_signing_name_desconocido_es_invalido():
    with pytest.raises(ValueError, match="signing_name"):
        _profile(auth="sigv4", signing_name="execute-api")


def test_duckdb_local():
    sql, args = lake_attach_sql(_profile())
    texto = " ".join(sql)
    assert "authorization_type none" in texto
    assert "credential_chain" not in texto
    assert "ak" in args and "h:9000" in args


def test_duckdb_aws_glue():
    sql, args = lake_attach_sql(_profile(auth="sigv4"))
    texto = " ".join(sql)
    assert "load aws" in texto
    assert "provider credential_chain" in texto
    assert "endpoint_type glue, secret ducto_s3" in texto
    assert "authorization_type none" not in texto
    assert "ak" not in args
    assert "'wh'" in texto


def test_duckdb_aws_s3tables():
    sql, _ = lake_attach_sql(_profile(auth="sigv4", signing_name="s3tables"))
    assert "endpoint_type s3_tables" in " ".join(sql)


def test_sigv4_con_endpoint_s3_es_invalido():
    with pytest.raises(ValueError, match="endpoint"):
        Profile.model_validate(
            {
                "name": "t",
                "secrets": {"provider": "aws_secrets_manager"},
                "storage": {"region": "r", "landing_bucket": "b", "endpoint": "https://vpce"},
                "catalog": {"uri": "u", "warehouse": "w", "auth": "sigv4"},
            }
        )
