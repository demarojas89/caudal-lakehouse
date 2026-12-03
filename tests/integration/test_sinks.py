import io
import os
from datetime import UTC, datetime

import httpx
import pyarrow.parquet as pq
import pytest

from ducto.config import load_profile
from ducto.engine import run_sink
from ducto.spec import load_project
from ducto.state.dead_letter import DeadLetter
from ducto.state.runs import RunLog
from ducto.state.store import StateStore
from tests.integration.conftest import EXPORTS_BUCKET

pytestmark = pytest.mark.integration


def correr(project_dir, name, **kw):
    return run_sink(load_project(project_dir), load_profile(project_dir, "local"), name, **kw)


def recibido(reporte: str) -> dict:
    r = httpx.get(
        f"{os.environ['MOCK_API_URL']}/v1/reportes/{reporte}",
        headers={"Authorization": f"Bearer {os.environ['MOCK_API_TOKEN']}"},
    )
    r.raise_for_status()
    return r.json()


def test_reporte_llega_a_la_api(sink_project):
    root, reporte, _ = sink_project
    r = correr(root, "reporte_test")
    assert r.status == "success", r.error
    assert (r.rows, r.units, r.kind) == (2, 2, "sink")
    body = recibido(reporte)
    assert sorted(body["registros"], key=lambda x: x["operadora"]) == [
        {"periodo": "2023-12-01", "operadora": "Alfa", "petroleo_m3": 5.0},
        {"periodo": "2023-12-01", "operadora": "Beta", "petroleo_m3": 6.5},
    ]
    assert {lote["run_id"] for lote in body["lotes"]} == {r.run_id}


def test_sin_cambios_no_republica(sink_project, catalog, test_ns):
    root, reporte, _ = sink_project
    assert correr(root, "reporte_test").status == "success"
    segunda = correr(root, "reporte_test")
    assert (segunda.status, segunda.rows) == ("skipped", 0)
    assert len(recibido(reporte)["registros"]) == 2
    forzada = correr(root, "reporte_test", force=True)
    assert (forzada.status, forzada.rows) == ("success", 2)
    assert len(recibido(reporte)["registros"]) == 4
    estado = StateStore(catalog, test_ns).get("sink:reporte_test")
    assert estado["period"] == "2023-12-01" and estado["rows"] == 2


def test_cambio_en_la_config_del_sink_republica(sink_project):
    # La huella cubre lo que se publica y cómo: renombrar un campo destino no es "sin cambios".
    root, reporte, _ = sink_project
    assert correr(root, "reporte_test").status == "success"
    yaml = root / "pipelines" / "sinks" / "reporte_test.yaml"
    yaml.write_text(yaml.read_text().replace("periodo: mes", "period: mes"))
    r = correr(root, "reporte_test")
    assert (r.status, r.rows) == ("success", 2), r.error
    assert "period" in recibido(reporte)["registros"][-1]


def test_cambio_en_gold_republica(sink_project, catalog, test_ns):
    from datetime import date

    import pyarrow as pa

    root, reporte, _ = sink_project
    correr(root, "reporte_test")
    tabla = catalog.load_table(f"{test_ns}.mart_test")
    tabla.append(
        pa.table(
            {
                "mes": [date(2024, 1, 1)],
                "idempresa": ["A"],
                "empresa": ["Alfa"],
                "petroleo_m3": [7.0],
            },
            schema=tabla.schema().as_arrow(),
        )
    )
    r = correr(root, "reporte_test")
    assert (r.status, r.rows) == ("success", 1)


def test_falla_forzada_termina_en_dead_letter(sink_project, catalog, test_ns):
    root, _, _ = sink_project
    r = correr(root, "reporte_falla_test")
    assert r.status == "failed"
    assert r.error.startswith("2 lotes a dead letter: ")
    assert "HTTP 503" in r.error
    entradas = DeadLetter(catalog, test_ns).recent("reporte_falla_test")
    assert sorted(e.batch for e in entradas) == [1, 2]
    assert all(e.run_id == r.run_id and '"registros"' in e.payload for e in entradas)
    assert StateStore(catalog, test_ns).get("sink:reporte_falla_test") == {}


def test_export_parquet_en_partner_exports(sink_project, store):
    root, _, prefix = sink_project
    r = correr(root, "export_test")
    assert (r.status, r.rows, r.units) == ("success", 6, 1), r.error
    hoy = datetime.now(UTC).date().isoformat()
    data = store.read(EXPORTS_BUCKET, f"{prefix}{hoy}/export_test.parquet")
    assert pq.read_table(io.BytesIO(data)).num_rows == 6


def test_runs_registra_el_sink(sink_project, catalog, test_ns):
    root, _, _ = sink_project
    r = correr(root, "reporte_test")
    [registro] = RunLog(catalog, test_ns).recent("reporte_test")
    assert (registro.run_id, registro.kind, registro.status) == (r.run_id, "sink", "success")


def test_modelo_inexistente_queda_failed(sink_project, catalog, test_ns):
    root, _, _ = sink_project
    catalog.drop_table(f"{test_ns}.mart_test")
    r = correr(root, "reporte_test")
    assert r.status == "failed"
    assert f"no existe el modelo {test_ns}.mart_test" in r.error
