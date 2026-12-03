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


# --- run sink / dead-letter / state de sinks ----------------------------------------------


def _fake_sink_run(monkeypatch, status="success", rows=2, units=1, error=None, seen=None):
    from datetime import UTC, datetime

    from ducto import cli, engine
    from ducto.state.runs import RunRecord

    now = datetime(2026, 12, 3, tzinfo=UTC)
    record = RunRecord(
        run_id="r2",
        kind="sink",
        name="reporte",
        started_at=now,
        finished_at=now,
        status=status,
        rows=rows,
        units=units,
        error=error,
    )

    def fake(*a, **k):
        if seen is not None:
            seen.update(k)
        return record

    monkeypatch.setattr(cli, "_load", lambda d, p: (None, None))
    monkeypatch.setattr(engine, "run_sink", fake)


def test_run_sink_json(monkeypatch):
    import json

    seen: dict = {}
    _fake_sink_run(monkeypatch, seen=seen)
    r = CliRunner().invoke(app, ["run", "sink", "reporte", "--json", "--force"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.stdout.strip().splitlines()[-1]) == {
        "name": "reporte",
        "run_id": "r2",
        "status": "success",
        "rows": 2,
        "units": 1,
        "error": None,
        "skipped": False,
    }
    assert seen["force"] is True


def test_run_sink_skipped_sale_0(monkeypatch):
    import json

    _fake_sink_run(monkeypatch, status="skipped", rows=0, units=0)
    r = CliRunner().invoke(app, ["run", "sink", "reporte", "--json"])
    assert r.exit_code == 0
    assert json.loads(r.stdout.strip().splitlines()[-1])["skipped"] is True


def test_run_sink_falla_sale_1(monkeypatch):
    _fake_sink_run(monkeypatch, status="failed", rows=1, error="1 lotes a dead letter: HTTP 503")
    r = CliRunner().invoke(app, ["run", "sink", "reporte"])
    assert r.exit_code == 1
    assert "dead letter" in r.output


def test_run_sink_texto(monkeypatch):
    _fake_sink_run(monkeypatch)
    r = CliRunner().invoke(app, ["run", "sink", "reporte"])
    assert r.exit_code == 0
    assert r.stdout.strip() == "reporte: 2 filas en 1 lotes/archivos (run r2)"


def test_dead_letter_show(monkeypatch):
    from datetime import UTC, datetime

    from ducto import cli
    from ducto.state.dead_letter import DeadLetterEntry

    e = DeadLetterEntry(
        sink="reporte",
        run_id="r2",
        batch=3,
        rows=50,
        error="POST /x: HTTP 503 tras 3 intentos",
        payload="[]",
        created_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
    )
    pedidos = []

    class Fake:
        def recent(self, sink=None, limit=20):
            pedidos.append((sink, limit))
            return [e]

    monkeypatch.setattr(cli, "_dead_letter", lambda d, p: Fake())
    r = CliRunner().invoke(app, ["dead-letter", "show", "reporte", "--limit", "5"])
    assert r.exit_code == 0, r.output
    assert pedidos == [("reporte", 5)]
    assert "reporte  r2  lote 3  50 filas  POST /x: HTTP 503 tras 3 intentos" in r.output


def test_state_de_un_sink_usa_su_clave(tmp_path):
    import pytest

    from ducto.engine import state_key
    from ducto.errors import SpecError
    from ducto.spec import load_project
    from tests.unit.test_spec_sinks import REST_SINK, proyecto

    project = load_project(proyecto(tmp_path, ("r.yaml", REST_SINK)))
    assert state_key(project, "reporte") == "sink:reporte"
    with pytest.raises(SpecError, match="no existe el source o sink 'nada'"):
        state_key(project, "nada")
    assert state_key(load_project(REPO), "energia_produccion_pozos") == "energia_produccion_pozos"
