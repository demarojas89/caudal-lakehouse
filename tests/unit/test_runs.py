from datetime import UTC, datetime

from ducto.state.runs import new_run_id


def test_new_run_id_ordenable():
    a = new_run_id(datetime(2026, 1, 1, tzinfo=UTC))
    b = new_run_id(datetime(2026, 1, 2, tzinfo=UTC))
    assert a < b
    assert a.startswith("20260101T000000Z-")


def test_new_run_id_unico():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert new_run_id(now) != new_run_id(now)
