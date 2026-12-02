import json

import pytest
from typer.testing import CliRunner

from ducto.cli import app
from tests.integration.conftest import subir

pytestmark = pytest.mark.integration


def invoke(*args):
    return CliRunner().invoke(app, list(args))


def test_cli_run_source_y_state(test_project, store, drop_prefix):
    subir(store, drop_prefix, "produccion-2021.csv")
    subir(store, drop_prefix, "produccion-2022.csv")
    d = str(test_project)
    r = invoke("run", "source", "prod_test", "--project-dir", d)
    assert r.exit_code == 0, r.output
    assert "2 archivos" in r.output and "7 filas" in r.output
    r = invoke("state", "show", "prod_test", "--project-dir", d)
    assert r.exit_code == 0, r.output
    assert len(json.loads(r.stdout)["files"]) == 2
    r = invoke("state", "reset", "prod_test", "--yes", "--project-dir", d)
    assert r.exit_code == 0, r.output
    assert json.loads(invoke("state", "show", "prod_test", "--project-dir", d).stdout) == {}


def test_cli_run_falla_con_codigo_1(test_project, store, drop_prefix):
    subir(store, drop_prefix, "produccion-2021.csv", b"a,b\n1,2,3\n")
    r = invoke("run", "source", "prod_test", "--project-dir", str(test_project))
    assert r.exit_code == 1
    assert "produccion-2021.csv" in r.output
    assert "Traceback" not in r.output


def test_cli_falla_claro_sin_catalogo(test_project, monkeypatch):
    monkeypatch.setenv("ICEBERG_CATALOG_URI", "http://localhost:1/catalog")
    r = invoke("run", "source", "prod_test", "--project-dir", str(test_project))
    assert r.exit_code == 1
    assert "catálogo" in r.output.lower()
    assert "Traceback" not in r.output


def test_cli_source_inexistente(test_project):
    r = invoke("run", "source", "nope", "--project-dir", str(test_project))
    assert r.exit_code == 1
    assert "prod_test" in r.output
