import pytest
from typer.testing import CliRunner

from ducto import __version__
from ducto.cli import app


def test_version():
    r = CliRunner().invoke(app, ["--version"])
    assert r.exit_code == 0
    assert __version__ in r.stdout


REPO = __import__("pathlib").Path(__file__).resolve().parents[2]


def test_cli_validate_ok():
    r = CliRunner().invoke(app, ["validate", "--project-dir", str(REPO)])
    assert r.exit_code == 0, r.output
    n = len(list((REPO / "pipelines" / "sources").glob("*.yaml")))
    assert f"{n} sources" in r.output


def test_cli_validate_falla_con_codigo_1(tmp_path):
    d = tmp_path / "pipelines" / "sources"
    d.mkdir(parents=True)
    (d / "x.yaml").write_text("kind: source\nname: x\ntype: nada\n", encoding="utf-8")
    r = CliRunner().invoke(app, ["validate", "--project-dir", str(tmp_path)])
    assert r.exit_code == 1
    assert "x.yaml" in r.output
    assert "Traceback" not in r.output


def test_cli_list():
    r = CliRunner().invoke(app, ["list", "--project-dir", str(REPO)])
    assert r.exit_code == 0
    assert "energia_produccion_pozos" in r.output
    assert "bronze.energia__produccion_pozos" in r.output


def test_cli_schema_check_detecta_desvio(tmp_path):
    (tmp_path / "schemas").mkdir()
    (tmp_path / "schemas" / "ducto.schema.json").write_text("{}", encoding="utf-8")
    r = CliRunner().invoke(app, ["schema", "--check", "--project-dir", str(tmp_path)])
    assert r.exit_code == 1


def _fake_run(monkeypatch, status="success", rows=3, units=1, error=None):
    from datetime import UTC, datetime

    import ducto.cli as cli
    import ducto.engine as engine
    from ducto.spec import load_project
    from ducto.state.runs import RunRecord

    now = datetime(2026, 12, 3, tzinfo=UTC)
    record = RunRecord(
        run_id="r1",
        kind="source",
        name="energia_produccion_pozos",
        started_at=now,
        finished_at=now,
        status=status,
        rows=rows,
        units=units,
        error=error,
    )
    monkeypatch.setattr(cli, "_load", lambda d, p: (load_project(REPO), None))
    monkeypatch.setattr(engine, "run_source", lambda *a, **k: record)


def test_run_source_json_exito(monkeypatch):
    import json

    _fake_run(monkeypatch, rows=3, units=1)
    r = CliRunner().invoke(app, ["run", "source", "energia_produccion_pozos", "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.stdout.strip().splitlines()[-1]) == {
        "name": "energia_produccion_pozos",
        "run_id": "r1",
        "status": "success",
        "rows": 3,
        "units": 1,
        "error": None,
    }


def test_run_source_json_falla(monkeypatch):
    import json

    _fake_run(monkeypatch, status="failed", rows=0, units=0, error="catálogo caído")
    r = CliRunner().invoke(app, ["run", "source", "energia_produccion_pozos", "--json"])
    assert r.exit_code == 1
    salida = json.loads(r.stdout.strip().splitlines()[-1])
    assert salida["status"] == "failed" and salida["error"] == "catálogo caído"


def test_run_source_sin_json_mantiene_el_resumen(monkeypatch):
    _fake_run(monkeypatch, rows=3, units=1)
    r = CliRunner().invoke(app, ["run", "source", "energia_produccion_pozos"])
    assert r.exit_code == 0
    assert r.stdout.strip() == "energia_produccion_pozos: 1 archivos, 3 filas (run r1)"


# --- sinks retirados ---------------------------------------------------------------------


@pytest.mark.parametrize("args", [["run", "sink", "x"], ["dead-letter", "show"]])
def test_comandos_de_sinks_ya_no_existen(args):
    r = CliRunner().invoke(app, args)
    assert r.exit_code == 2  # uso incorrecto: el comando no existe
    assert "No such command" in r.output


def test_state_key_solo_sources():
    from ducto.engine import state_key
    from ducto.errors import SpecError
    from ducto.spec import load_project

    project = load_project(REPO)
    assert state_key(project, "energia_produccion_pozos") == "energia_produccion_pozos"
    with pytest.raises(
        SpecError,
        match=r"no existe el source 'reporte_mensual_operadoras'; "
        r"disponibles: bcra_tipo_cambio_a3500",
    ):
        state_key(project, "reporte_mensual_operadoras")


def test_ayuda_sin_egreso():
    r = CliRunner().invoke(app, ["--help"])
    assert r.exit_code == 0
    assert "egreso" not in r.output and "sink" not in r.output
