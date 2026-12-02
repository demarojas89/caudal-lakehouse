"""Rutas de landing: `<source>/<YYYY-MM-DD>/<batch_id>/<archivo>` dentro del bucket de landing."""

from __future__ import annotations

from datetime import date


def landing_key(source: str, run_date: date, batch_id: str, filename: str) -> str:
    return f"{source}/{run_date:%Y-%m-%d}/{batch_id}/{filename}"
