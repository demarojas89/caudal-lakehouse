"""Carga incremental de `rest_api`: ventana [start, end], plantillas de parámetros y watermark.

El watermark es el mayor valor del campo incremental ya cargado (texto ISO) y nunca retrocede,
tampoco con un backfill (`--from`/`--to`).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from ducto.errors import SpecError
from ducto.spec import Incremental
from ducto.spec.models import TEMPLATE


@dataclass(frozen=True)
class Window:
    start: date
    end: date


def compute_window(
    inc: Incremental,
    state: dict,
    run_date: date,
    from_: date | None = None,
    to: date | None = None,
) -> Window:
    if from_ is not None:
        start = from_
    else:
        start = inc.initial
        watermark = state.get("watermark")
        if watermark:
            lookback = timedelta(days=int(inc.lookback.removesuffix("d")))
            start = max(inc.initial, date.fromisoformat(watermark[:10]) - lookback)
    end = to or run_date
    if start > end:
        raise SpecError([f"ventana inválida: desde {start} es posterior a hasta {end}"])
    return Window(start, end)


def render_params(params: dict[str, str], window: Window | None, run_date: date) -> dict[str, str]:
    values = {"run.date": run_date.isoformat()}
    if window is not None:
        values |= {
            "incremental.start": window.start.isoformat(),
            "incremental.end": window.end.isoformat(),
        }
    return {k: TEMPLATE.sub(lambda m: values[m.group(1)], v) for k, v in params.items()}


def advance_watermark(state: dict, values: Iterable[str | None]) -> dict:
    present = [v for v in values if v is not None]
    if not present:
        return state
    current = state.get("watermark")
    newest = max(present)
    return {**state, "watermark": max(current, newest) if current else newest}
