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
    assert "1 sources" in r.output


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
