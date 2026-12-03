"""Interfaz de los sinks."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

import pyarrow as pa

from ducto.config import Profile
from ducto.io.storage import ObjectStore
from ducto.spec import Project, Sink
from ducto.state.dead_letter import DeadLetterEntry


@dataclass
class SinkContext:
    run_id: str
    run_date: date
    project: Project
    profile: Profile
    store: ObjectStore


@dataclass
class PublishResult:
    """`units`: lotes enviados o archivos escritos. `failed`: lotes para el dead letter."""

    rows: int
    units: int
    failed: list[DeadLetterEntry] = field(default_factory=list)


class SinkConnector(Protocol):
    def publish(
        self, spec: Sink, batches: Iterable[pa.RecordBatch], ctx: SinkContext
    ) -> PublishResult: ...
