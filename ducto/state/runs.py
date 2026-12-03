"""Registro de corridas en `<meta_namespace>.runs` (también alimenta la página de salud)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Literal

import pyarrow as pa
from pyiceberg.catalog import Catalog

_TS = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema(
    [
        pa.field("run_id", pa.string(), nullable=False),
        pa.field("kind", pa.string()),
        pa.field("name", pa.string()),
        pa.field("started_at", _TS),
        pa.field("finished_at", _TS),
        pa.field("status", pa.string()),
        pa.field("rows", pa.int64()),
        pa.field("units", pa.int64()),
        pa.field("error", pa.string()),
    ]
)


def new_run_id(now: datetime) -> str:
    """Identificador de corrida ordenable como texto: `YYYYMMDDTHHMMSSZ-<8 hex>`."""
    return f"{now.astimezone(UTC):%Y%m%dT%H%M%S}Z-{uuid.uuid4().hex[:8]}"


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    kind: Literal["source", "sink"]
    name: str
    started_at: datetime
    finished_at: datetime
    status: Literal["success", "failed", "skipped"]  # skipped: sink sin cambios
    rows: int
    units: int
    error: str | None = None


class RunLog:
    def __init__(self, catalog: Catalog, namespace: str):
        self._catalog = catalog
        self._ident = f"{namespace}.runs"

    def _table(self):
        return self._catalog.create_table_if_not_exists(self._ident, schema=SCHEMA)

    def record(self, r: RunRecord) -> None:
        self._table().append(pa.Table.from_pylist([asdict(r)], schema=SCHEMA))

    def recent(self, name: str | None = None, limit: int = 20) -> list[RunRecord]:
        rows = self._table().scan().to_arrow().to_pylist()
        if name is not None:
            rows = [r for r in rows if r["name"] == name]
        rows.sort(key=lambda r: r["started_at"], reverse=True)
        return [RunRecord(**r) for r in rows[:limit]]
