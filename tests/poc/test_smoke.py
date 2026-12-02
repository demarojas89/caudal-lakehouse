import pytest

from poc import smoke


@pytest.mark.integration
def test_smoke_ok():
    assert smoke.main() == 0


@pytest.mark.integration
def test_smoke_falla_claro_sin_catalogo(monkeypatch, capsys):
    monkeypatch.setenv("ICEBERG_CATALOG_URI", "http://127.0.0.1:1/catalog")
    assert smoke.main() == 1
    err = capsys.readouterr().err
    assert "Lakekeeper" in err and "ICEBERG_CATALOG_URI" in err
    assert "Traceback" not in err
