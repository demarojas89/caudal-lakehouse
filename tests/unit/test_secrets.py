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


AWS_ENV = {"AWS_REGION": "us-east-1", "DUCTO_SECRETS_PREFIX": "caudal/"}


def _sm_client():
    import botocore.session

    # Credenciales falsas: el Stubber intercepta antes de firmar o salir a la red.
    return botocore.session.get_session().create_client(
        "secretsmanager",
        region_name="us-east-1",
        aws_access_key_id="x",
        aws_secret_access_key="y",
    )


def test_aws_lee_el_secreto_con_prefijo_y_cachea():
    from botocore.stub import Stubber

    client = _sm_client()
    with Stubber(client) as stub:
        stub.add_response(
            "get_secret_value",
            {"Name": "caudal/EIA_API_KEY", "SecretString": "k3y"},
            {"SecretId": "caudal/EIA_API_KEY"},
        )
        r = get_resolver("aws_secrets_manager", AWS_ENV, client=client)
        assert r.get("EIA_API_KEY") == "k3y"
        assert r.get("EIA_API_KEY") == "k3y"  # la segunda sale de la caché
        stub.assert_no_pending_responses()


def test_aws_secreto_inexistente_nombra_el_secreto():
    from botocore.stub import Stubber

    client = _sm_client()
    with Stubber(client) as stub:
        stub.add_client_error("get_secret_value", "ResourceNotFoundException", "no existe", 400)
        r = get_resolver("aws_secrets_manager", AWS_ENV, client=client)
        with pytest.raises(ConfigError, match="caudal/EIA_API_KEY.*ResourceNotFoundException"):
            r.get("EIA_API_KEY")


def test_aws_secreto_binario_falla_claro():
    from botocore.stub import Stubber

    client = _sm_client()
    with Stubber(client) as stub:
        stub.add_response(
            "get_secret_value",
            {"Name": "caudal/X", "SecretBinary": b"\x00"},
            {"SecretId": "caudal/X"},
        )
        r = get_resolver("aws_secrets_manager", AWS_ENV, client=client)
        with pytest.raises(ConfigError, match="texto"):
            r.get("X")


def test_aws_sin_prefijo_usa_el_nombre_tal_cual():
    from botocore.stub import Stubber

    client = _sm_client()
    with Stubber(client) as stub:
        stub.add_response("get_secret_value", {"SecretString": "v"}, {"SecretId": "X"})
        r = get_resolver("aws_secrets_manager", {"AWS_REGION": "us-east-1"}, client=client)
        assert r.get("X") == "v"


def test_aws_sin_region_falla_claro():
    r = get_resolver("aws_secrets_manager", {})
    with pytest.raises(ConfigError, match="AWS_REGION"):
        r.get("X")


def test_proveedor_desconocido():
    with pytest.raises(ConfigError, match="vault"):
        get_resolver("vault")


def test_aws_secreto_vacio_falla_claro():
    # Cliente falso: el Stubber de botocore no deja simular un SecretString vacío.
    class Cliente:
        def get_secret_value(self, SecretId):
            return {"SecretString": ""}

    r = get_resolver("aws_secrets_manager", AWS_ENV, client=Cliente())
    with pytest.raises(ConfigError, match="caudal/X está vacío"):
        r.get("X")
