"""Conector `rest_api`: GET paginado, cada página cruda a landing y sus registros a bronze.

Toda la corrida es una sola unidad (una transacción en bronze). El watermark se calcula mientras
se leen las páginas y el motor lo guarda recién después del commit.
"""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urlencode

import pyarrow as pa

from ducto.connectors import register
from ducto.connectors.base import ExtractUnit, RunContext
from ducto.connectors.incremental import advance_watermark, compute_window, render_params
from ducto.connectors.pagination import iter_pages
from ducto.io.http import HttpClient
from ducto.io.landing import landing_key
from ducto.io.records import records_to_batch
from ducto.secrets import get_resolver
from ducto.spec import RestSource


@register("rest_api")
class RestApiConnector:
    def extract(self, spec: RestSource, state: dict, ctx: RunContext) -> Iterator[ExtractUnit]:
        conn = ctx.project.connections[spec.connection]
        window = (
            compute_window(spec.incremental, state, ctx.run_date, ctx.window_from, ctx.window_to)
            if spec.incremental
            else None
        )
        params = render_params(spec.request.params, window, ctx.run_date)
        client = HttpClient(conn, get_resolver(ctx.profile.secrets.provider))
        request = spec.request.path + (f"?{urlencode(params)}" if params else "")
        state_after: dict = dict(state)
        yield ExtractUnit(
            origin=client.redact(request),
            meta={"_request": client.redact(request)},
            batches=self._batches(spec, ctx, client, params, state, state_after),
            state_after=state_after,
        )

    @staticmethod
    def _batches(
        spec: RestSource,
        ctx: RunContext,
        client: HttpClient,
        params: dict[str, str],
        state: dict,
        state_after: dict,
    ) -> Iterator[pa.RecordBatch]:
        landing = ctx.profile.storage.landing_bucket
        watermark_values: list[str | None] = []
        try:
            pages = iter_pages(
                client, spec.request.path, params, spec.pagination, spec.records_path
            )
            for page in pages:
                key = landing_key(
                    spec.name, ctx.run_date, ctx.run_id, f"page-{page.number:04d}.json"
                )
                ctx.store.put(landing, key, page.body)
                if not page.records:
                    continue
                batch = records_to_batch(page.records)
                if spec.incremental and spec.incremental.field in batch.schema.names:
                    watermark_values += batch.column(spec.incremental.field).to_pylist()
                yield batch
        finally:
            client.close()
        state_after.clear()
        state_after.update(advance_watermark(state, watermark_values))
