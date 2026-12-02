from datetime import UTC, datetime, timedelta

import pytest

from ducto.state.runs import RunLog, RunRecord
from ducto.state.store import StateStore

pytestmark = pytest.mark.integration


def test_estado_vacio_si_no_hay(catalog, test_ns):
    assert StateStore(catalog, test_ns).get("x") == {}


def test_guarda_y_lee_el_ultimo(catalog, test_ns):
    s = StateStore(catalog, test_ns)
    s.save("x", {"files": {"a": "1"}}, "r1")
    s.save("x", {"files": {"a": "2"}}, "r2")
    assert s.get("x") == {"files": {"a": "2"}}


def test_estado_separado_por_source(catalog, test_ns):
    s = StateStore(catalog, test_ns)
    s.save("x", {"v": 1}, "r1")
    s.save("y", {"v": 2}, "r1")
    assert s.get("x") == {"v": 1}
    assert s.get("y") == {"v": 2}


def test_reset_vuelve_a_vacio_y_conserva_historial(catalog, test_ns):
    s = StateStore(catalog, test_ns)
    s.save("x", {"v": 1}, "r1")
    s.reset("x", "r2")
    assert s.get("x") == {}
    assert catalog.load_table(f"{test_ns}.state").scan().to_arrow().num_rows == 2


def test_estado_con_texto_no_ascii(catalog, test_ns):
    s = StateStore(catalog, test_ns)
    s.save("x", {"files": {"producción-año.csv": "e1"}}, "r1")
    assert s.get("x") == {"files": {"producción-año.csv": "e1"}}


def _record(run_id, name, start, status="success", error=None):
    return RunRecord(
        run_id=run_id,
        kind="source",
        name=name,
        started_at=start,
        finished_at=start + timedelta(seconds=3),
        status=status,
        rows=10,
        units=1,
        error=error,
    )


def test_runlog_registra_y_lista(catalog, test_ns):
    log = RunLog(catalog, test_ns)
    t0 = datetime(2026, 12, 2, 10, tzinfo=UTC)
    log.record(_record("r1", "x", t0))
    log.record(_record("r2", "x", t0 + timedelta(hours=1), "failed", "se cortó MinIO"))
    log.record(_record("r3", "y", t0 + timedelta(hours=2)))
    recientes = log.recent("x")
    assert [r.run_id for r in recientes] == ["r2", "r1"]
    assert recientes[0].status == "failed"
    assert recientes[0].error == "se cortó MinIO"
    assert recientes[0].started_at == t0 + timedelta(hours=1)
    assert [r.run_id for r in log.recent()] == ["r3", "r2", "r1"]
    assert len(log.recent(limit=1)) == 1


def test_runlog_vacio(catalog, test_ns):
    assert RunLog(catalog, test_ns).recent() == []
