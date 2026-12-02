"""Interfaz de los conectores de fuente."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

import pyarrow as pa

from ducto.config import Profile
from ducto.io.storage import ObjectStore
from ducto.spec import Project, Source


@dataclass
class ExtractUnit:
    """Una unidad atómica de extracción (un archivo, una respuesta).

    `state_after` es el estado completo del source a guardar después de commitear esta unidad.
    """

    origin: str
    meta: dict[str, str]
    batches: Iterable[pa.RecordBatch]
    state_after: dict = field(default_factory=dict)


@dataclass
class RunContext:
    run_id: str
    run_date: date
    project: Project
    profile: Profile
    store: ObjectStore


class SourceConnector(Protocol):
    def extract(self, spec: Source, state: dict, ctx: RunContext) -> Iterator[ExtractUnit]: ...
