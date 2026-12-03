from pathlib import Path

import pytest

from ducto.config import load_profile, parse_profile
from ducto.errors import ConfigError

REPO = Path(__file__).resolve().parents[2]
LOCAL_ENV = {
    "S3_ENDPOINT": "http://h:9000",
    "S3_REGION": "r",
    "S3_ACCESS_KEY": "a",
    "S3_SECRET_KEY": "s",
    "ICEBERG_CATALOG_URI": "http://c/catalog",
    "ICEBERG_WAREHOUSE": "lake",
}


def test_load_profile_local_resuelve_desde_entorno():
    p = load_profile(REPO, "local", environ=LOCAL_ENV)
    assert p.storage.endpoint == "http://h:9000"
    assert p.storage.access_key == "a"
    assert p.storage.secret_key == "s"
    assert p.catalog.uri == "http://c/catalog"
    assert p.catalog.meta_namespace == "ducto_meta"
    assert p.storage.landing_bucket == "landing"
    assert p.storage.path_style is True


def test_perfil_por_defecto_sale_de_DUCTO_PROFILE():
    assert load_profile(REPO, environ={**LOCAL_ENV, "DUCTO_PROFILE": "local"}).name == "local"


def test_perfil_por_defecto_es_local():
    assert load_profile(REPO, environ=LOCAL_ENV).name == "local"


def test_variable_faltante_en_perfil_nombra_la_variable():
    env = {k: v for k, v in LOCAL_ENV.items() if k != "ICEBERG_WAREHOUSE"}
    with pytest.raises(ConfigError, match="ICEBERG_WAREHOUSE"):
        load_profile(REPO, "local", environ=env)


def test_profile_aws_valida_sin_resolver():
    p = parse_profile(REPO / "profiles" / "aws.yaml")
    assert p.catalog.auth == "sigv4"
    assert p.storage.endpoint is None


AWS_ENV = {
    "AWS_REGION": "us-east-1",
    "DUCTO_LANDING_BUCKET": "caudal-landing",
    "ICEBERG_CATALOG_URI": "https://glue.us-east-1.amazonaws.com/iceberg",
    "ICEBERG_WAREHOUSE": "123456789012",
}


def test_load_profile_aws_resuelve_sin_llamar_a_aws():
    # El perfil no tiene ${secret:}: cargarlo no pide nada a Secrets Manager.
    p = load_profile(REPO, "aws", environ=AWS_ENV)
    assert p.secrets.provider == "aws_secrets_manager"
    assert p.catalog.warehouse == "123456789012"
    assert p.storage.access_key is None


def test_load_profile_aws_nombra_la_variable_faltante():
    with pytest.raises(ConfigError, match="DUCTO_LANDING_BUCKET"):
        load_profile(REPO, "aws", environ={"AWS_REGION": "x"})


def test_perfil_inexistente_lista_los_disponibles():
    with pytest.raises(ConfigError, match="aws, local"):
        load_profile(REPO, "prod", environ=LOCAL_ENV)


def test_access_key_sin_secret_key_es_invalido(tmp_path):
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "x.yaml").write_text(
        "name: x\nsecrets: {provider: env}\n"
        "storage: {region: r, access_key: a, landing_bucket: l}\n"
        "catalog: {uri: u, warehouse: w}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="x.yaml"):
        load_profile(tmp_path, "x", environ={})


def test_campo_desconocido_es_invalido(tmp_path):
    (tmp_path / "x.yaml").write_text(
        "name: x\nsecrets: {provider: env}\nstorage: {region: r, landing_bucket: l, bucket: b}\n"
        "catalog: {uri: u, warehouse: w}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="bucket"):
        parse_profile(tmp_path / "x.yaml")
