from datetime import UTC, datetime

import pytest

from ducto.state.dead_letter import DeadLetter, DeadLetterEntry

pytestmark = pytest.mark.integration


def entrada(sink: str, batch: int) -> DeadLetterEntry:
    return DeadLetterEntry(
        sink=sink,
        run_id="R1",
        batch=batch,
        rows=2,
        error="HTTP 503",
        payload='[{"id": 1}]',
        created_at=datetime(2026, 12, 3, tzinfo=UTC),
    )


def test_registra_y_lista_por_sink(catalog, test_ns):
    dl = DeadLetter(catalog, test_ns)
    assert dl.recent() == []
    dl.record([entrada("a", 1), entrada("a", 2), entrada("b", 1)])
    assert [e.batch for e in dl.recent("a")] == [2, 1]
    assert dl.recent("b")[0].payload == '[{"id": 1}]'
    assert len(dl.recent()) == 3


def test_sin_entradas_no_crea_la_tabla(catalog, test_ns):
    DeadLetter(catalog, test_ns).record([])
    assert catalog.list_tables(test_ns) == []
