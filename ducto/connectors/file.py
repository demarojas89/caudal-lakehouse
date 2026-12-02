"""Conector `file`: CSV/JSON/JSONL de un bucket por glob, con registro de archivos por ETag."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import PurePosixPath

import pyarrow as pa

from ducto.connectors import register
from ducto.connectors.base import ExtractUnit, RunContext
from ducto.io.landing import landing_key
from ducto.io.readers import read_batches
from ducto.spec import FileSource


@register("file")
class FileConnector:
    def extract(self, spec: FileSource, state: dict, ctx: RunContext) -> Iterator[ExtractUnit]:
        conn = ctx.project.connections[spec.connection]
        landing_bucket = ctx.profile.storage.landing_bucket
        processed: dict[str, str] = dict(state.get("files", {}))

        for obj in ctx.store.list(conn.bucket, conn.prefix + spec.pattern):
            if processed.get(obj.key) == obj.etag:
                continue
            # Primero el crudo a landing; bronze se escribe desde esa copia.
            lkey = landing_key(spec.name, ctx.run_date, ctx.run_id, PurePosixPath(obj.key).name)
            ctx.store.copy(conn.bucket, obj.key, landing_bucket, lkey)
            processed[obj.key] = obj.etag
            yield ExtractUnit(
                origin=obj.key,
                meta={"_file": obj.key},
                batches=self._batches(ctx, landing_bucket, lkey, spec),
                state_after={"files": dict(processed)},
            )

    @staticmethod
    def _batches(
        ctx: RunContext, bucket: str, key: str, spec: FileSource
    ) -> Iterator[pa.RecordBatch]:
        with ctx.store.open(bucket, key) as f:
            yield from read_batches(f, spec)
