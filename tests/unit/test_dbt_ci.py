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


def test_dbt_build_ci_silver_completo(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "silver")
    assert query(
        ci_db, "select count(*), count(distinct fecha) from silver.cotizaciones_diarias"
    ) == [(5, 5)]
    precios = query(
        ci_db,
        "select serie, count(*), sum(precio_usd) from silver.precios_commodities_diarios "
        "group by 1 order by 1",
    )
    # Henry Hub 2022-01-31: gana la versión más nueva (4.20), no la vacía.
    assert precios == [("RBRTE", 5, 338.0), ("RNGWHHD", 4, pytest.approx(13.2))]
    pozos = query(
        ci_db, "select idpozo, empresa, primer_mes, ultimo_mes from silver.pozos order by 1"
    )
    assert [p[0] for p in pozos] == [145604, 145615, 200001]
    assert pozos[2][1] == "TECPETROL S.A."  # atributos del último mes informado
    assert str(pozos[0][2]) == "2021-01-01" and str(pozos[0][3]) == "2022-01-01"
