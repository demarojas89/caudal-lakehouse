"""Sink `rest_api`: POST/PUT en lotes a una API; los lotes que fallan van al dead letter."""

from __future__ import annotations

import json
import math
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, time
from decimal import Decimal
from typing import Any

import pyarrow as pa

from ducto.errors import DuctoError
from ducto.io.http import HttpClient
from ducto.secrets import get_resolver
from ducto.sinks import register
from ducto.sinks.base import PublishResult, SinkContext
from ducto.spec import RestConnection, RestSink
from ducto.state.dead_letter import DeadLetterEntry

ClientFactory = Callable[[RestConnection, SinkContext], HttpClient]


def _default_client(conn: RestConnection, ctx: SinkContext) -> HttpClient:
    return HttpClient(conn, get_resolver(ctx.profile.secrets.provider))


def _json_value(value: Any) -> Any:
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def to_json_records(batch: pa.RecordBatch) -> list[dict]:
    """Filas del lote como dicts serializables (fechas ISO, Decimal → float, NaN → null)."""
    return [{k: _json_value(v) for k, v in row.items()} for row in batch.to_pylist()]


@register("rest_api")
class RestApiSink:
    def __init__(self, client_factory: ClientFactory = _default_client):
        self._client_factory = client_factory

    def publish(
        self, spec: RestSink, batches: Iterable[pa.RecordBatch], ctx: SinkContext
    ) -> PublishResult:
        conn = ctx.project.connections[spec.connection]
        client = self._client_factory(conn, ctx)
        result = PublishResult(rows=0, units=0)
        try:
            for number, batch in enumerate(batches, start=1):
                records = to_json_records(batch)
                body = {spec.records_key: records} if spec.records_key else records
                try:
                    client.send(
                        spec.request.method,
                        spec.request.path,
                        params=spec.request.params,
                        json=body,
                        headers={"X-Ducto-Run-Id": ctx.run_id, "X-Ducto-Batch": str(number)},
                    )
                except DuctoError as e:
                    result.failed.append(
                        DeadLetterEntry(
                            sink=spec.name,
                            run_id=ctx.run_id,
                            batch=number,
                            rows=len(records),
                            error=client.redact(str(e)),
                            payload=json.dumps(body, ensure_ascii=False),
                            created_at=datetime.now(UTC),
                        )
                    )
                    continue
                result.rows += len(records)
                result.units += 1
        finally:
            client.close()
        return result
