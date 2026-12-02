"""Estado incremental por source en `<meta_namespace>.state` (append-only).

El estado vigente de un source es su fila con el `updated_at` más alto; el historial queda.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pyarrow as pa
from pyiceberg.catalog import Catalog
from pyiceberg.expressions import EqualTo

SCHEMA = pa.schema(
    [
        pa.field("source", pa.string(), nullable=False),
        pa.field("state", pa.string()),
        pa.field("run_id", pa.string()),
        pa.field("updated_at", pa.timestamp("us", tz="UTC")),
    ]
)


class StateStore:
    def __init__(self, catalog: Catalog, namespace: str):
        self._catalog = catalog
        self._ident = f"{namespace}.state"

    def _table(self):
        return self._catalog.create_table_if_not_exists(self._ident, schema=SCHEMA)

    def get(self, source: str) -> dict:
        rows = (
            self._table()
            .scan(row_filter=EqualTo("source", source), selected_fields=("state", "updated_at"))
            .to_arrow()
            .to_pylist()
        )
        if not rows:
            return {}
        latest = max(rows, key=lambda r: r["updated_at"])
        return json.loads(latest["state"])

    def save(self, source: str, state: dict, run_id: str) -> None:
        row = {
            "source": source,
            "state": json.dumps(state, ensure_ascii=False, sort_keys=True),
            "run_id": run_id,
            "updated_at": datetime.now(UTC),
        }
        self._table().append(pa.Table.from_pylist([row], schema=SCHEMA))

    def reset(self, source: str, run_id: str) -> None:
        self.save(source, {}, run_id)
