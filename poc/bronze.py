"""Escritura de bronze en Iceberg con PyIceberg: append puro, cada lote queda identificado."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
from pyarrow import csv
from pyiceberg.catalog import Catalog
from pyiceberg.exceptions import NoSuchTableError


def _read_csv(csv_path: Path) -> pa.Table:
    table = csv.read_csv(csv_path, read_options=csv.ReadOptions(encoding="utf-8"))
    # pyarrow infiere los timestamps como nanosegundos; Iceberg v2 solo admite microsegundos.
    schema = pa.schema(
        f.with_type(pa.timestamp("us", tz=f.type.tz))
        if pa.types.is_timestamp(f.type) and f.type.unit == "ns"
        else f
        for f in table.schema
    )
    return table.cast(schema)


def append_csv(catalog: Catalog, table: str, csv_path: Path, batch_id: str) -> int:
    """Agrega un CSV a una tabla bronze, con `_batch_id` y `_ingested_at` (UTC).

    Si la tabla no existe, la crea con el esquema inferido de este lote.
    Devuelve la cantidad de filas escritas.
    """
    data = _read_csv(csv_path)
    n = data.num_rows
    data = data.append_column("_batch_id", pa.array([batch_id] * n, pa.string()))
    data = data.append_column(
        "_ingested_at",
        pa.array([datetime.now(UTC)] * n, pa.timestamp("us", tz="UTC")),
    )

    try:
        iceberg_table = catalog.load_table(table)
    except NoSuchTableError:
        iceberg_table = catalog.create_table(table, schema=data.schema)

    iceberg_table.append(data)
    return n
