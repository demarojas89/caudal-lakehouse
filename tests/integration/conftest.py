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


REST_CONNECTIONS = {
    "mock_key": (
        "base_url: '${env:MOCK_API_URL}'\n"
        "auth: {type: api_key, in: header, name: X-Api-Key, value: '${secret:MOCK_API_KEY}'}\n"
    ),
    "mock_bearer": "base_url: '${env:MOCK_API_URL}'\n"
    "auth: {type: bearer, token: '${secret:MOCK_API_TOKEN}'}\n",
    "mock": "base_url: '${env:MOCK_API_URL}'\n",
    "mock_rapido": "base_url: '${env:MOCK_API_URL}'\nretry: {max_attempts: 3, backoff_s: 0}\n",
}


def rest_sources(test_ns: str, clave: str) -> dict[str, str]:
    t = f"target: {{table: {test_ns}.{{name}}}}\n"
    return {
        "precios_test": (
            "connection: mock_key\n"
            "request: {path: /v1/precios, params: {desde: '{{ incremental.start }}', "
            "hasta: '{{ incremental.end }}'}}\n"
            "pagination: {type: offset, offset_param: offset, limit_param: limit, page_size: 10}\n"
            "records_path: '$.data[*]'\n"
            "incremental: {field: fecha, initial: 2024-01-01, lookback: 2d}\n" + t
        ),
        "pozos_test": (
            "connection: mock_bearer\nrequest: {path: /v1/pozos}\n"
            "pagination: {type: page, page_param: page, page_size_param: per_page, "
            "page_size: 10}\nrecords_path: '$.items[*]'\n" + t
        ),
        "eventos_test": (
            "connection: mock\nrequest: {path: /v1/eventos}\n"
            "pagination: {type: cursor, cursor_param: cursor, cursor_path: '$.next_cursor'}\n"
            "records_path: '$.data[*]'\n" + t
        ),
        "lecturas_test": (
            "connection: mock\nrequest: {path: /v1/lecturas}\n"
            "pagination: {type: cursor, link_header: true}\nrecords_path: '$.data[*]'\n" + t
        ),
        "inestable_test": (
            "connection: mock_rapido\n"
            f"request: {{path: /v1/inestable, params: {{falla: '9', clave: '{clave}-a'}}}}\n"
            "records_path: '$.data[*]'\n" + t
        ),
        "reintento_test": (
            "connection: mock_rapido\n"
            f"request: {{path: /v1/inestable, params: {{falla: '2', clave: '{clave}-b'}}}}\n"
            "records_path: '$.data[*]'\n" + t
        ),
    }


@pytest.fixture
def rest_project(tmp_path, test_ns, store, base_profile):
    """Proyecto con conexiones a la API simulada (MOCK_API_URL) y un source por paginación."""
    (tmp_path / "profiles").mkdir()
    local = (REPO / "profiles" / "local.yaml").read_text(encoding="utf-8")
    local = local.replace("meta_namespace: ducto_meta", f"meta_namespace: {test_ns}")
    (tmp_path / "profiles" / "local.yaml").write_text(local, encoding="utf-8")
    conns = tmp_path / "pipelines" / "connections"
    srcs = tmp_path / "pipelines" / "sources"
    conns.mkdir(parents=True)
    srcs.mkdir(parents=True)
    for name, body in REST_CONNECTIONS.items():
        (conns / f"{name}.yaml").write_text(
            f"kind: connection\nname: {name}\ntype: rest_api\n{body}", encoding="utf-8"
        )
    for name, body in rest_sources(test_ns, uuid.uuid4().hex[:8]).items():
        (srcs / f"{name}.yaml").write_text(
            f"kind: source\nname: {name}\ntype: rest_api\n{body.replace('{name}', name)}",
            encoding="utf-8",
        )
    yield tmp_path
    for name in rest_sources(test_ns, "x"):
        store.delete_prefix(base_profile.storage.landing_bucket, f"{name}/")


EXPORTS_BUCKET = "partner-exports"


@pytest.fixture
def sink_project(tmp_path, test_ns, catalog, store):
    """Proyecto con meta en `test_ns`, un modelo `<test_ns>.mart_test` (3 meses × 2 empresas),
    la API simulada como partner y un prefijo propio en partner-exports.

    Devuelve (raíz del proyecto, nombre del reporte en la API, prefijo de exports)."""
    from datetime import date

    import pyarrow as pa

    datos = pa.table(
        {
            "mes": [date(2023, m, 1) for m in (10, 10, 11, 11, 12, 12)],
            "idempresa": ["A", "B"] * 3,
            "empresa": ["Alfa", "Beta"] * 3,
            "petroleo_m3": [1.0, 2.0, 3.0, 4.0, 5.0, 6.5],
        }
    )
    catalog.create_table(f"{test_ns}.mart_test", schema=datos.schema).append(datos)

    (tmp_path / "profiles").mkdir()
    local = (REPO / "profiles" / "local.yaml").read_text(encoding="utf-8")
    local = local.replace("meta_namespace: ducto_meta", f"meta_namespace: {test_ns}")
    (tmp_path / "profiles" / "local.yaml").write_text(local, encoding="utf-8")
    conns = tmp_path / "pipelines" / "connections"
    sinks = tmp_path / "pipelines" / "sinks"
    conns.mkdir(parents=True)
    sinks.mkdir(parents=True)
    reporte = f"test-{test_ns}"
    prefix = f"tests/{uuid.uuid4().hex[:8]}/"
    (conns / "partner_test.yaml").write_text(
        "kind: connection\nname: partner_test\ntype: rest_api\n"
        "base_url: '${env:MOCK_API_URL}'\nauth: {type: bearer, token: '${secret:MOCK_API_TOKEN}'}\n"
        "retry: {max_attempts: 2, backoff_s: 0}\n",
        encoding="utf-8",
    )
    (conns / "exports_test.yaml").write_text(
        f"kind: connection\nname: exports_test\ntype: s3\nbucket: {EXPORTS_BUCKET}\n"
        f"prefix: {prefix}\n",
        encoding="utf-8",
    )
    base = (
        "kind: sink\ntype: rest_api\nconnection: partner_test\n"
        f"model: {test_ns}.mart_test\nfilter: {{type: latest, field: mes}}\n"
        "batch_size: 1\nrecords_key: registros\n"
        "fields: {periodo: mes, operadora: empresa, petroleo_m3: petroleo_m3}\n"
    )
    (sinks / "reporte_test.yaml").write_text(
        f"name: reporte_test\n{base}request: {{path: /v1/reportes/{reporte}}}\n",
        encoding="utf-8",
    )
    (sinks / "reporte_falla_test.yaml").write_text(
        f"name: reporte_falla_test\n{base}"
        f"request: {{path: /v1/reportes/{reporte}-f, params: {{falla: '-1'}}}}\n",
        encoding="utf-8",
    )
    (sinks / "export_test.yaml").write_text(
        "kind: sink\nname: export_test\ntype: file\nconnection: exports_test\n"
        f"model: {test_ns}.mart_test\nformat: parquet\n",
        encoding="utf-8",
    )
    yield tmp_path, reporte, prefix
    store.delete_prefix(EXPORTS_BUCKET, prefix)
