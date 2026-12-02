"""Escritor de bronze: append a Iceberg con PyIceberg, en una sola transacción por llamada."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from itertools import chain

import pyarrow as pa
from pyiceberg.catalog import Catalog
from pyiceberg.exceptions import NoSuchTableError

from ducto.io.contract import SchemaPlan, apply_plan, normalize_schema, reconcile

INGESTED_AT = "_ingested_at"
_INGESTED_TYPE = pa.timestamp("us", tz="UTC")


class BronzeWriter:
    def __init__(self, catalog: Catalog, chunk_rows: int = 250_000):
        self._catalog = catalog
        self._chunk_rows = chunk_rows

    def write(
        self,
        table: str,
        batches: Iterable[pa.RecordBatch],
        meta: Mapping[str, str],
        contract: str,
    ) -> int:
        """Agrega los lotes a `table` con las columnas de `meta` y `_ingested_at`.

        Crea la tabla si no existe (con el esquema del primer lote) y aplica el contrato de
        esquema. Si algo falla a mitad, no se commitea nada. Devuelve las filas escritas.
        """
        it = (b for b in batches if b.num_rows)
        first = next(it, None)
        if first is None:
            return 0
        ingested_at = datetime.now(UTC)

        def with_meta(batch: pa.RecordBatch) -> pa.RecordBatch:
            batch = batch.cast(normalize_schema(batch.schema))
            n = batch.num_rows
            for name, value in meta.items():
                batch = batch.append_column(name, pa.array([value] * n, pa.string()))
            return batch.append_column(INGESTED_AT, pa.array([ingested_at] * n, _INGESTED_TYPE))

        first = with_meta(first)
        try:
            iceberg = self._catalog.load_table(table)
        except NoSuchTableError:
            iceberg = self._catalog.create_table(table, schema=first.schema)

        plan = SchemaPlan(target=iceberg.schema().as_arrow())
        rows = 0
        pending: list[pa.RecordBatch] = []
        pending_rows = 0
        with iceberg.transaction() as tx:
            for batch in chain([first], (with_meta(b) for b in it)):
                if batch.schema != plan.target:
                    plan = reconcile(plan.target, batch.schema, contract)
                    if plan.added:
                        with tx.update_schema() as update:
                            update.union_by_name(plan.target)
                    batch = apply_plan(batch, plan)
                pending.append(batch)
                pending_rows += batch.num_rows
                if pending_rows >= self._chunk_rows:
                    tx.append(pa.Table.from_batches(pending))
                    rows += pending_rows
                    pending, pending_rows = [], 0
            if pending:
                tx.append(pa.Table.from_batches(pending))
                rows += pending_rows
        return rows
