from typer.testing import CliRunner

from ducto import __version__
from ducto.cli import app


def test_version():
    r = CliRunner().invoke(app, ["--version"])
    assert r.exit_code == 0
    assert __version__ in r.stdout
