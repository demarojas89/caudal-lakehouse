"""dbt con el target `ci`: fixtures en DuckDB local, sin MinIO, Lakekeeper ni red."""

from pathlib import Path

import duckdb
import pytest
from dbt.cli.main import dbtRunner

TRANSFORM = Path(__file__).resolve().parents[2] / "transform"


@pytest.fixture
def ci_db(tmp_path, monkeypatch) -> Path:
    db = tmp_path / "ci.duckdb"
    monkeypatch.setenv("DBT_CI_DUCKDB", str(db))
    return db


def run_dbt_ci(*args: str):
    result = dbtRunner().invoke(
        [*args, "--project-dir", str(TRANSFORM), "--profiles-dir", str(TRANSFORM), "--target", "ci"]
    )
    assert result.success, f"dbt {' '.join(args)} falló: {result.exception or result.result}"
    return result


def query(db: Path, sql: str):
    with duckdb.connect(str(db)) as con:
        return con.sql(sql).fetchall()


def test_dbt_build_ci_silver_produccion(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "produccion_pozo_mensual")
    rows = query(
        ci_db,
        "select count(*), count(distinct (idpozo, anio, mes)) from silver.produccion_pozo_mensual",
    )
    assert rows == [(7, 7)]
    [(valor,)] = query(
        ci_db,
        "select prod_pet from silver.produccion_pozo_mensual "
        "where idpozo = 145604 and anio = 2021 and mes = 1",
    )
    assert valor == 1250.0  # gana la rectificación (último _ingested_at)
