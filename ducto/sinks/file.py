"""Sink `file`: Parquet o CSV en un bucket, particionado por fecha de corrida.

Clave: `<prefijo><AAAA-MM-DD>/<sink>.<ext>`. Re-correr el mismo día reemplaza el archivo;
se escribe en streaming (en S3, multipart: el objeto aparece recién al terminar).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

from ducto.sinks import register
from ducto.sinks.base import PublishResult, SinkContext
from ducto.spec import FileSink as FileSinkSpec


def export_key(prefix: str, run_date: date, sink: str, fmt: str) -> str:
    base = f"{prefix.rstrip('/')}/" if prefix else ""
    return f"{base}{run_date:%Y-%m-%d}/{sink}.{fmt}"


def _writer(fmt: str, out, schema: pa.Schema):
    if fmt == "parquet":
        return pq.ParquetWriter(out, schema)
    return pacsv.CSVWriter(out, schema)


@register("file")
class FileSink:
    def publish(
        self, spec: FileSinkSpec, batches: Iterable[pa.RecordBatch], ctx: SinkContext
    ) -> PublishResult:
        conn = ctx.project.connections[spec.connection]
        key = export_key(conn.prefix, ctx.run_date, spec.name, spec.format)
        rows = 0
        out = writer = None
        try:
            for batch in batches:
                if writer is None:
                    out = ctx.store.open_write(conn.bucket, key)
                    writer = _writer(spec.format, out, batch.schema)
                writer.write_batch(batch)
                rows += batch.num_rows
            if writer is not None:
                writer.close()
                out.close()
        except BaseException:
            # Sin archivo parcial: se descarta la subida (fsspec aborta el multipart).
            if writer is not None:
                try:
                    writer.close()
                except Exception:  # noqa: BLE001 — el archivo se descarta igual
                    pass
            if out is not None:
                out.discard()
            raise
        return PublishResult(rows=rows, units=1 if writer is not None else 0)
