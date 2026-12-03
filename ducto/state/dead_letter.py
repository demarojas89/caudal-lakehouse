"""Lotes que un sink no pudo publicar, en `<meta_namespace>.dead_letter` (append-only)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

import pyarrow as pa
from pyiceberg.catalog import Catalog

SCHEMA = pa.schema(
    [
        pa.field("sink", pa.string(), nullable=False),
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("batch", pa.int64()),
        pa.field("rows", pa.int64()),
        pa.field("error", pa.string()),
        pa.field("payload", pa.string()),  # el cuerpo JSON que no se pudo enviar
        pa.field("created_at", pa.timestamp("us", tz="UTC")),
    ]
)


@dataclass(frozen=True)
class DeadLetterEntry:
    sink: str
    run_id: str
    batch: int
    rows: int
    error: str
    payload: str
    created_at: datetime


class DeadLetter:
    def __init__(self, catalog: Catalog, namespace: str):
        self._catalog = catalog
        self._ident = f"{namespace}.dead_letter"

    def _table(self):
        return self._catalog.create_table_if_not_exists(self._ident, schema=SCHEMA)

    def record(self, entries: list[DeadLetterEntry]) -> None:
        if entries:
            self._table().append(pa.Table.from_pylist([asdict(e) for e in entries], schema=SCHEMA))

    def recent(self, sink: str | None = None, limit: int = 20) -> list[DeadLetterEntry]:
        rows = self._table().scan().to_arrow().to_pylist()
        if sink is not None:
            rows = [r for r in rows if r["sink"] == sink]
        rows.sort(key=lambda r: (r["created_at"], r["batch"]), reverse=True)
        return [DeadLetterEntry(**r) for r in rows[:limit]]
