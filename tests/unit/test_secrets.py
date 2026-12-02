import pytest

from ducto.errors import ConfigError
from ducto.secrets import EnvSecretResolver, check_placeholders, get_resolver, interpolate

ENV = {"S3_ENDPOINT": "http://h:1", "S3_SECRET_KEY": "s3cr3t"}


def test_interpola_env_y_secret():
    r = EnvSecretResolver(ENV)
    assert interpolate("${env:S3_ENDPOINT}/x", secrets=r, environ=ENV) == "http://h:1/x"
    assert interpolate("${secret:S3_SECRET_KEY}", secrets=r, environ=ENV) == "s3cr3t"


def test_texto_sin_placeholders_queda_igual():
    assert interpolate("landing", secrets=EnvSecretResolver({}), environ={}) == "landing"


def test_variable_faltante_nombra_la_variable():
    with pytest.raises(ConfigError, match="S3_REGION"):
        interpolate("${env:S3_REGION}", secrets=EnvSecretResolver({}), environ={})


def test_secreto_faltante_nombra_el_secreto():
    with pytest.raises(ConfigError, match="falta el secreto API_KEY"):
        interpolate("${secret:API_KEY}", secrets=EnvSecretResolver({}), environ={})


def test_placeholder_mal_formado():
    assert check_placeholders("${secreto:X}")
    assert check_placeholders("${env:x}")
    assert check_placeholders("${secret:API_KEY}") == []
    assert check_placeholders("sin placeholders") == []


def test_proveedor_aws_falla_claro():
    with pytest.raises(ConfigError, match="fase de nube"):
        get_resolver("aws_secrets_manager")


def test_proveedor_desconocido():
    with pytest.raises(ConfigError, match="vault"):
        get_resolver("vault")
