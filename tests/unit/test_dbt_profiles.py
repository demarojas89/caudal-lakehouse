"""Targets de `transform/profiles.yml`: el de AWS no trae nada local."""

from pathlib import Path

import yaml

PROFILES = Path(__file__).resolve().parents[2] / "transform" / "profiles.yml"


def _outputs() -> dict:
    return yaml.safe_load(PROFILES.read_text(encoding="utf-8"))["caudal"]["outputs"]


def test_target_aws_usa_la_credential_chain():
    aws = _outputs()["aws"]
    assert "aws" in aws["extensions"]
    (secret,) = aws["secrets"]
    assert secret["provider"] == "credential_chain"
    assert not {"key_id", "secret", "endpoint", "url_style"} & set(secret)


def test_target_aws_adjunta_por_endpoint_type():
    (attach,) = _outputs()["aws"]["attach"]
    assert attach["alias"] == "lake"
    assert "ICEBERG_ENDPOINT_TYPE" in attach["options"]["endpoint_type"]
    assert attach["options"]["secret"] == "caudal_s3"
    assert "authorization_type" not in attach["options"]


def test_targets_de_iceberg_tienen_el_mismo_tope_de_memoria():
    outs = _outputs()
    assert outs["aws"]["settings"] == outs["local"]["settings"]
