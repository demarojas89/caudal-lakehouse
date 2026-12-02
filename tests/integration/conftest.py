"""Fixtures de integración: namespaces y prefijos propios por test, borrados al terminar.

Nunca tocan las tablas reales (`bronze.energia__*`, `silver.*`, `ducto_meta.*`).
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from ducto.config import Profile, load_profile
from ducto.io.catalog import load_catalog
from ducto.io.storage import ObjectStore

REPO = Path(__file__).resolve().parents[2]
DROP_BUCKET = "landing-drop"


@pytest.fixture(scope="session")
def base_profile() -> Profile:
    return load_profile(REPO, "local")


@pytest.fixture(scope="session")
def catalog(base_profile):
    return load_catalog(base_profile)


@pytest.fixture(scope="session")
def store(base_profile) -> ObjectStore:
    return ObjectStore(base_profile.storage)


def _new_namespace(catalog) -> str:
    ns = f"test_{uuid.uuid4().hex[:8]}"
    catalog.create_namespace(ns)
    return ns


def _drop_namespace(catalog, ns: str) -> None:
    for ident in catalog.list_tables(ns):
        catalog.purge_table(ident)
    catalog.drop_namespace(ns)


@pytest.fixture
def test_ns(catalog):
    ns = _new_namespace(catalog)
    yield ns
    _drop_namespace(catalog, ns)


@pytest.fixture
def profile(base_profile, test_ns) -> Profile:
    """Perfil local con `ducto_meta` reemplazado por el namespace del test."""
    catalog = base_profile.catalog.model_copy(update={"meta_namespace": test_ns})
    return base_profile.model_copy(update={"catalog": catalog})


@pytest.fixture
def drop_prefix(store):
    prefix = f"tests/{uuid.uuid4().hex[:8]}/"
    yield prefix
    store.delete_prefix(DROP_BUCKET, prefix)


FIXTURES = REPO / "tests" / "fixtures" / "energia"


@pytest.fixture
def test_project(tmp_path, test_ns, drop_prefix, store, base_profile):
    """Proyecto ducto en tmp_path: perfil local con meta en `test_ns` y un source `prod_test`
    que lee `landing-drop/<drop_prefix>produccion-*.csv` y escribe en `<test_ns>.produccion`."""
    (tmp_path / "profiles").mkdir()
    local = (REPO / "profiles" / "local.yaml").read_text(encoding="utf-8")
    local = local.replace("meta_namespace: ducto_meta", f"meta_namespace: {test_ns}")
    (tmp_path / "profiles" / "local.yaml").write_text(local, encoding="utf-8")
    conns = tmp_path / "pipelines" / "connections"
    srcs = tmp_path / "pipelines" / "sources"
    conns.mkdir(parents=True)
    srcs.mkdir(parents=True)
    (conns / "drop_test.yaml").write_text(
        f"kind: connection\nname: drop_test\ntype: s3\nbucket: {DROP_BUCKET}\n"
        f"prefix: {drop_prefix}\n",
        encoding="utf-8",
    )
    (srcs / "prod_test.yaml").write_text(
        "kind: source\nname: prod_test\ntype: file\nconnection: drop_test\n"
        "pattern: 'produccion-*.csv'\nformat: csv\nprimary_key: [idpozo, anio, mes]\n"
        f"target: {{table: {test_ns}.produccion}}\n",
        encoding="utf-8",
    )
    yield tmp_path
    store.delete_prefix(base_profile.storage.landing_bucket, "prod_test/")


def subir(store, drop_prefix: str, nombre: str, data: bytes | None = None) -> str:
    """Sube un fixture (o `data`) a landing-drop con el prefijo del test. Devuelve la clave."""
    key = f"{drop_prefix}{nombre}"
    store.put(DROP_BUCKET, key, data if data is not None else (FIXTURES / nombre).read_bytes())
    return key
