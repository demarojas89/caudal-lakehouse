from pathlib import Path

import pytest

from tests.unit.hardcoding import find_hardcoding

DUCTO = Path(__file__).resolve().parents[2] / "ducto"


@pytest.mark.parametrize(
    "literal",
    [
        '"http://localhost:8181/catalog"',
        '"caudal-minio"',
        '"127.0.0.1"',
        '"minio:9000"',
        '"s3://landing/x"',
        '"landing-drop"',
        '"partner-exports"',
        '"/home/david/x"',
        '"/mnt/c/x"',
    ],
)
def test_detecta_literales_prohibidos(literal):
    assert find_hardcoding(f"x = {literal}\n", "f.py")


def test_ignora_texto_normal():
    assert find_hardcoding('x = "bronze"\ny = "error: falta {var}"\n', "f.py") == []


def test_ducto_no_tiene_hosts_puertos_buckets_ni_rutas():
    problemas = [
        p
        for f in DUCTO.rglob("*.py")
        for p in find_hardcoding(f.read_text(encoding="utf-8"), str(f))
    ]
    assert problemas == []


ORCHESTRATION = DUCTO.parent / "orchestration"


def test_orchestration_no_tiene_hosts_puertos_buckets_ni_rutas():
    archivos = [
        f
        for f in ORCHESTRATION.rglob("*.py")
        if "tests" not in f.relative_to(ORCHESTRATION).parts
        and "caudal" not in f.relative_to(ORCHESTRATION).parts[:2]  # copia generada del repo
    ]
    assert archivos, "no se encontró código de orquestación"
    problemas = [
        p for f in archivos for p in find_hardcoding(f.read_text(encoding="utf-8"), str(f))
    ]
    assert problemas == []
