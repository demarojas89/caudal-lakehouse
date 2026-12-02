"""Contratos de esquema de bronze (spec 6.2): funciones puras sobre esquemas Arrow.

- `evolve`: agrega columnas nuevas.
- `freeze`: falla si cambia el esquema (columnas nuevas o faltantes).
- `discard_new_columns`: ignora las columnas nuevas.
- Un cambio de tipo incompatible siempre falla.

Las columnas que faltan en un lote (con `evolve` o `discard_new_columns`) se completan con NULL.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pyarrow as pa

from ducto.errors import SchemaContractError

Contract = str  # "evolve" | "freeze" | "discard_new_columns"

_INT_WIDENING = {pa.int8(), pa.int16(), pa.int32()}


@dataclass(frozen=True)
class SchemaPlan:
    target: pa.Schema
    dropped: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)


def _normalize_type(t: pa.DataType) -> pa.DataType:
    if pa.types.is_timestamp(t) and t.unit == "ns":
        return pa.timestamp("us", tz=t.tz)
    if pa.types.is_null(t) or pa.types.is_large_string(t):
        return pa.string()
    if pa.types.is_large_binary(t):
        return pa.binary()
    return t


def normalize_schema(schema: pa.Schema) -> pa.Schema:
    """Tipos que Iceberg acepta: ns → us, null → string, large_string → string (nivel superior)."""
    return pa.schema([f.with_type(_normalize_type(f.type)) for f in schema])


def _same(a: pa.DataType, b: pa.DataType) -> bool:
    a, b = _normalize_type(a), _normalize_type(b)
    if pa.types.is_timestamp(a) and pa.types.is_timestamp(b):
        # Iceberg devuelve "+00:00" donde Arrow dice "UTC": basta con que los dos tengan zona.
        return a.unit == b.unit and (a.tz is None) == (b.tz is None)
    return a == b


def _compatible(existing: pa.DataType, incoming: pa.DataType) -> bool:
    if _same(existing, incoming):
        return True
    if existing == pa.int64() and incoming in _INT_WIDENING:
        return True
    return existing == pa.float64() and incoming == pa.float32()


def reconcile(existing: pa.Schema | None, incoming: pa.Schema, contract: Contract) -> SchemaPlan:
    """Decide cómo escribir un lote con esquema `incoming` en una tabla con esquema `existing`."""
    if existing is None:
        return SchemaPlan(target=incoming)

    existing_names = set(existing.names)
    incoming_names = set(incoming.names)

    for f in incoming:
        if f.name in existing_names:
            current = existing.field(f.name).type
            if not _compatible(current, f.type):
                raise SchemaContractError(
                    f"columna {f.name}: tipo existente {current}, nuevo {f.type}"
                )

    new = [f for f in incoming if f.name not in existing_names]
    missing = [n for n in existing.names if n not in incoming_names]

    if contract == "freeze" and (new or missing):
        detail = []
        if new:
            detail.append(f"columnas nuevas: {', '.join(f.name for f in new)}")
        if missing:
            detail.append(f"columnas faltantes: {', '.join(missing)}")
        raise SchemaContractError(f"contrato freeze: el esquema cambió ({'; '.join(detail)})")

    if contract == "evolve":
        return SchemaPlan(target=pa.schema([*existing, *new]), added=[f.name for f in new])
    return SchemaPlan(target=existing, dropped=[f.name for f in new])


def apply_plan(batch: pa.RecordBatch, plan: SchemaPlan) -> pa.RecordBatch:
    """Deja el lote con las columnas, el orden y los tipos de `plan.target`."""
    columns = []
    for f in plan.target:
        if f.name in batch.schema.names:
            col = batch.column(f.name)
            columns.append(col if col.type == f.type else col.cast(f.type))
        else:
            columns.append(pa.nulls(batch.num_rows, f.type))
    return pa.RecordBatch.from_arrays(columns, schema=plan.target)
