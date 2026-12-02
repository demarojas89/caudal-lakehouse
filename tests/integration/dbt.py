"""Invocación programática de dbt sobre `transform/`."""

from __future__ import annotations

import json
from pathlib import Path

from dbt.cli.main import dbtRunner, dbtRunnerResult

TRANSFORM = Path(__file__).resolve().parents[2] / "transform"


def run_dbt(*args: str, vars: dict[str, str]) -> dbtRunnerResult:
    result = dbtRunner().invoke(
        [
            *args,
            "--project-dir",
            str(TRANSFORM),
            "--profiles-dir",
            str(TRANSFORM),
            "--vars",
            json.dumps(vars),
        ]
    )
    if not result.success:
        raise AssertionError(f"dbt {' '.join(args)} falló: {result.exception or result.result}")
    return result
