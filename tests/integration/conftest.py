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
