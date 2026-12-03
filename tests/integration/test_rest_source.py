from datetime import UTC, date, datetime

import pytest
from typer.testing import CliRunner

from ducto.cli import app
from ducto.config import load_profile
from ducto.engine import run_source
from ducto.errors import SpecError
from ducto.spec import load_project
from ducto.state.runs import RunLog
from ducto.state.store import StateStore

pytestmark = pytest.mark.integration


def correr(project_dir, name, **kw):
    return run_source(load_project(project_dir), load_profile(project_dir, "local"), name, **kw)


def tabla(catalog, test_ns, name):
    return catalog.load_table(f"{test_ns}.{name}").scan().to_arrow()


def test_offset_con_api_key_carga_bronze(rest_project, catalog, test_ns):
    r = correr(rest_project, "precios_test")
    assert r.status == "success", r.error
    t = tabla(catalog, test_ns, "precios_test")
    assert t.num_rows == 25
    assert "Dólar estadounidense" in t.column("descripcion").to_pylist()
    assert set(t.column("_request").to_pylist()) == {
        f"/v1/precios?desde=2024-01-01&hasta={date.today().isoformat()}"
    }
    assert StateStore(catalog, test_ns).get("precios_test") == {"watermark": "2024-01-25"}


def test_page_con_bearer(rest_project, catalog, test_ns):
    assert correr(rest_project, "pozos_test").rows == 25
    assert "Pozo Añelo-1" in tabla(catalog, test_ns, "pozos_test").column("nombre").to_pylist()


def test_cursor(rest_project):
    assert correr(rest_project, "eventos_test").rows == 25


def test_link_header(rest_project):
    assert correr(rest_project, "lecturas_test").rows == 25


def test_incremental_segunda_corrida_pide_desde_watermark_menos_lookback(
    rest_project, catalog, test_ns
):
    correr(rest_project, "precios_test")
    r = correr(rest_project, "precios_test")
    assert r.rows == 3  # 2024-01-23 a 2024-01-25 (lookback 2d)
    assert tabla(catalog, test_ns, "precios_test").num_rows == 28


def test_backfill_no_mueve_el_watermark_hacia_atras(rest_project, catalog, test_ns):
    correr(rest_project, "precios_test")
    r = correr(rest_project, "precios_test", from_=date(2024, 1, 1), to=date(2024, 1, 5))
    assert r.rows == 5
    assert StateStore(catalog, test_ns).get("precios_test") == {"watermark": "2024-01-25"}


def test_sin_registros_no_avanza_watermark(rest_project, catalog, test_ns):
    correr(rest_project, "precios_test")
    r = correr(rest_project, "precios_test", from_=date(2030, 1, 1), to=date(2030, 1, 31))
    assert (r.status, r.rows) == ("success", 0)
    assert StateStore(catalog, test_ns).get("precios_test") == {"watermark": "2024-01-25"}


def test_backfill_en_source_sin_incremental_es_error(rest_project):
    with pytest.raises(SpecError, match="incremental"):
        correr(rest_project, "pozos_test", from_=date(2024, 1, 1))


def test_falla_a_mitad_no_escribe_ni_avanza(rest_project, catalog, test_ns):
    r = correr(rest_project, "inestable_test")
    assert r.status == "failed"
    assert "503" in r.error and "3 intentos" in r.error
    assert f"{test_ns}.inestable_test" not in [".".join(i) for i in catalog.list_tables(test_ns)]
    assert StateStore(catalog, test_ns).get("inestable_test") == {}
    assert RunLog(catalog, test_ns).recent("inestable_test")[0].status == "failed"


def test_reintento_transitorio_termina_bien(rest_project):
    r = correr(rest_project, "reintento_test")
    assert (r.status, r.rows) == ("success", 1)


def test_landing_guarda_cada_pagina(rest_project, store, base_profile):
    now = datetime(2026, 12, 3, 10, tzinfo=UTC)
    r = correr(rest_project, "eventos_test", now=now)
    prefix = f"eventos_test/2026-12-03/{r.run_id}/"
    keys = [o.key for o in store.list(base_profile.storage.landing_bucket, prefix + "*")]
    assert keys == [prefix + f"page-000{i}.json" for i in (1, 2, 3)]
    assert b'"next_cursor"' in store.read(base_profile.storage.landing_bucket, keys[0])


def test_secreto_no_queda_en_bronze_ni_en_runs(rest_project, catalog, test_ns):
    import os

    secret = os.environ["MOCK_API_KEY"]
    correr(rest_project, "precios_test")
    t = tabla(catalog, test_ns, "precios_test")
    assert all(secret not in str(v) for v in t.column("_request").to_pylist())
    runs = RunLog(catalog, test_ns).recent("precios_test")
    assert all(secret not in (x.error or "") for x in runs)


def test_cli_run_source_from_to(rest_project):
    r = CliRunner().invoke(
        app,
        [
            "run",
            "source",
            "precios_test",
            "--project-dir",
            str(rest_project),
            "--from",
            "2024-01-10",
            "--to",
            "2024-01-12",
        ],
    )
    assert r.exit_code == 0, r.output
    assert "3 filas" in r.output


def test_cli_from_invalido(rest_project):
    r = CliRunner().invoke(
        app, ["run", "source", "precios_test", "--project-dir", str(rest_project), "--from", "ayer"]
    )
    assert r.exit_code == 1
    assert "Traceback" not in r.output
