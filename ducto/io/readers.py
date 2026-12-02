"""Lectura de archivos a lotes Arrow, en streaming (nunca el archivo entero en memoria).

CSV: todas las columnas como texto (bronze guarda el crudo; silver tipa) y vacíos como NULL.
"""

from __future__ import annotations

import csv as pycsv
import io
import json
from collections.abc import Iterable, Iterator
from typing import BinaryIO

import pyarrow as pa
from pyarrow import csv as pacsv
from pyarrow import json as pajson

from ducto.errors import SourceError
from ducto.spec import FileSource

_PEEK = 64 * 1024
_BOM = "﻿"


class _Prefixed(io.RawIOBase):
    """Stream que primero devuelve `prefix` y después el resto de `stream`."""

    def __init__(self, prefix: bytes, stream: BinaryIO):
        self._prefix = memoryview(prefix)
        self._stream = stream

    def readable(self) -> bool:
        return True

    def readinto(self, b) -> int:
        if self._prefix:
            n = min(len(b), len(self._prefix))
            b[:n] = self._prefix[:n]
            self._prefix = self._prefix[n:]
            return n
        data = self._stream.read(len(b))
        b[: len(data)] = data
        return len(data)


def _read_header(stream: BinaryIO, source: FileSource) -> tuple[list[str], bytes]:
    """Lee hasta tener la primera línea completa y la parsea. Devuelve (columnas, bytes leídos)."""
    opts = source.csv
    buf = b""
    while True:
        chunk = stream.read(_PEEK)
        buf += chunk
        text = buf.decode(opts.encoding, errors="ignore").lstrip(_BOM)
        if "\n" in text or not chunk:
            rows = pycsv.reader(
                io.StringIO(text), delimiter=opts.delimiter, quotechar=opts.quote_char
            )
            header = next(rows, [])
            return [c.strip() for c in header], buf


def _rebatch(batches: Iterable[pa.RecordBatch], chunk_rows: int) -> Iterator[pa.RecordBatch]:
    """Rearma los lotes en bloques de exactamente `chunk_rows` filas (el último, menos)."""
    pending: list[pa.RecordBatch] = []
    rows = 0
    for batch in batches:
        if not batch.num_rows:
            continue
        pending.append(batch)
        rows += batch.num_rows
        while rows >= chunk_rows:
            table = pa.Table.from_batches(pending)
            yield from table.slice(0, chunk_rows).combine_chunks().to_batches()
            rest = table.slice(chunk_rows)
            pending = rest.combine_chunks().to_batches() if rest.num_rows else []
            rows = rest.num_rows
    if rows:
        yield from pa.Table.from_batches(pending).combine_chunks().to_batches()


def _csv_batches(stream: BinaryIO, source: FileSource) -> Iterator[pa.RecordBatch]:
    opts = source.csv
    if opts.header:
        names, prefix = _read_header(stream, source)
        if not names:
            return
        stream = io.BufferedReader(_Prefixed(prefix, stream))
        skip = 1
    else:
        names, skip = list(opts.column_names or []), 0
    reader = pacsv.open_csv(
        stream,
        read_options=pacsv.ReadOptions(column_names=names, skip_rows=skip, encoding=opts.encoding),
        parse_options=pacsv.ParseOptions(delimiter=opts.delimiter, quote_char=opts.quote_char),
        convert_options=pacsv.ConvertOptions(
            column_types={n: pa.string() for n in names}, strings_can_be_null=True
        ),
    )
    yield from reader


def _jsonl_batches(stream: BinaryIO) -> Iterator[pa.RecordBatch]:
    yield from pajson.open_json(stream)


def _json_batches(stream: BinaryIO) -> Iterator[pa.RecordBatch]:
    data = json.load(stream)
    if not isinstance(data, list):
        raise SourceError("json: se espera un array de objetos en el nivel superior")
    if data:
        yield from pa.Table.from_pylist(data).to_batches()


def read_batches(
    stream: BinaryIO, source: FileSource, chunk_rows: int = 100_000
) -> Iterator[pa.RecordBatch]:
    """Lotes Arrow de a lo sumo `chunk_rows` filas. Un archivo malformado lanza SourceError."""
    if source.format == "csv":
        batches = _csv_batches(stream, source)
    elif source.format == "jsonl":
        batches = _jsonl_batches(stream)
    else:
        batches = _json_batches(stream)
    try:
        yield from _rebatch(batches, chunk_rows)
    except (pa.ArrowInvalid, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise SourceError(f"{source.format}: archivo malformado: {e}") from e
