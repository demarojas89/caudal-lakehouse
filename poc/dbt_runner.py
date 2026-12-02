"""Invocación programática de dbt sobre el proyecto de la PoC."""

from __future__ import annotations

from pathlib import Path

from dbt.cli.main import dbtRunner, dbtRunnerResult

PROJECT_DIR = Path(__file__).resolve().parent / "dbt_poc"


def dbt(*args: str) -> dbtRunnerResult:
    """Corre dbt con el proyecto y el perfil de la PoC. Falla si dbt no termina bien."""
    result = dbtRunner().invoke(
        [*args, "--project-dir", str(PROJECT_DIR), "--profiles-dir", str(PROJECT_DIR)]
    )
    if not result.success:
        raise AssertionError(f"dbt {' '.join(args)} falló: {result.exception}")
    return result
