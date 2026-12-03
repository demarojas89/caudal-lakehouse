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
    if not result.success:
        failed = [
            f"{r.node.name}: {r.message}"
            for r in getattr(result.result, "results", [])
            if str(r.status) not in ("success", "pass", "warn", "skipped")
        ]
        raise AssertionError(f"dbt {' '.join(args)} falló: {result.exception or failed}")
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


def test_dbt_build_ci_gold_produccion(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "+gold")
    assert query(ci_db, "select count(*) from gold.dim_fecha") == [(13,)]  # 2021-01 .. 2022-01
    assert query(ci_db, "select count(*) from gold.dim_empresa") == [(4,)]
    assert query(ci_db, "select count(*) from gold.dim_yacimiento") == [(3,)]
    pozos = query(
        ci_db, "select idpozo, es_no_convencional, es_vaca_muerta from gold.dim_pozo order by 1"
    )
    assert pozos == [(145604, True, True), (145615, False, False), (200001, False, False)]

    assert query(ci_db, "select count(*) from gold.fct_produccion_mensual") == [(7,)]
    [fila] = query(
        ci_db,
        "select idempresa, idareayacimiento, petroleo_m3, petroleo_bbl, gas_mil_m3, gas_mmbtu, "
        "agua_m3 from gold.fct_produccion_mensual where idpozo = 145604 and mes = '2021-01-01'",
    )
    assert fila[:3] == ("YPF", "LCA", 1250.0)
    assert fila[3] == pytest.approx(1250.0 * 6.2898)
    assert fila[4] == 850.25
    assert fila[5] == pytest.approx(850.25 * 36.6214)
    assert fila[6] == 40.0
    # Un pozo que cambió de operadora: cada mes queda con la suya.
    operadoras = query(
        ci_db,
        "select mes, idempresa from gold.fct_produccion_mensual where idpozo = 200001 order by 1",
    )
    assert [o[1] for o in operadoras] == ["PAE", "TAU"]
    # Gas no informado queda NULL, no 0.
    assert query(
        ci_db,
        "select count(*) from gold.fct_produccion_mensual "
        "where idpozo = 145615 and gas_mil_m3 is null",
    ) == [(2,)]


def test_dbt_build_ci_valorizacion(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "+fct_valorizacion_mensual")
    cols = (
        "precio_brent_usd_bbl, precio_hh_usd_mmbtu, tipo_cambio_a3500, valor_petroleo_usd, "
        "valor_gas_usd, valor_total_usd, valor_petroleo_ars, valor_gas_ars, valor_total_ars"
    )
    sql = f"select {cols} from gold.fct_valorizacion_mensual where idpozo = 145604 and mes = "
    [ene] = query(ci_db, sql + "'2021-01-01'")
    # Enero 2021: Brent (51+55)/2 = 53; HH (2,5+2,7)/2 = 2,6; A 3500 (84,7+87,3)/2 = 86.
    pet = 1250.0 * 6.2898 * 53.0
    gas = 850.25 * 36.6214 * 2.6
    assert ene == pytest.approx(
        (53.0, 2.6, 86.0, pet, gas, pet + gas, pet * 86, gas * 86, (pet + gas) * 86)
    )
    # Febrero 2021 no tiene Henry Hub: gas y total quedan NULL, no 0.
    [feb] = query(ci_db, sql + "'2021-02-01'")
    assert feb[1] is None and feb[4] is None and feb[5] is None
    assert feb[3] == pytest.approx(1100.0 * 6.2898 * 64.0)
    assert query(ci_db, "select count(*) from gold.fct_valorizacion_mensual") == [(7,)]
    # Pozo sin gas informado pero con precios: el total es el valor del petróleo, no NULL.
    [(gas, total)] = query(
        ci_db,
        "select valor_gas_usd, valor_total_usd from gold.fct_valorizacion_mensual "
        "where idpozo = 145615 and mes = '2021-01-01'",
    )
    assert gas is None
    assert total == pytest.approx(3.2 * 6.2898 * 53.0)


def test_dbt_build_ci_marts(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci(
        "build",
        "--select",
        "+mart_produccion_operadora+",
        "+mart_produccion_cuenca+",
        "+mart_declinacion_pozos+",
    )
    operadora = query(
        ci_db,
        "select mes::varchar, idempresa, empresa, petroleo_m3, gas_mil_m3, agua_m3, pozos_activos "
        "from gold.mart_produccion_operadora order by 1, 2",
    )
    assert len(operadora) == 7
    assert operadora[0] == ("2021-01-01", "PAE", "PAN AMERICAN ENERGY SL", 55.75, 120.5, 300.0, 1)
    # Z001 en 2022-01: petróleo 0 y gas no informado → sin pozos activos.
    assert ("2022-01-01", "Z001") in [o[:2] for o in operadora]
    assert [o[6] for o in operadora if o[:2] == ("2022-01-01", "Z001")] == [0]

    cuenca = query(
        ci_db,
        "select cuenca, es_no_convencional, es_vaca_muerta, petroleo_m3 "
        "from gold.mart_produccion_cuenca where mes = '2021-01-01' order by 1, 2",
    )
    assert cuenca == [
        ("GOLFO SAN JORGE", False, False, 55.75),
        ("NEUQUINA", False, False, 3.2),
        ("NEUQUINA", True, True, 1250.0),
    ]

    declinacion = query(
        ci_db,
        "select mes::varchar, mes_desde_inicio, petroleo_relativo_pico "
        "from gold.mart_declinacion_pozos where idpozo = 145604 order by 1",
    )
    # Meses calendario desde el primer mes con producción, no número de fila.
    assert [d[1] for d in declinacion] == [0, 1, 12]
    assert [d[2] for d in declinacion] == pytest.approx([1.0, 1100 / 1250, 900 / 1250])


def test_dbt_build_ci_clima_renovables(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "+clima_renovables_diario")
    filas = query(
        ci_db,
        "select sitio, fecha::varchar, radiacion_mj_m2 from silver.clima_renovables_diario "
        "order by sitio, fecha",
    )
    # Rawson: gana la segunda carga (valor corregido y un día nuevo sin dato todavía);
    # Cauchari no vino en la segunda carga y conserva la primera.
    assert filas == [
        ("Cauchari", "2025-12-30", 35.0),
        ("Cauchari", "2025-12-31", 36.0),
        ("Rawson", "2025-12-30", 30.0),
        ("Rawson", "2025-12-31", 31.5),
        ("Rawson", "2026-01-01", None),
    ]


def test_dbt_build_ci_mart_renovables(ci_db):
    run_dbt_ci("seed")
    run_dbt_ci("build", "--select", "+mart_renovables_mensual")
    filas = query(
        ci_db,
        "select mes::varchar, sitio, tecnologia, radiacion_media_mj_m2, radiacion_total_mj_m2, "
        "viento_100m_max_kmh, dias_con_dato from gold.mart_renovables_mensual order by sitio, mes",
    )
    # Enero de 2026 en Rawson no tiene ningún día con dato: no aparece.
    assert filas == [
        ("2025-12-01", "Cauchari", "solar", 35.5, 71.0, 25.0, 2),
        ("2025-12-01", "Rawson", "eólica", 30.75, 61.5, 60.0, 2),
    ]
