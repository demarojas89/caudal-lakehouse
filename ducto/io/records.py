"""Registros JSON → lotes Arrow para bronze.

Los registros se aplanan al primer nivel: los escalares quedan como texto y los objetos o listas
anidados como texto JSON (bronze es el crudo; silver tipa).
"""

from __future__ import annotations

import json
from typing import Any

import pyarrow as pa
from jsonpath_ng import parse as jsonpath_parse

from ducto.errors import SourceError


def extract_records(body: bytes, records_path: str) -> list[dict]:
    try:
        data = json.loads(body)
    except ValueError as e:
        raise SourceError(f"la respuesta no es JSON válido: {e}") from e
    records = [m.value for m in jsonpath_parse(records_path).find(data)]
    for r in records:
        if not isinstance(r, dict):
            raise SourceError(
                f"records_path {records_path!r} devolvió un {type(r).__name__}, "
                "se espera un objeto por registro"
            )
    return records


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return json.dumps(value)  # números y booleanos: su forma JSON (1617.5855, true)


def records_to_batch(records: list[dict]) -> pa.RecordBatch:
    columns: dict[str, None] = {}
    for r in records:
        for k in r:
            columns.setdefault(k, None)
    arrays = [pa.array([_as_text(r.get(c)) for r in records], pa.string()) for c in columns]
    schema = pa.schema([(c, pa.string()) for c in columns])
    return pa.RecordBatch.from_arrays(arrays, schema=schema)
